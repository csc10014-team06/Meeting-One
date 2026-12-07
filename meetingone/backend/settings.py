"""Backend settings, read from meetingone/.env and the environment (real environment variables win)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ai.config import load_env

ROOT = Path(__file__).resolve().parents[1]  # meetingone/


def _int(name: str, default: int) -> int:
    v = os.environ.get(name, "").strip()
    return int(v) if v else default


def _float(name: str, default: float) -> float:
    v = os.environ.get(name, "").strip()
    return float(v) if v else default


@dataclass
class Settings:
    data_dir: Path = ROOT / "var"
    database_url: str = ""
    session_days: int = 14
    job_workers: int = 1
    pipeline: str = "fake"          # fake | real
    max_upload_mb: int = 200
    cookie_name: str = "mo_session"
    allowed_origins: list[str] = field(default_factory=lambda: [
        "http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:8000", "http://127.0.0.1:8000"])
    frontend_dist: Path = ROOT / "frontend" / "dist"
    env_file: Path = ROOT / ".env"
    fake_delay: float = 0.4         # seconds per fake pipeline step (shows progress in the UI)
    fake_fail: str = ""             # "speech" | "llm": the fake adapter fails once (demo of the error + retry path)
    min_voice_ms: int = 20_000
    login_max_failures: int = 5
    login_window_s: int = 600
    # --- Ask the meeting (owner: Ask member; other streams add their own block below, never inside this one) ---
    ask_max_per_min: int = 10       # questions per user per minute (429 rate_limited above it)
    ask_max_question_chars: int = 500
    ask_timeout_s: int = 60          # one Gemini request; a person is waiting, unlike the batch pipeline (300 s)
    ask_retries: int = 2             # Gemini attempts per model (the pipeline's LLM_RETRIES=6 is for batch jobs)
    ask_min_quote_chars: int = 8     # shorter quotes count only when they are the whole segment ("Đồng ý.")

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'meetingone.db').as_posix()}"

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Settings":
        env_file = env_file or ROOT / ".env"
        load_env(env_file)
        e = os.environ
        data_dir = Path(e.get("DATA_DIR", "").strip() or ROOT / "var")
        if not data_dir.is_absolute():
            data_dir = ROOT / data_dir
        origins = [o.strip() for o in e.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
        s = cls(
            data_dir=data_dir,
            database_url=e.get("MEETINGONE_DATABASE_URL", "").strip(),
            session_days=_int("SESSION_DAYS", 14),
            job_workers=_int("JOB_WORKERS", 1),
            pipeline=(e.get("PIPELINE", "").strip() or "fake").lower(),
            max_upload_mb=_int("MAX_UPLOAD_MB", 200),
            env_file=env_file,
            fake_delay=_float("FAKE_DELAY", 0.4),
            fake_fail=e.get("FAKE_FAIL", "").strip().lower(),
            # --- Ask the meeting ---
            ask_max_per_min=_int("ASK_MAX_PER_MIN", 10),
            ask_max_question_chars=_int("ASK_MAX_QUESTION_CHARS", 500),
            ask_timeout_s=_int("ASK_TIMEOUT_S", 60),
            ask_retries=_int("ASK_RETRIES", 2),
            ask_min_quote_chars=_int("ASK_MIN_QUOTE_CHARS", 8),
        )
        if origins:
            s.allowed_origins = origins
        return s


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
