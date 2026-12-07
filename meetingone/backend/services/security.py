"""Passwords (Argon2id), session tokens (random, only the SHA-256 is stored), sign-in rate limit (in memory)."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_ph = PasswordHasher()  # argon2id defaults
MIN_PASSWORD = 8


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(hashed: str, password: str) -> bool:
    try:
        return _ph.verify(hashed, password)
    except (VerificationError, InvalidHashError):
        return False


# a real hash to verify against when the email is unknown, so both cases take the same time
_DUMMY = _ph.hash(secrets.token_hex(16))


def burn_time(password: str) -> None:
    verify_password(_DUMMY, password)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LoginLimiter:
    """max_failures events per key within window_s, then the key is locked for window_s. max_failures <= 0 = off.

    Used for failed sign-ins per (email, client IP) and per client IP, and for sign-ups per client IP."""

    def __init__(self, max_failures: int = 5, window_s: int = 600):
        self.max, self.window = max_failures, window_s
        self._fails: dict[str, deque] = defaultdict(deque)
        self._locked: dict[str, float] = {}
        self._lock = threading.Lock()

    def retry_after(self, email: str) -> int:
        if self.max <= 0:
            return 0
        with self._lock:
            until = self._locked.get(email.lower())
            if until and until > time.monotonic():
                return int(until - time.monotonic()) + 1
            self._locked.pop(email.lower(), None)
            return 0

    def failure(self, email: str) -> None:
        if self.max <= 0:
            return
        k, now = email.lower(), time.monotonic()
        with self._lock:
            q = self._fails[k]
            q.append(now)
            while q and q[0] < now - self.window:
                q.popleft()
            if len(q) >= self.max:
                self._locked[k] = now + self.window
                q.clear()

    def success(self, email: str) -> None:
        with self._lock:
            self._fails.pop(email.lower(), None)
