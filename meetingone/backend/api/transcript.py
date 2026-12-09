"""Transcript and speakers: GET transcript, GET speakers, PUT speaker name, POST speakers/confirm (checkpoint 1)."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from ai.errors import PipelineError

from ..db import models as m
from ..db import repo
from . import serialize
from .deps import MeetingAccess, access, db
from .errors import ApiError, conflict, invalid, not_found

router = APIRouter(tags=["Transcript"])


def _need_transcript(s: Session, mt: m.Meeting) -> list[m.Segment]:
    segs = repo.segments(s, mt.meeting_id)
    if not segs:
        raise ApiError(409, "not_ready", "the transcript is not ready yet", {"status": mt.status})
    return segs


@router.get("/meetings/{meeting_id}/transcript")
def get_transcript(a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    _need_transcript(s, a.meeting)
    return repo.export_transcript(s, a.meeting)


@router.get("/meetings/{meeting_id}/speakers", tags=["Speakers"])
def list_speakers(a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    segs = _need_transcript(s, a.meeting)
    return {"speakers": [serialize.speaker(sp, segs) for sp in repo.speakers(s, a.meeting.meeting_id)]}


class SpeakerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int | None = None
    guest_id: int | None = None
    display_name: str | None = None


@router.put("/meetings/{meeting_id}/speakers/{speaker_id}", tags=["Speakers"])
def name_speaker(speaker_id: str, body: SpeakerUpdate, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    a.require_editable()
    mt = a.meeting
    if mt.status not in ("awaiting_speakers", "done"):
        raise conflict("speakers can be named once the transcript is ready", {"status": mt.status})
    sp = s.get(m.Speaker, (mt.meeting_id, speaker_id))
    if sp is None:
        raise not_found("speaker")
    fields = body.model_fields_set
    if not fields:
        raise invalid("give user_id, guest_id or display_name")
    if body.user_id is not None and body.guest_id is not None:
        raise invalid("give either user_id or guest_id, not both")
    if body.user_id is not None:
        if not repo.is_participant(mt, body.user_id):
            raise invalid("user is not a participant of this meeting", {"field": "user_id"})
        user = s.get(m.User, body.user_id)
        sp.user_id, sp.guest_id, sp.display_name = user.user_id, None, user.display_name
    elif body.guest_id is not None:
        g = next((x for x in mt.guests if x.guest_id == body.guest_id), None)
        if g is None:
            raise invalid("not a guest of this meeting", {"field": "guest_id"})
        sp.user_id, sp.guest_id, sp.display_name = None, g.guest_id, g.display_name
    else:
        name = repo.clean_name(body.display_name) or None  # NFC + whitespace collapsed, like guest names
        if name and len(name) > 60:
            raise invalid("display_name is too long", {"field": "display_name"})
        if name and not repo.name_ok(name):
            raise invalid(repo.NAME_RULE, {"field": "display_name"})
        sp.user_id, sp.guest_id, sp.display_name = None, None, name
    sp.named_by = "reviewer" if sp.display_name else None
    sp.match_score = None if sp.named_by == "reviewer" else sp.match_score
    s.flush()      # the speakers_rename trigger renames + reassigns the tasks of this speaker
    s.expire_all()
    segs = repo.segments(s, mt.meeting_id)
    return serialize.speaker(s.get(m.Speaker, (mt.meeting_id, speaker_id)), segs)


@router.post("/meetings/{meeting_id}/speakers/rematch", tags=["Speakers"])
def rematch_speakers(request: Request, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """Checkpoint 1 helper: match the voices again with the participants' current voice samples (ECAPA + Hungarian on
    the stored audio, no paid API call). Names the host picked stay. Takes up to a minute on a long meeting."""
    a.require_host()
    mt = a.meeting
    if mt.status != "awaiting_speakers":
        raise conflict("voices can only be matched while the meeting waits for names", {"status": mt.status})
    segs = _need_transcript(s, mt)
    people = repo.pipeline_participants(s, mt)
    audio = mt.playback_path if mt.playback_path and Path(mt.playback_path).exists() else mt.audio_path
    try:
        matches = request.app.state.adapter.match_speakers(
            Path(audio), [{"speaker_id": g.speaker_id, "start_ms": g.start_ms, "end_ms": g.end_ms} for g in segs], people)
    except PipelineError as e:
        raise ApiError(422 if e.code == "invalid_request" else 500, e.code, e.message) from e
    repo.apply_voice_matches(s, mt, matches)
    s.expire_all()
    segs = repo.segments(s, mt.meeting_id)
    return {"speakers": [serialize.speaker(sp, segs) for sp in repo.speakers(s, mt.meeting_id)],
            "matched": sum(1 for r in matches if r.get("assigned_to")),
            "without_sample": [p["display_name"] for p in people if not p["sample_paths"]]}


@router.post("/meetings/{meeting_id}/speakers/confirm", status_code=202, tags=["Speakers"])
def confirm_speakers(request: Request, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    a.require_host()
    mt = a.meeting
    if mt.status != "awaiting_speakers":
        raise conflict("speakers can only be confirmed while the meeting waits for names", {"status": mt.status})
    mt.status, mt.progress, mt.review_state, mt.status_message = "summarizing", 75, None, "summary + tasks"
    s.commit()
    request.app.state.jobs.submit(mt.meeting_id, "llm")
    return serialize.meeting(mt, a.user, repo.task_counts(s, mt.meeting_id))
