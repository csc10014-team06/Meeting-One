"""Repository functions (successor of the draft store.py): store pipeline results, export the agreed JSON formats."""
from __future__ import annotations

import json

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import models as m


def participants(s: Session, meeting: m.Meeting) -> list[m.User]:
    return [p.user for p in sorted(meeting.participants, key=lambda p: (p.role != "host", p.user.display_name.lower()))]


def participant_by_name(s: Session, meeting: m.Meeting, name: str | None) -> m.User | None:
    if not name:
        return None
    n = name.strip().lower()
    hits = [u for u in participants(s, meeting) if u.display_name.lower() == n]
    return hits[0] if len(hits) == 1 else None


def is_participant(meeting: m.Meeting, user_id: int) -> bool:
    return any(p.user_id == user_id for p in meeting.participants)


def pipeline_participants(s: Session, meeting: m.Meeting) -> list[dict]:
    """-> ai.pipeline participants: display_name (unique), aliases (nicknames + full name), active voice sample."""
    out = []
    for u in participants(s, meeting):
        aliases = [n.nickname for n in u.nicknames]
        if u.full_name and u.full_name.lower() != u.display_name.lower():
            aliases.append(u.full_name)
        sample = u.active_sample
        out.append({"display_name": u.display_name, "aliases": aliases,
                    "sample_paths": [sample.file_path] if sample else []})
    return out


def clear_results(s: Session, meeting_id: str, *, keep_transcript: bool = False) -> None:
    """Re-processing (only before confirm) replaces tasks (+ evidence) and, unless kept, speakers and segments."""
    s.execute(delete(m.Evidence).where(m.Evidence.meeting_id == meeting_id))
    s.execute(delete(m.Task).where(m.Task.meeting_id == meeting_id))
    if not keep_transcript:
        s.execute(delete(m.Segment).where(m.Segment.meeting_id == meeting_id))
        s.execute(delete(m.Speaker).where(m.Speaker.meeting_id == meeting_id))
    s.flush()
    s.expire_all()


def save_transcript(s: Session, meeting: m.Meeting, transcript: dict, report: dict) -> None:
    """Speakers named by voice samples are linked to the participant with that display_name; the cosine score is
    kept for display only (rule 2)."""
    clear_results(s, meeting.meeting_id)
    scores = {r.get("speaker_id"): r.get("similarity") for r in (report or {}).get("speakers", []) if r.get("speaker_id")}
    for sp in transcript["speakers"]:
        user = participant_by_name(s, meeting, sp["display_name"])
        s.add(m.Speaker(meeting_id=meeting.meeting_id, speaker_id=sp["speaker_id"],
                        display_name=user.display_name if user else sp["display_name"],
                        user_id=user.user_id if user else None,
                        named_by="voice_profile" if sp["display_name"] else None,
                        match_score=scores.get(sp["speaker_id"]) if sp["display_name"] else None))
    s.flush()
    for seg in transcript["segments"]:
        s.add(m.Segment(meeting_id=meeting.meeting_id, segment_id=seg["segment_id"], speaker_id=seg["speaker_id"],
                        start_ms=seg["start_ms"], end_ms=seg["end_ms"], text=seg["text"]))
    a = transcript.get("audio") or {}
    if a.get("duration_ms"):
        meeting.audio_duration_ms = a["duration_ms"]
    if a.get("language"):
        meeting.language = a["language"]
    s.flush()


def apply_voice_matches(s: Session, meeting: m.Meeting, matches: list[dict]) -> None:
    """Re-match result -> speakers. Names the host chose ("reviewer") are never overwritten; a voice the model no
    longer recognises loses its old suggestion (never guess, P02). The score is display only (rule 2)."""
    by_id = {r["speaker_id"]: r for r in matches}
    for sp in speakers(s, meeting.meeting_id):
        if sp.named_by == "reviewer" or sp.speaker_id not in by_id:
            continue
        r = by_id[sp.speaker_id]
        user = participant_by_name(s, meeting, r.get("assigned_to"))
        if user:
            sp.user_id, sp.display_name, sp.named_by = user.user_id, user.display_name, "voice_profile"
            sp.match_score = r.get("similarity")
        else:
            sp.user_id = sp.display_name = sp.named_by = sp.match_score = None
        sp.updated_at = m.now_iso()
    s.flush()


def save_tasks(s: Session, meeting: m.Meeting, tasks: dict) -> None:
    """Every AI task starts as draft (rule 1); evidence is mandatory (rule 5)."""
    clear_results(s, meeting.meeting_id, keep_transcript=True)
    speakers = {sp.speaker_id: sp for sp in s.execute(select(m.Speaker).where(
        m.Speaker.meeting_id == meeting.meeting_id)).scalars()}
    for t in tasks["tasks"]:
        if not t["evidence"]:
            raise ValueError(f"{t['task_id']} has no evidence (rule 5)")
        sid = t["assignee"]["speaker_id"]
        name = t["assignee"]["display_name"]
        user_id = None
        if sid and sid in speakers:
            user_id = speakers[sid].user_id
        if user_id is None:
            u = participant_by_name(s, meeting, name)
            user_id = u.user_id if u else None
        task = m.Task(meeting_id=meeting.meeting_id, task_id=t["task_id"], title=t["title"],
                      assignee_speaker_id=sid if sid in speakers else None, assignee_display_name=name,
                      assignee_user_id=user_id, deadline=t["deadline"], deadline_text=t.get("deadline_text"),
                      confidence=t.get("confidence"), source="ai")
        task.evidence = [m.Evidence(meeting_id=meeting.meeting_id, task_id=t["task_id"], position=i,
                                    segment_id=e["segment_id"], quote=e["quote"])
                         for i, e in enumerate(t["evidence"], 1)]
        s.add(task)
    meeting.summary = tasks.get("summary")
    s.flush()


def save_run(s: Session, meeting_id: str, step: str, model: str | None, started_at: str, ok: bool,
             info: dict | None) -> None:
    s.add(m.PipelineRun(meeting_id=meeting_id, step=step, model=model, started_at=started_at,
                        finished_at=m.now_iso(), ok=int(ok),
                        info=json.dumps(info, ensure_ascii=False, default=str) if info else None))


def segments(s: Session, meeting_id: str) -> list[m.Segment]:
    return list(s.execute(select(m.Segment).where(m.Segment.meeting_id == meeting_id)
                          .order_by(m.Segment.start_ms, m.Segment.segment_id)).scalars())


def speakers(s: Session, meeting_id: str) -> list[m.Speaker]:
    return list(s.execute(select(m.Speaker).where(m.Speaker.meeting_id == meeting_id)
                          .order_by(m.Speaker.speaker_id)).scalars())


def export_transcript(s: Session, meeting: m.Meeting) -> dict:
    """-> transcript JSON (transcript.schema.json 1.0.0) as currently named/edited."""
    return {
        "format_version": "1.0.0", "meeting_id": meeting.meeting_id, "meeting_date": meeting.meeting_date,
        "timezone": meeting.timezone,
        "audio": {"file_name": meeting.audio_file_name, "duration_ms": meeting.audio_duration_ms or 0,
                  "language": meeting.language},
        "speakers": [{"speaker_id": sp.speaker_id, "display_name": sp.display_name} for sp in speakers(s, meeting.meeting_id)],
        "segments": [{"segment_id": g.segment_id, "speaker_id": g.speaker_id, "start_ms": g.start_ms,
                      "end_ms": g.end_ms, "text": g.text} for g in segments(s, meeting.meeting_id)],
    }


def task_counts(s: Session, meeting_id: str) -> dict:
    rows = s.execute(select(m.Task.review_status, func.count()).where(m.Task.meeting_id == meeting_id)
                     .group_by(m.Task.review_status)).all()
    c = {"draft": 0, "approved": 0, "rejected": 0}
    c.update({k: v for k, v in rows})
    return {"total": sum(c.values()), **c}
