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


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name, "").strip().lower()
    if not v:
        return default
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"{name} must be true or false, got {v!r}")


def _choice(name: str, default: str, allowed: tuple[str, ...]) -> str:
    v = os.environ.get(name, "").strip().lower() or default
    if v not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}, got {v!r}")
    return v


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
    login_max_failures: int = 5     # per (email, client IP): a stranger cannot lock someone else's account
    login_window_s: int = 600
    # Shared server (D18): anyone may sign up, so these protect the host. 0 / False = off (localhost default).
    cookie_secure: bool = False     # true behind the HTTPS tunnel
    signup_open: bool = True        # emergency switch: false -> sign-up answers 403 signup_closed
    private_directory: bool = False  # GET /users shows only people you share a project/meeting with (+ exact e-mail)
    login_ip_max_failures: int = 0  # failed sign-ins per client IP within login_window_s, then that IP waits
    signup_per_ip_per_hour: int = 0
    quota_meetings_per_day: int = 0     # per person, rolling 24 hours
    quota_exempt_emails: frozenset[str] = frozenset()  # these e-mails skip quota_meetings_per_day (host allowlist)
    quota_audio_min_per_day: int = 0    # per person, rolling 24 hours
    daily_audio_min_limit: int = 0      # whole server, rolling 24 hours
    max_audio_min: int = 0              # one file
    user_storage_mb: int = 0            # meeting files hosted by one person
    min_free_disk_gb: float = 0         # refuse uploads when the data disk has less free space
    max_voice_sec: int = 0              # longest voice sample (the UI asks for about 30 s)
    # --- Ask the meeting (owner: Ask member; other streams add their own block below, never inside this one) ---
    ask_max_per_min: int = 10       # questions per user per minute (429 rate_limited above it)
    ask_max_question_chars: int = 500
    ask_timeout_s: int = 60          # one Gemini request; a person is waiting, unlike the batch pipeline (300 s)
    ask_retries: int = 2             # Gemini attempts per model (the pipeline's LLM_RETRIES=6 is for batch jobs)
    ask_min_quote_chars: int = 8     # shorter quotes count only when they are the whole segment ("Đồng ý.")
    # --- Trello export (D20 plan 2, docs/trello-setup.md) ---
    trello_mode: str = "auto"        # auto: real when key + token + workspace are set, else fake | real | fake | off
    trello_api_key: str = field(default="", repr=False)  # with the token: never in a log or an error message
    trello_token: str = field(default="", repr=False)    # secret of the team's bot account
    trello_workspace_id: str = ""    # the team's Trello workspace: project boards are created in it
    trello_export_emails: frozenset[str] = frozenset()  # only meetings of these hosts are exported; empty = all
    app_base_url: str = ""           # address of the app in the links back from Trello (APP_BASE_URL, else SHARE_URL)
    # --- E-mails over SMTP (D20; empty SMTP_HOST = off) ---
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = field(default="", repr=False)
    mail_from: str = ""
    mail_from_name: str = "MeetingOne"
    app_url: str = "http://localhost:8000"
    # --- Google Meet REST API (empty = off) ---
    google_client_id: str = ""
    google_client_secret: str = field(default="", repr=False)
    google_refresh_token: str = field(default="", repr=False)

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'meetingone.db').as_posix()}"

    @property
    def link_base_url(self) -> str:
        return (self.app_base_url or "http://127.0.0.1:8000").rstrip("/")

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
            login_max_failures=_int("LOGIN_MAX_FAILURES", 5),
            cookie_secure=_bool("COOKIE_SECURE", False),
            signup_open=_bool("SIGNUP_OPEN", True),
            private_directory=_bool("PRIVATE_DIRECTORY", False),
            login_ip_max_failures=_int("LOGIN_IP_MAX_FAILURES", 0),
            signup_per_ip_per_hour=_int("SIGNUP_PER_IP_PER_HOUR", 0),
            quota_meetings_per_day=_int("QUOTA_MEETINGS_PER_DAY", 0),
            quota_exempt_emails=frozenset(x.strip().lower() for x in e.get("QUOTA_EXEMPT_EMAILS", "").split(",")
                                          if x.strip()),
            quota_audio_min_per_day=_int("QUOTA_AUDIO_MIN_PER_DAY", 0),
            daily_audio_min_limit=_int("DAILY_AUDIO_MIN_LIMIT", 0),
            max_audio_min=_int("MAX_AUDIO_MIN", 0),
            user_storage_mb=_int("USER_STORAGE_MB", 0),
            min_free_disk_gb=_float("MIN_FREE_DISK_GB", 0),
            max_voice_sec=_int("MAX_VOICE_SEC", 0),
            # --- Ask the meeting ---
            ask_max_per_min=_int("ASK_MAX_PER_MIN", 10),
            ask_max_question_chars=_int("ASK_MAX_QUESTION_CHARS", 500),
            ask_timeout_s=_int("ASK_TIMEOUT_S", 60),
            ask_retries=_int("ASK_RETRIES", 2),
            ask_min_quote_chars=_int("ASK_MIN_QUOTE_CHARS", 8),
            # --- Trello export ---
            trello_mode=_choice("TRELLO_MODE", "auto", ("auto", "real", "fake", "off")),
            trello_api_key=e.get("TRELLO_API_KEY", "").strip(),
            trello_token=e.get("TRELLO_TOKEN", "").strip(),
            trello_workspace_id=e.get("TRELLO_WORKSPACE_ID", "").strip(),
            trello_export_emails=frozenset(x.strip().lower() for x in e.get("TRELLO_EXPORT_EMAILS", "").split(",")
                                           if x.strip()),
            app_base_url=e.get("APP_BASE_URL", "").strip() or e.get("SHARE_URL", "").strip(),
            # --- E-mails & Google Meet ---
            smtp_host=(smtp_host := e.get("SMTP_HOST", "").strip()),
            smtp_port=_int("SMTP_PORT", 587),
            smtp_user=(smtp_user := e.get("SMTP_USER", "").strip()),
            smtp_password=e.get("SMTP_PASSWORD", ""),
            mail_from=(mail_from := e.get("MAIL_FROM", "").strip() or smtp_user),
            mail_from_name=e.get("MAIL_FROM_NAME", "").strip() or "MeetingOne",
            app_url=(e.get("APP_URL", "").strip() or e.get("SHARE_URL", "").strip() or "http://localhost:8000").rstrip("/"),
            google_client_id=e.get("GOOGLE_CLIENT_ID", "").strip(),
            google_client_secret=e.get("GOOGLE_CLIENT_SECRET", "").strip(),
            google_refresh_token=e.get("GOOGLE_REFRESH_TOKEN", "").strip(),
        )
        if smtp_host and "@" not in mail_from:
            raise ValueError("MAIL_FROM (or SMTP_USER) must contain '@' when SMTP_HOST is set")
        if origins:
            s.allowed_origins = origins
        s.pipeline, s.pipeline_reason = resolve_pipeline(e)
        return s

    @property
    def mail_on(self) -> bool:
        return bool(self.smtp_host)

    @property
    def meet_on(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret and self.google_refresh_token)

    @property
    def quotas_on(self) -> bool:
        return any((self.quota_meetings_per_day, self.quota_audio_min_per_day, self.daily_audio_min_limit,
                    self.max_audio_min, self.user_storage_mb, self.min_free_disk_gb))


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
