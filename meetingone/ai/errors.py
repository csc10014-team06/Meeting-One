"""One exception type for the whole AI pipeline. `code` uses the error codes of docs/api-contract.md, so the backend
can put it straight into `{"error": {"code", "message", "details"}}` of a failed meeting status."""
from __future__ import annotations

INVALID_REQUEST = "invalid_request"            # bad input (missing file, bad meeting date, bad transcript, ...)
UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
FILE_TOO_LARGE = "file_too_large"
DIARIZATION_FAILED = "diarization_failed"
ASR_FAILED = "asr_failed"
LLM_FAILED = "llm_failed"
INTERNAL_ERROR = "internal_error"              # configuration (missing API key), invalid output, bugs


class PipelineError(Exception):
    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(f"[{code}] {message}")
        self.code, self.message, self.details = code, message, details or {}

    def to_dict(self) -> dict:
        """-> the error body of the API contract."""
        return {"code": self.code, "message": self.message, "details": self.details}
