"""Upload quotas for the shared server (D18). All limits are 0 = off, so localhost behaves as before.
QUOTA_EXEMPT_EMAILS (host .env) lets specific accounts skip quota_meetings_per_day only; other quotas still apply.

Windows are rolling 24 hours (no time-zone question). Deleting a meeting must not give the quota back, otherwise a
stranger could upload, delete and upload again on the team's API bill: deletions inside the window are kept in an
in-memory book (lost on restart, which only the host can trigger). Uploads still in flight are reserved in the same
book under one lock, so 30 parallel uploads from one account cannot all pass the count check.
The audio length is measured by decoding the file (a header can lie about it), at most DECODES at a time."""
from __future__ import annotations

import datetime as dt
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ai.speech.audio import ffmpeg_exe
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..api.errors import ApiError
from ..db import models as m
from ..settings import Settings
from . import storage

WINDOW_S = 24 * 3600
MB = 1024 * 1024


@dataclass
class Used:
    created_at: float  # unix time
    host_user_id: int | None
    audio_ms: int


DECODE_TIMEOUT_S = 180
_decodes = threading.BoundedSemaphore(2)


class UsageBook:
    """Usage the database does not show: meetings deleted within the last 24 hours, and uploads in flight.
    Hold `lock` around "check the quota + reserve" so parallel requests see each other's reservations."""

    def __init__(self):
        self._deleted: list[Used] = []
        self._pending: dict[str, Used] = {}
        self.lock = threading.RLock()

    def add_deleted(self, meeting: m.Meeting) -> None:
        with self.lock:
            self._deleted.append(Used(_unix(meeting.created_at), meeting.host_user_id, meeting.audio_duration_ms or 0))

    def recent(self) -> list[Used]:
        cutoff = time.time() - WINDOW_S
        with self.lock:
            self._deleted = [r for r in self._deleted if r.created_at > cutoff]
            return self._deleted + list(self._pending.values())

    def reserve(self, user_id: int) -> str:
        token = secrets.token_hex(8)
        with self.lock:
            self._pending[token] = Used(time.time(), user_id, 0)
        return token

    def set_audio(self, token: str, audio_ms: int) -> None:
        with self.lock:
            if token in self._pending:
                self._pending[token].audio_ms = audio_ms

    def release(self, token: str | None) -> None:
        """After the meeting row is committed (it counts from the database now) or when the upload failed."""
        with self.lock:
            self._pending.pop(token or "", None)


def _unix(iso: str) -> float:
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def since_iso() -> str:
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=WINDOW_S)
    return t.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _window(s: Session, ledger: UsageBook) -> list[Used]:
    s.commit()  # end this request's read snapshot (SQLite WAL), so uploads other requests committed are seen
    rows = s.execute(select(m.Meeting.created_at, m.Meeting.host_user_id, m.Meeting.audio_duration_ms)
                     .where(m.Meeting.created_at >= since_iso(), m.Meeting.is_demo == 0)).all()
    return [Used(_unix(c), h, d or 0) for c, h, d in rows] + ledger.recent()


def _exceeded(quota: str, limit: int, used: int, oldest: float | None, message: str) -> ApiError:
    retry = int(oldest + WINDOW_S - time.time()) + 1 if oldest else WINDOW_S
    return ApiError(429, "quota_exceeded", message,
                    {"quota": quota, "limit": limit, "used": used, "retry_after_s": max(retry, 1)})


def storage_used_bytes(s: Session, cfg: Settings, user_id: int) -> int:
    ids = s.execute(select(m.Meeting.meeting_id).where(m.Meeting.host_user_id == user_id,
                                                       m.Meeting.is_demo == 0)).scalars()
    total = 0
    for mid in ids:
        for root, _dirs, files in os.walk(storage.meeting_dir(cfg.data_dir, mid)):
            total += sum((Path(root) / f).stat().st_size for f in files)
    return total


def check_disk(cfg: Settings) -> None:
    if cfg.min_free_disk_gb:
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(cfg.data_dir).free
        if free < cfg.min_free_disk_gb * 1024 ** 3:
            raise ApiError(507, "server_storage_full", "the server is almost out of disk space, try again later",
                           {"free_gb": round(free / 1024 ** 3, 1)})


def before_upload(s: Session, cfg: Settings, ledger: UsageBook, user: m.User) -> str:
    """Checks that need no file (meetings per day, storage already full, free disk), then reserves one meeting.
    Returns the reservation token: release it once the meeting row is committed or the upload failed."""
    check_disk(cfg)
    with ledger.lock:
        _before(s, cfg, ledger, user)
        return ledger.reserve(user.user_id)


def _before(s: Session, cfg: Settings, ledger: UsageBook, user: m.User) -> None:
    if cfg.quota_meetings_per_day and user.email.lower() not in cfg.quota_exempt_emails:
        mine = sorted(u.created_at for u in _window(s, ledger) if u.host_user_id == user.user_id)
        if len(mine) >= cfg.quota_meetings_per_day:
            raise _exceeded("meetings_per_day", cfg.quota_meetings_per_day, len(mine), mine[0],
                            f"at most {cfg.quota_meetings_per_day} meetings per 24 hours")
    if cfg.user_storage_mb:
        used = storage_used_bytes(s, cfg, user.user_id)
        if used >= cfg.user_storage_mb * MB:
            raise _exceeded("storage_mb", cfg.user_storage_mb, used // MB, None,
                            f"your meetings use all of your {cfg.user_storage_mb} MB, delete an old one first")


def decoded_duration_ms(path: Path) -> int:
    """Length by decoding the whole file: browser recordings (webm) often have no duration in the header."""
    with _decodes:  # decoding is CPU work inside the request: at most two at a time
        try:
            r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-f", "null", "-"],
                               capture_output=True, text=True, timeout=DECODE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return 0
    times = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if not times:
        return 0
    h, mi, sec = times[-1]
    return int((int(h) * 3600 + int(mi) * 60 + float(sec)) * 1000)


def after_upload(s: Session, cfg: Settings, ledger: UsageBook, user: m.User, path: Path, size: int,
                 token: str | None = None) -> int | None:
    """Checks on the saved file. Returns its length in ms when a length limit is on (None otherwise)."""
    if cfg.user_storage_mb:
        used = storage_used_bytes(s, cfg, user.user_id)
        if used + size > cfg.user_storage_mb * MB:
            raise _exceeded("storage_mb", cfg.user_storage_mb, used // MB, None,
                            f"this file would take you over your {cfg.user_storage_mb} MB")
    if not (cfg.max_audio_min or cfg.quota_audio_min_per_day or cfg.daily_audio_min_limit):
        return None
    dur = decoded_duration_ms(path) or storage.duration_ms(path)  # decoded: the header may understate the length
    if dur <= 0:
        raise ApiError(422, "invalid_request", "could not read the length of this audio file", {"field": "file"})
    minutes = dur / 60_000
    if cfg.max_audio_min and minutes > cfg.max_audio_min:
        raise ApiError(413, "audio_too_long", f"the recording is longer than {cfg.max_audio_min} minutes",
                       {"max_audio_min": cfg.max_audio_min, "audio_min": round(minutes, 1)})
    with ledger.lock:
        _minutes(s, cfg, ledger, user, minutes)
        if token:
            ledger.set_audio(token, dur)
    return dur


def _minutes(s: Session, cfg: Settings, ledger: UsageBook, user: m.User, minutes: float) -> None:
    window = _window(s, ledger)
    if cfg.quota_audio_min_per_day:
        mine = [u for u in window if u.host_user_id == user.user_id]
        used = sum(u.audio_ms for u in mine) / 60_000
        if used + minutes > cfg.quota_audio_min_per_day:
            raise _exceeded("audio_min_per_day", cfg.quota_audio_min_per_day, round(used),
                            min((u.created_at for u in mine), default=None),
                            f"at most {cfg.quota_audio_min_per_day} minutes of audio per 24 hours")
    if cfg.daily_audio_min_limit:
        used = sum(u.audio_ms for u in window) / 60_000
        if used + minutes > cfg.daily_audio_min_limit:
            raise _exceeded("server_audio_min_per_day", cfg.daily_audio_min_limit, round(used),
                            min((u.created_at for u in window), default=None),
                            "the server has reached today's audio limit, try again later")
