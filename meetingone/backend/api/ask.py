"""Ask the meeting: POST /meetings/{meeting_id}/ask (contract stub).

OWNER: the Ask member (see the parallel work plan). Only this file, backend/services/ask.py, the new ai/ask/ package,
backend/tests/test_ask.py, the "Ask the meeting" block of settings.py / .env.example and frontend/src/features/ask/
belong to Ask. The request and response shapes (AskRequest, AskAnswer in docs/openapi.yaml) are the contract.
Rules: answer only from the transcript, every citation checked, nothing stored, never create or change tasks.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .deps import MeetingAccess, access, db
from .errors import ApiError

router = APIRouter(tags=["Ask"])


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=500)


@router.post("/meetings/{meeting_id}/ask")
def ask_meeting(body: AskRequest, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """-> {found, answer, citations: [{segment_id, quote, speaker_id, speaker_name, start_ms, end_ms}]}."""
    raise ApiError(501, "not_implemented", "ask is not implemented yet")
