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


def resolve_pipeline(env) -> tuple[str, str]:
    """PIPELINE=auto (default): the real AI when both API keys are set, else the fake replay of data/samples.
    PIPELINE=fake / real force a mode. Before this, an .env copied from .env.example said PIPELINE=fake, so the app
    kept replaying the sample meeting even after keys were added."""
    asked = (env.get("PIPELINE", "") or "auto").strip().lower()
    have_speech = bool(env.get("DEEPINFRA_API_KEY", "").strip())
    have_llm = bool((env.get("LLM_API_KEY", "") or env.get("GEMINI_API_KEY", "")).strip())
    missing = [k for k, ok in (("DEEPINFRA_API_KEY", have_speech), ("LLM_API_KEY", have_llm)) if not ok]
    if asked == "fake":
        return "fake", "PIPELINE=fake in .env: every upload replays the sample meeting"
    if asked == "real":
        return "real", ("PIPELINE=real" if not missing else f"PIPELINE=real but {', '.join(missing)} missing: jobs will fail")
    if not missing:
        return "real", "PIPELINE=auto and both API keys are set"
    return "fake", f"PIPELINE=auto and {', '.join(missing)} not set in meetingone/.env: every upload replays the sample meeting"


@dataclass
class Settings:
    data_dir: Path = ROOT / "var"
    database_url: str = ""
    session_days: int = 14
    job_workers: int = 1
    pipeline: str = "fake"          # fake | real (from PIPELINE=auto|fake|real, see resolve_pipeline)
    pipeline_reason: str = ""       # why this mode was chosen (startup log, /health)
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
            pipeline="fake",
            max_upload_mb=_int("MAX_UPLOAD_MB", 200),
            env_file=env_file,
            fake_delay=_float("FAKE_DELAY", 0.4),
            fake_fail=e.get("FAKE_FAIL", "").strip().lower(),
        )
        if origins:
            s.allowed_origins = origins
        s.pipeline, s.pipeline_reason = resolve_pipeline(e)
        return s


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
