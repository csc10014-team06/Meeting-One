"""Admin tools for the host of the shared server (D16). Run from meetingone/ with the server's .env:

    python -m backend.admin users            every account: meetings and audio minutes in the last 24 h, storage
    python -m backend.admin usage            server totals for the last 24 h (compare with DAILY_AUDIO_MIN_LIMIT)
    python -m backend.admin lock <email>     sign the account out everywhere and replace its password with a random one

Locking needs no database change: the person can no longer sign in, and their data stays for the host to review.
To give the account back, the host runs `lock` and shares the printed one-time password privately (it is printed
only with --show-password)."""
from __future__ import annotations

import argparse
import secrets
import sys

from sqlalchemy import delete, func, select

from .db import models as m
from .db.session import Database, upgrade
from .services import quota, security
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m backend.admin", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("users", help="list accounts with their usage")
    sub.add_parser("usage", help="server totals for the last 24 hours")
    lk = sub.add_parser("lock", help="sign an account out everywhere and replace its password")
    lk.add_argument("email")
    lk.add_argument("--show-password", action="store_true", help="print the new random password (to give it back)")
    a = ap.parse_args(argv)
    cfg = Settings.from_env()
    if a.cmd == "users":
        users(cfg)
    elif a.cmd == "usage":
        usage(cfg)
    else:
        return 0 if lock(cfg, a.email, a.show_password) else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
