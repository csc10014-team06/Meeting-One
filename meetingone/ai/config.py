"""Configuration of the AI pipeline, read from environment variables / meetingone/.env (never commit .env)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_LLM_MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1017"


def load_env(path: str | Path = ".env") -> None:
    """Tiny .env reader (no dependency). Real environment variables win over the file."""
    path = Path(path)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _f(name: str, default):
    v = os.environ.get(name, "").strip()
    return type(default)(v) if v else default


@dataclass
class Config:
    # speech (DeepInfra)
    deepinfra_api_key: str = ""
    asr_model: str = "nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B"
    diar_model: str = "nvidia/Nemotron-3-Diarization"
    asr_language: str = "vi"
    asr_workers: int = 4
    speaker_threshold: float = 0.35
    asr_price_per_min: float | None = None
    # LLM (DeepInfra by default; models named gemini-* use the Gemini API)
    llm_api_key: str = ""
    gemini_api_key: str = ""
    llm_model: str = DEFAULT_LLM_MODEL
    llm_fallback_models: list[str] = field(default_factory=list)
    llm_thinking: str | None = None
    llm_timeout: int = 300
    llm_retries: int = 6
    # input limits (same as the API contract / MAX_UPLOAD_MB)
    max_upload_mb: int = 200

    @classmethod
    def from_env(cls, env_file: str | Path | None = ".env") -> "Config":
        """Reads env_file (if it exists) then the environment. Variables: DEEPINFRA_API_KEY, DEEPINFRA_PRICE_PER_MIN,
        ASR_WORKERS, SPEAKER_THRESHOLD, LLM_API_KEY, GEMINI_API_KEY (see llm_key_for), LLM_MODEL, LLM_FALLBACK_MODELS (comma
        separated), LLM_THINKING, LLM_TIMEOUT, LLM_RETRIES, MAX_UPLOAD_MB."""
        if env_file:
            load_env(env_file)
        e = os.environ
        price = e.get("DEEPINFRA_PRICE_PER_MIN", "").strip()
        return cls(
            deepinfra_api_key=e.get("DEEPINFRA_API_KEY", ""),
            asr_workers=_f("ASR_WORKERS", 4),
            speaker_threshold=_f("SPEAKER_THRESHOLD", 0.35),
            asr_price_per_min=float(price) if price else None,
            llm_api_key=e.get("LLM_API_KEY") or e.get("GEMINI_API_KEY") or "",
            gemini_api_key=e.get("GEMINI_API_KEY", ""),
            llm_model=e.get("LLM_MODEL", "").strip() or DEFAULT_LLM_MODEL,
            llm_fallback_models=[m.strip() for m in e.get("LLM_FALLBACK_MODELS", "").split(",") if m.strip()],
            llm_thinking=e.get("LLM_THINKING", "").strip() or None,
            llm_timeout=_f("LLM_TIMEOUT", 300),
            llm_retries=_f("LLM_RETRIES", 6),
            max_upload_mb=_f("MAX_UPLOAD_MB", 200),
        )

    def llm_key_for(self, model: str) -> str:
        """The API key that goes with this model's provider, so a key is only ever sent to the service that issued it.
        gemini-* -> Gemini API: GEMINI_API_KEY, else LLM_API_KEY. Any other model runs on DeepInfra: DEEPINFRA_API_KEY
        (the speech key, same account), else LLM_API_KEY (older .env files put the DeepInfra key there) unless it is a
        Google key ("AIza..."), which never goes to DeepInfra. "" = no usable key for this model."""
        if model.startswith("gemini"):
            return self.gemini_api_key or self.llm_api_key
        if self.deepinfra_api_key:
            return self.deepinfra_api_key
        return "" if self.llm_api_key.startswith("AIza") else self.llm_api_key
