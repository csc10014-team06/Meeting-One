"""Ask one meeting a question and return only server-verified transcript citations."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from ai.llm.gemini import GeminiError

from ..db import repo
from ..services import ask as ask_service
from ..settings import Settings
from .deps import MeetingAccess, access, db, settings
from .errors import ApiError

router = APIRouter(tags=["Ask"])
log = logging.getLogger("meetingone.ask")


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=500)

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be blank")
        return value


@router.post("/meetings/{meeting_id}/ask")
def ask_meeting(body: AskRequest, a: MeetingAccess = Depends(access), s: Session = Depends(db),
                cfg: Settings = Depends(settings)):
    """-> {found, answer, citations: [{segment_id, quote, speaker_id, speaker_name, start_ms, end_ms}]}."""
    if len(body.question) > cfg.ask_max_question_chars:
        raise ApiError(422, "invalid_request", f"question must be at most {cfg.ask_max_question_chars} characters")
    segments = repo.segments(s, a.meeting.meeting_id)
    if not segments:
        raise ApiError(409, "not_ready", "the transcript is not ready yet", {"status": a.meeting.status})
    if not ask_service.check_rate_limit(a.user.user_id, cfg.ask_max_per_min):
        raise ApiError(429, "rate_limited", "too many questions; try again in a minute")
    try:
        return ask_service.answer_question(body.question, a.meeting.meeting_id, segments,
                                           repo.speakers(s, a.meeting.meeting_id), cfg)
    except GeminiError as exc:
        # The provider's error text (model names, quota details) stays in the server log, not in the response.
        log.warning("ask failed for meeting %s: %s", a.meeting.meeting_id, str(exc)[:500])
        raise ApiError(502, "llm_failed", "the AI could not answer right now") from exc
