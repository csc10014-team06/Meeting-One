"""/auth/signup, /auth/login, /auth/logout, /me."""
from __future__ import annotations

import datetime as dt
import logging

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import models as m
from ..schemas.auth import LoginIn, MeUpdate, SignupIn
from ..services import export_trello, security
from ..services.trello import USERNAME, Member, TrelloError
from ..settings import Settings
from . import serialize
from .deps import client_ip, current_user, db, settings
from .errors import ApiError, conflict, invalid

log = logging.getLogger("meetingone.trello")
router = APIRouter(tags=["Auth"])


def _start_session(s: Session, response: Response, user: m.User, cfg: Settings) -> None:
    token = security.new_token()
    expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=cfg.session_days)
    s.add(m.SessionRow(token_hash=security.token_hash(token), user_id=user.user_id,
                       expires_at=expires.strftime("%Y-%m-%dT%H:%M:%S.000Z")))
    response.set_cookie(cfg.cookie_name, token, max_age=cfg.session_days * 86400, httponly=True, samesite="lax",
                        secure=cfg.cookie_secure, path="/")


def _taken(s: Session, *, email: str | None = None, display_name: str | None = None, but: int | None = None) -> str | None:
    if email and s.execute(select(m.User.user_id).where(func.lower(m.User.email) == email.lower(),
                                                        m.User.user_id != (but or -1))).first():
        return "email"
    if display_name and s.execute(select(m.User.user_id).where(func.lower(m.User.display_name) == display_name.lower(),
                                                               m.User.user_id != (but or -1))).first():
        return "display_name"
    return None


@router.post("/auth/signup", status_code=201)
def signup(body: SignupIn, request: Request, response: Response, s: Session = Depends(db),
           cfg: Settings = Depends(settings)):
    if not cfg.signup_open:
        raise ApiError(403, "signup_closed", "sign-up is closed on this server")
    ip = client_ip(request)
    limiter: security.LoginLimiter = request.app.state.signup_limiter
    wait = limiter.retry_after(ip)
    if wait:
        raise ApiError(429, "rate_limited", "too many new accounts from this network, try again later",
                       {"retry_after_s": wait})
    limiter.failure(ip)  # every attempt counts, also "email already used": otherwise a free e-mail oracle
    field = _taken(s, email=body.email, display_name=body.display_name)
    if field:
        raise conflict(f"{field} is already used", {"field": field})
    u = m.User(email=body.email, password_hash=security.hash_password(body.password), full_name=body.full_name,
               display_name=body.display_name)
    u.nicknames = [m.Nickname(nickname=n) for n in body.nicknames if n.lower() != body.display_name.lower()]
    s.add(u)
    s.flush()
    _start_session(s, response, u, cfg)
    return serialize.user(u)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, s: Session = Depends(db),
          cfg: Settings = Depends(settings)):
    limiter: security.LoginLimiter = request.app.state.login_limiter
    by_ip: security.LoginLimiter = request.app.state.login_ip_limiter
    ip = client_ip(request)
    key = f"{body.email.lower()}|{ip}"  # per e-mail AND IP: a stranger cannot lock out someone else
    wait = max(limiter.retry_after(key), by_ip.retry_after(ip))
    if wait:
        raise ApiError(429, "rate_limited", "too many failed sign-in attempts, try again later",
                       {"retry_after_s": wait})
    u = s.execute(select(m.User).where(func.lower(m.User.email) == body.email.lower())).scalar_one_or_none()
    if u is None:
        security.burn_time(body.password)
    if u is None or not security.verify_password(u.password_hash, body.password):
        limiter.failure(key)
        by_ip.failure(ip)
        raise ApiError(401, "unauthenticated", "wrong email or password")
    limiter.success(key)
    _start_session(s, response, u, cfg)
    return serialize.user(u)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, s: Session = Depends(db), cfg: Settings = Depends(settings)):
    token = request.cookies.get(cfg.cookie_name)
    if token:
        row = s.get(m.SessionRow, security.token_hash(token))
        if row:
            s.delete(row)
    response = Response(status_code=204)
    response.delete_cookie(cfg.cookie_name, path="/", httponly=True, samesite="lax", secure=cfg.cookie_secure)
    return response


@router.get("/me", tags=["Users"])
def get_me(user: m.User = Depends(current_user)):
    return serialize.user(user)


@router.patch("/me", tags=["Users"])
def update_me(body: MeUpdate, request: Request, s: Session = Depends(db), user: m.User = Depends(current_user),
              cfg: Settings = Depends(settings)):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise invalid("nothing to change")
    # Trello is asked before anything is written: no network call while the database is locked for writing
    member = _trello_member(request, body.trello_username) if "trello_username" in changes else None
    if "display_name" in changes or "email" in changes:
        field = _taken(s, display_name=body.display_name, but=user.user_id)
        if field:
            raise conflict(f"{field} is already used", {"field": field})
    if body.new_password is not None:
        if not body.current_password or not security.verify_password(user.password_hash, body.current_password):
            raise invalid("current password is wrong", {"field": "current_password"})
        user.password_hash = security.hash_password(body.new_password)
        # a new password signs out every other browser; this one stays signed in
        keep = security.token_hash(request.cookies.get(cfg.cookie_name, ""))
        s.execute(delete(m.SessionRow).where(m.SessionRow.user_id == user.user_id, m.SessionRow.token_hash != keep))
    if body.full_name is not None:
        user.full_name = body.full_name
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.nicknames is not None:
        user.nicknames.clear()
        s.flush()
        user.nicknames.extend(m.Nickname(nickname=n) for n in body.nicknames
                              if n.lower() != user.display_name.lower())
    if "trello_username" in changes:
        _link_trello(s, user, member, cfg)
    user.updated_at = m.now_iso()
    s.flush()
    s.refresh(user)
    return serialize.user(user)


def _trello_member(request: Request, username: str | None) -> Member | None:
    """The Trello account to link (D20), checked with Trello; None = unlink."""
    if username is None:
        return None
    client = request.app.state.jobs.trello
    if client is None:
        raise conflict("the Trello export is off on this server (TRELLO_MODE=off)")
    if not USERNAME.fullmatch(username):
        raise invalid("a Trello username has at least 3 lowercase letters, digits or _", {"field": "trello_username"})
    try:
        member = client.find_member(username)
    except TrelloError as e:  # the reason can describe the server's setup: for the log, not for the member
        log.warning("cannot check a Trello username: %s", e)
        raise ApiError(502, "trello_unavailable", "cannot check the Trello account now, try again later") from None
    if member is None:
        raise invalid("no Trello account has this username", {"field": "trello_username"})
    return member


def _link_trello(s: Session, user: m.User, member: Member | None, cfg: Settings) -> None:
    """Link (or with None unlink) the Trello account whose cards and boards this person should be on. One MeetingOne
    account per Trello account (also a unique index). Their project boards are updated after the commit."""
    taken = conflict("this Trello account is already linked to another MeetingOne account", {"field": "trello_username"})
    if member is not None and s.execute(select(m.User.user_id).where(
            m.User.trello_member_id == member.member_id, m.User.user_id != user.user_id)).first():
        raise taken
    user.trello_username, user.trello_member_id = (member.username, member.member_id) if member else (None, None)
    try:
        s.flush()
    except IntegrityError:  # someone linked the same account at the same moment
        raise taken from None
    projects = s.execute(select(m.ProjectMember.project_id).where(m.ProjectMember.user_id == user.user_id)).scalars()
    export_trello.request_sync(s, list(projects), cfg)
