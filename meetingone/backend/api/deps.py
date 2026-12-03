"""FastAPI dependencies: database session, signed-in user, meeting access (host / participant / 404)."""
from __future__ import annotations

import datetime as dt
from typing import Iterator

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models as m
from ..services import security
from ..settings import Settings
from .errors import ApiError, forbidden, not_found


def settings(request: Request) -> Settings:
    return request.app.state.settings


def client_ip(request: Request) -> str:
    """The caller's IP. Behind the tunnel uvicorn (proxy headers, trusting 127.0.0.1) already replaced the tunnel's
    address with the right-most X-Forwarded-For entry, so this is the real visitor, not the tunnel."""
    return request.client.host if request.client else "unknown"


def db(request: Request) -> Iterator[Session]:
    s: Session = request.app.state.db.Session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def _utc(iso: str) -> dt.datetime:
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))


def current_user(request: Request, s: Session = Depends(db), cfg: Settings = Depends(settings)) -> m.User:
    token = request.cookies.get(cfg.cookie_name)
    if not token:
        raise ApiError(401, "unauthenticated", "sign in first")
    row = s.get(m.SessionRow, security.token_hash(token))
    now = dt.datetime.now(dt.timezone.utc)
    if row is None or _utc(row.expires_at) <= now:
        if row is not None:
            s.delete(row)
            s.commit()
        raise ApiError(401, "unauthenticated", "session expired, sign in again")
    if (now - _utc(row.last_seen_at)).total_seconds() > 60:
        row.last_seen_at = m.now_iso()
    return row.user


class MeetingAccess:
    def __init__(self, meeting: m.Meeting, user: m.User, role: str):
        self.meeting, self.user, self.role = meeting, user, role

    @property
    def is_host(self) -> bool:
        return self.role == "host"

    def require_host(self) -> "MeetingAccess":
        if not self.is_host:
            raise forbidden()
        return self

    def require_editable(self) -> "MeetingAccess":
        self.require_host()
        if self.meeting.review_state == "confirmed":
            raise ApiError(409, "conflict", "the meeting is confirmed and read-only")
        return self


def meeting_access(meeting_id: str, s: Session, user: m.User) -> MeetingAccess:
    """A meeting the user does not take part in is 404, never 403 (no information leak)."""
    meeting = s.get(m.Meeting, meeting_id)
    if meeting is None:
        raise not_found()
    if meeting.host_user_id == user.user_id:
        return MeetingAccess(meeting, user, "host")
    part = s.execute(select(m.Participant).where(m.Participant.meeting_id == meeting_id,
                                                 m.Participant.user_id == user.user_id)).scalar_one_or_none()
    if part is None:
        raise not_found()
    return MeetingAccess(meeting, user, part.role)


def access(meeting_id: str, s: Session = Depends(db), user: m.User = Depends(current_user)) -> MeetingAccess:
    return meeting_access(meeting_id, s, user)
