"""Admin tools for the host of the shared server (D18). Run from meetingone/ with the server's .env:

    python -m backend.admin users            every account: meetings and audio minutes in the last 24 h, storage
    python -m backend.admin usage            server totals for the last 24 h (compare with DAILY_AUDIO_MIN_LIMIT)
    python -m backend.admin lock <email>     sign the account out everywhere and replace its password with a random one
    python -m backend.admin add <email> <display name> [--full-name ...] [--nickname ...]
                                             create one team account with a random one-time password (printed once)
    python -m backend.admin mail-test <email>
                                             send one sample e-mail right now to test SMTP settings
    python -m backend.admin meet-test        create one Google Meet link right now to test OAuth settings

The shared server has sign-up closed (SIGNUP_OPEN=false, D18): the host creates the 7 team accounts with `add`, sends
each person their one-time password privately, and they change it on the Profile page. For a team member's display
name (Long, N.Nhật, Truyền, M.Nhật, Hân, Diệu, Vy) the full name and nicknames come from backend/seed.py.

Locking needs no database change: the person can no longer sign in, and their data stays for the host to review.
To give the account back, the host runs `lock` and shares the printed one-time password privately (it is printed
only with --show-password)."""
from __future__ import annotations

import argparse
import secrets
import sys

from pydantic import ValidationError
from sqlalchemy import delete, func, select

from .db import models as m
from .db.session import Database, upgrade
from .schemas.auth import SignupIn
from .seed import TEAM
from .services import mail, meet, quota, security
from .settings import Settings

MB = 1024 * 1024


def _db(cfg: Settings) -> Database:
    upgrade(cfg.db_url)
    return Database(cfg.db_url)


def users(cfg: Settings, out=sys.stdout) -> list[dict]:
    db = _db(cfg)
    since = quota.since_iso()
    rows = []
    with db.session() as s:
        for u in s.execute(select(m.User).order_by(m.User.user_id)).scalars():
            count, audio = s.execute(select(func.count(), func.coalesce(func.sum(m.Meeting.audio_duration_ms), 0))
                                     .where(m.Meeting.host_user_id == u.user_id, m.Meeting.is_demo == 0,
                                            m.Meeting.created_at >= since)).one()
            rows.append({"user_id": u.user_id, "email": u.email, "display_name": u.display_name,
                         "created_at": u.created_at, "meetings_24h": count, "audio_min_24h": round(audio / 60_000, 1),
                         "storage_mb": round(quota.storage_used_bytes(s, cfg, u.user_id) / MB, 1)})
    db.engine.dispose()
    print(f"{'id':>4}  {'email':<32} {'name':<16} {'created':<20} {'mtg/24h':>7} {'min/24h':>8} {'MB':>8}", file=out)
    for r in rows:
        print(f"{r['user_id']:>4}  {r['email'][:32]:<32} {r['display_name'][:16]:<16} {r['created_at'][:19]:<20} "
              f"{r['meetings_24h']:>7} {r['audio_min_24h']:>8} {r['storage_mb']:>8}", file=out)
    return rows


def usage(cfg: Settings, out=sys.stdout) -> dict:
    db = _db(cfg)
    with db.session() as s:
        count, audio = s.execute(select(func.count(), func.coalesce(func.sum(m.Meeting.audio_duration_ms), 0))
                                 .where(m.Meeting.is_demo == 0, m.Meeting.created_at >= quota.since_iso())).one()
        accounts = s.execute(select(func.count()).select_from(m.User)).scalar_one()
    db.engine.dispose()
    r = {"accounts": accounts, "meetings_24h": count, "audio_min_24h": round(audio / 60_000, 1),
         "daily_audio_min_limit": cfg.daily_audio_min_limit or None}
    limit = f" of {cfg.daily_audio_min_limit}" if cfg.daily_audio_min_limit else " (no server limit set)"
    print(f"accounts: {accounts}; last 24 h: {count} meeting(s), {r['audio_min_24h']} audio minute(s){limit}", file=out)
    print("(meetings deleted today are counted by the running server only)", file=out)
    return r


def lock(cfg: Settings, email: str, show_password: bool = False, out=sys.stdout) -> bool:
    db = _db(cfg)
    password = secrets.token_urlsafe(18)
    with db.session() as s:
        u = s.execute(select(m.User).where(func.lower(m.User.email) == email.strip().lower())).scalar_one_or_none()
        if u is None:
            print(f"no account with e-mail {email}", file=out)
            db.engine.dispose()
            return False
        u.password_hash = security.hash_password(password)
        n = s.execute(delete(m.SessionRow).where(m.SessionRow.user_id == u.user_id)).rowcount
    db.engine.dispose()
    print(f"locked {email}: {n} session(s) signed out, password replaced", file=out)
    if show_password:
        print(f"new password (share privately, ask them to change it on the Profile page): {password}", file=out)
    return True


def add(cfg: Settings, email: str, display_name: str, full_name: str | None = None,
        nicknames: list[str] | None = None, out=sys.stdout) -> str | None:
    """Create one account (sign-up is closed on the shared server). Returns the one-time password, None on error."""
    team = {d.lower(): (full, nicks) for d, full, _key, nicks in TEAM}
    known_full, known_nicks = team.get(display_name.strip().lower(), (None, []))
    password = secrets.token_urlsafe(12)
    try:
        body = SignupIn(email=email, password=password, display_name=display_name,
                        full_name=full_name or known_full or display_name,
                        nicknames=nicknames if nicknames is not None else known_nicks)
    except ValidationError as e:
        print(f"not created: {e.errors()[0]['loc'][0]}: {e.errors()[0]['msg']}", file=out)
        return None
    db = _db(cfg)
    try:
        with db.session() as s:
            for field, col, value in (("email", m.User.email, body.email),
                                      ("display name", m.User.display_name, body.display_name)):
                if s.execute(select(m.User.user_id).where(func.lower(col) == value.lower())).first():
                    print(f"not created: {field} {value!r} is already used", file=out)
                    return None
            u = m.User(email=body.email, password_hash=security.hash_password(password), full_name=body.full_name,
                       display_name=body.display_name)
            u.nicknames = [m.Nickname(nickname=n) for n in body.nicknames if n.lower() != body.display_name.lower()]
            s.add(u)
    finally:
        db.engine.dispose()
    print(f"created {body.email} ({body.display_name}, {body.full_name})", file=out)
    print(f"one-time password (send it privately, they change it on the Profile page): {password}", file=out)
    return password


def mail_test(cfg: Settings, email: str, out=sys.stdout) -> bool:
    if not cfg.mail_on:
        print("mail is off (SMTP_HOST is empty)", file=out)
        return False
    target = email.strip()
    if "@" not in target or any(c.isspace() for c in target):
        print("not sent: invalid e-mail address", file=out)
        return False
    try:
        mail.send_test(cfg, target)
    except Exception as exc:
        print(f"not sent: {mail.safe_error(exc)}", file=out)
        return False
    print("sent", file=out)
    return True


def meet_test(cfg: Settings, out=sys.stdout) -> bool:
    if not cfg.meet_on:
        print("not created: Meet is off (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / GOOGLE_REFRESH_TOKEN missing)",
              file=out)
        return False
    try:
        link = meet.create_link(cfg)
    except meet.MeetError as exc:
        print(f"not created: {exc}", file=out)
        return False
    print(link, file=out)
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m backend.admin", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("users", help="list accounts with their usage")
    sub.add_parser("usage", help="server totals for the last 24 hours")
    lk = sub.add_parser("lock", help="sign an account out everywhere and replace its password")
    lk.add_argument("email")
    lk.add_argument("--show-password", action="store_true", help="print the new random password (to give it back)")
    ad = sub.add_parser("add", help="create one team account (sign-up is closed on the shared server)")
    ad.add_argument("email")
    ad.add_argument("display_name", help='name shown in the app, e.g. "M.Nhật"')
    ad.add_argument("--full-name", help="default: from the team list in backend/seed.py, else the display name")
    ad.add_argument("--nickname", action="append", dest="nicknames", help="repeat for several (default: team list)")
    mt = sub.add_parser("mail-test", help="send one sample e-mail right now to test SMTP settings")
    mt.add_argument("email")
    sub.add_parser("meet-test", help="create one Google Meet link right now to test OAuth settings")
    a = ap.parse_args(argv)
    cfg = Settings.from_env()
    if a.cmd == "users":
        users(cfg)
    elif a.cmd == "usage":
        usage(cfg)
    elif a.cmd == "add":
        return 0 if add(cfg, a.email, a.display_name, a.full_name, a.nicknames) else 1
    elif a.cmd == "mail-test":
        return 0 if mail_test(cfg, a.email) else 1
    elif a.cmd == "meet-test":
        return 0 if meet_test(cfg) else 1
    else:
        return 0 if lock(cfg, a.email, a.show_password) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
