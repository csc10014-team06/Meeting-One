"""Repository functions (successor of the draft store.py): store pipeline results, export the agreed JSON formats."""
from __future__ import annotations

import json
import logging
import unicodedata

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import models as m

log = logging.getLogger("meetingone")
NAME_RULE = "a name needs a letter or digit and no invisible or control characters"


def participants(s: Session, meeting: m.Meeting) -> list[m.User]:
    return [p.user for p in sorted(meeting.participants, key=lambda p: (p.role != "host", p.user.display_name.lower()))]


def participant_by_name(s: Session, meeting: m.Meeting, name: str | None) -> m.User | None:
    n = norm_name(name)
    if not n:
        return None
    hits = [u for u in participants(s, meeting) if norm_name(u.display_name) == n]
    return hits[0] if len(hits) == 1 else None


def is_participant(meeting: m.Meeting, user_id: int) -> bool:
    return any(p.user_id == user_id for p in meeting.participants)


def clean_name(name: str | None) -> str:
    """A typed name as stored: Unicode NFC (a decomposed 'ậ' == the precomposed one) + whitespace collapsed."""
    return " ".join(unicodedata.normalize("NFC", name or "").split())


def name_ok(name: str) -> bool:
    """No control/format characters (zero-width space, bidi overrides...) and at least one letter or digit."""
    return not any(unicodedata.category(c) in ("Cc", "Cf") for c in name) and any(c.isalnum() for c in name)


def norm_name(name: str | None) -> str:
    """NFC + whitespace collapsed + casefold: 'n.nhật' == 'N.NHẬT', but N.Nhật and M.Nhật stay different."""
    return clean_name(name).casefold()


def user_names(u: m.User) -> set[str]:
    """Every name a person is called by (display_name, full name, nicknames), normalised."""
    return {norm_name(u.display_name), norm_name(u.full_name), *(norm_name(x.nickname) for x in u.nicknames)}


def guests(meeting: m.Meeting) -> list[m.Guest]:
    return sorted(meeting.guests, key=lambda g: g.guest_id)


def guest_by_name(meeting: m.Meeting, name: str | None) -> m.Guest | None:
    """A guest never wins over a participant: a name any participant is called by (e.g. after a rename) is not a
    guest's."""
    n = norm_name(name)
    if not n or any(n in user_names(p.user) for p in meeting.participants):
        return None
    hits = [g for g in guests(meeting) if norm_name(g.display_name) == n]
    return hits[0] if len(hits) == 1 else None


def name_taken(s: Session, meeting: m.Meeting, name: str, ignore_guest_id: int | None = None) -> bool:
    """A guest name must not equal a participant's display_name, nickname or full name, nor another guest (D16)."""
    n = norm_name(name)
    if any(n in user_names(u) for u in participants(s, meeting)):
        return True
    return any(norm_name(g.display_name) == n for g in guests(meeting) if g.guest_id != ignore_guest_id)


def pipeline_participants(s: Session, meeting: m.Meeting) -> list[dict]:
    """-> ai.pipeline participants: display_name (unique), aliases (nicknames + full name), active voice sample."""
    out, taken = [], set()
    for u in participants(s, meeting):
        taken |= user_names(u)
        aliases = [n.nickname for n in u.nicknames]
        if u.full_name and u.full_name.lower() != u.display_name.lower():
            aliases.append(u.full_name)
        sample = u.active_sample
        out.append({"display_name": u.display_name, "aliases": aliases,
                    "sample_paths": [sample.file_path] if sample else []})
    for g in guests(meeting):  # guests: a name only, no voice sample (D16)
        if norm_name(g.display_name) in taken:  # a participant was renamed to a guest's name later: the person wins
            log.warning("meeting %s: guest %s has a participant's name, left out of the pipeline",
                        meeting.meeting_id, g.guest_id)
            continue
        out.append({"display_name": g.display_name, "aliases": [], "sample_paths": []})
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
    """Speakers named by voice samples are linked to the participant (else the guest) with that display_name; the
    cosine score is kept for display only (rule 2)."""
    clear_results(s, meeting.meeting_id)
    scores = {r.get("speaker_id"): r.get("similarity") for r in (report or {}).get("speakers", []) if r.get("speaker_id")}
    for sp in transcript["speakers"]:
        user = participant_by_name(s, meeting, sp["display_name"])
        guest = None if user else guest_by_name(meeting, sp["display_name"])
        s.add(m.Speaker(meeting_id=meeting.meeting_id, speaker_id=sp["speaker_id"],
                        display_name=user.display_name if user else guest.display_name if guest else sp["display_name"],
                        user_id=user.user_id if user else None, guest_id=guest.guest_id if guest else None,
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
        # Guests have no voice sample today, so the guest branch only matters if guests ever get samples.
        guest = None if user else guest_by_name(meeting, r.get("assigned_to"))
        if user or guest:
            sp.user_id, sp.guest_id = (user.user_id, None) if user else (None, guest.guest_id)
            sp.display_name, sp.named_by = (user or guest).display_name, "voice_profile"
            sp.match_score = r.get("similarity")
        else:
            sp.user_id = sp.guest_id = sp.display_name = sp.named_by = sp.match_score = None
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
        sid = sid if sid in speakers else None
        user_id = guest_id = None
        if sid:
            user_id, guest_id = speakers[sid].user_id, speakers[sid].guest_id
        if user_id is None and guest_id is None:
            u = participant_by_name(s, meeting, name)
            g = None if u else guest_by_name(meeting, name)
            user_id, guest_id = (u.user_id if u else None), (g.guest_id if g else None)
        task = m.Task(meeting_id=meeting.meeting_id, task_id=t["task_id"], title=t["title"], deadline=t["deadline"],
                      deadline_text=t.get("deadline_text"), confidence=t.get("confidence"), source="ai")
        # The AI gives 0 or 1 assignee (D17): one row when it named someone or a speaker, none otherwise (P02).
        if sid or name or user_id is not None or guest_id is not None:
            task.assignees = [m.TaskAssignee(meeting_id=meeting.meeting_id, task_id=t["task_id"], position=1,
                                             user_id=user_id, guest_id=guest_id, speaker_id=sid, display_name=name)]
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


def assignee_row(s: Session, meeting: m.Meeting, task_id: str, position: int, *, user_id: int | None = None,
                 guest_id: int | None = None) -> m.TaskAssignee:
    """A row for a participant account or a guest of the meeting (the caller checked which). speaker_id is set only
    when that person speaks as exactly one speaker of the meeting."""
    if user_id is not None:
        name = s.get(m.User, user_id).display_name
        spk = [sp.speaker_id for sp in speakers(s, meeting.meeting_id) if sp.user_id == user_id]
    else:
        name = next(g.display_name for g in meeting.guests if g.guest_id == guest_id)
        spk = [sp.speaker_id for sp in speakers(s, meeting.meeting_id) if sp.guest_id == guest_id]
    return m.TaskAssignee(meeting_id=meeting.meeting_id, task_id=task_id, position=position, user_id=user_id,
                          guest_id=guest_id, display_name=name, speaker_id=spk[0] if len(spk) == 1 else None)


def task_counts(s: Session, meeting_id: str) -> dict:
    rows = s.execute(select(m.Task.review_status, func.count()).where(m.Task.meeting_id == meeting_id)
                     .group_by(m.Task.review_status)).all()
    c = {"draft": 0, "approved": 0, "rejected": 0}
    c.update({k: v for k, v in rows})
    return {"total": sum(c.values()), **c}
