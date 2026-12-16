"""Response bodies (plain dicts in the shapes of docs/openapi.yaml)."""
from __future__ import annotations

from ..db import models as m
from ..services.trello import FAKE_PREFIX


def avatar_url(u: m.User | None) -> str | None:
    """The profile picture's URL (a new file name for every new picture, so it can be cached), None = initials."""
    return f"/api/v1/avatars/{u.avatar_file}" if u is not None and u.avatar_file else None


def user(u: m.User) -> dict:
    return {"user_id": u.user_id, "email": u.email, "full_name": u.full_name, "display_name": u.display_name,
            "nicknames": [n.nickname for n in u.nicknames], "has_voice_sample": u.active_sample is not None,
            "avatar_url": avatar_url(u), "trello_username": u.trello_username, "created_at": u.created_at}


def user_brief(u: m.User) -> dict:
    return {"user_id": u.user_id, "display_name": u.display_name, "full_name": u.full_name, "email": u.email,
            "has_voice_sample": u.active_sample is not None, "avatar_url": avatar_url(u)}


def voice_sample(v: m.VoiceSample) -> dict:
    return {"sample_id": v.sample_id, "duration_ms": v.duration_ms, "consent_at": v.consent_at,
            "created_at": v.created_at}


def _error(mt: m.Meeting) -> dict | None:
    if mt.status != "failed":
        return None
    import json
    return {"code": mt.error_code, "message": mt.error_message or "", "details": json.loads(mt.error_details or "{}")}


def simulated(mt: m.Meeting) -> bool:
    """True when the content is not the AI's reading of this meeting's audio: the pre-processed demo meeting (its audio
    is a placeholder tone) or a meeting processed by the fake pipeline (sample transcript and tasks)."""
    if mt.is_demo:
        return True
    from sqlalchemy import select
    from sqlalchemy.orm import object_session
    s = object_session(mt)
    if s is None:
        return False
    return s.execute(select(m.PipelineRun.run_id).where(m.PipelineRun.meeting_id == mt.meeting_id,
                                                        m.PipelineRun.model == "fake").limit(1)).first() is not None


def meeting(mt: m.Meeting, me: m.User, counts: dict | None = None) -> dict:
    parts = sorted(mt.participants, key=lambda p: (p.role != "host", p.user.display_name.lower()))
    my_role = "host" if mt.host_user_id == me.user_id else "member"
    return {
        "meeting_id": mt.meeting_id, "title": mt.title, "meeting_date": mt.meeting_date, "status": mt.status,
        "review_state": mt.review_state, "progress": mt.progress, "status_message": mt.status_message,
        "error": _error(mt),
        "host": user_brief(mt.host) if mt.host else None,
        "participants": [{**user_brief(p.user), "role": p.role} for p in parts],
        "guests": [guest(g) for g in sorted(mt.guests, key=lambda g: g.guest_id)],
        "my_role": my_role,
        "audio": {"file_name": mt.audio_file_name, "duration_ms": mt.audio_duration_ms or 0, "language": mt.language},
        "has_playback": bool(mt.playback_path),
        "task_counts": counts or {"total": 0, "draft": 0, "approved": 0, "rejected": 0},
        "is_demo": bool(mt.is_demo),
        "project": project_brief(mt.project) if mt.project else None,
        "simulated": simulated(mt),
        "created_at": mt.created_at, "updated_at": mt.updated_at, "confirmed_at": mt.confirmed_at,
        "export_state": mt.trello_export.state if mt.trello_export else None,
        "export_error": mt.trello_export.error if mt.trello_export and my_role == "host" else None,
    }


def guest(g: m.Guest) -> dict:
    return {"guest_id": g.guest_id, "display_name": g.display_name}


def project_brief(p: m.Project) -> dict:
    return {"project_id": p.project_id, "name": p.name, "archived": bool(p.archived)}


def meeting_plan(p: m.MeetingPlan, me: m.User) -> dict:
    attendees = sorted((a.user for a in p.attendees), key=lambda u: u.display_name.lower())
    if p.organizer_user_id == me.user_id:
        my_role = "organizer"
    elif any(a.user_id == me.user_id for a in p.attendees):
        my_role = "attendee"
    else:
        my_role = "member"
    return {
        "plan_id": p.plan_id,
        "title": p.title,
        "agenda": p.agenda,
        "project": project_brief(p.project) if p.project else None,
        "organizer": user_brief(p.organizer) if p.organizer else None,
        "starts_at": p.starts_at,
        "ends_at": p.ends_at,
        "status": p.status,
        "meet_url": p.meet_url,
        "meet_state": p.meet_state,
        "meet_error": p.meet_error,
        "meeting_id": p.meeting_id,
        "attendees": [user_brief(u) for u in attendees],
        "my_role": my_role,
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


def project(p: m.Project, me: m.User, stats: dict | None = None) -> dict:
    members = sorted(p.members, key=lambda x: (x.role != "owner", x.user.display_name.lower()))
    mine = next((x.role for x in p.members if x.user_id == me.user_id), None)
    return {"project_id": p.project_id, "name": p.name, "description": p.description, "start_date": p.start_date,
            "end_date": p.end_date, "archived": bool(p.archived),
            "owner": user_brief(p.owner) if p.owner else None, "my_role": mine,
            "members": [{**user_brief(x.user), "role": x.role} for x in members],
            "stats": stats or {}, "created_at": p.created_at}


def brief_or_none(u: m.User | None) -> dict | None:
    return {"user_id": u.user_id, "display_name": u.display_name, "avatar_url": avatar_url(u)} if u else None


def flag(f: m.TaskFlag) -> dict:
    return {"flag_id": f.flag_id, "reason": f.reason, "note": f.note, "by": brief_or_none(f.by),
            "suggested": brief_or_none(f.suggested), "created_at": f.created_at, "resolved_at": f.resolved_at,
            "resolution": f.resolution, "reply": f.reply}


def status(mt: m.Meeting) -> dict:
    return {"meeting_id": mt.meeting_id, "status": mt.status, "review_state": mt.review_state,
            "progress": mt.progress, "stage_progress": mt.stage_progress, "status_message": mt.status_message,
            "error": _error(mt), "updated_at": mt.updated_at}


def segment(g: m.Segment) -> dict:
    return {"segment_id": g.segment_id, "speaker_id": g.speaker_id, "start_ms": g.start_ms, "end_ms": g.end_ms,
            "text": g.text}


def speaker(sp: m.Speaker, segs: list[m.Segment]) -> dict:
    mine = [g for g in segs if g.speaker_id == sp.speaker_id]
    sample = max(mine, key=lambda g: (g.end_ms - g.start_ms, -g.start_ms), default=None)
    return {"speaker_id": sp.speaker_id, "display_name": sp.display_name, "user_id": sp.user_id,
            "guest_id": sp.guest_id,
            "named_by": sp.named_by, "match_score": sp.match_score,
            "talk_time_ms": sum(g.end_ms - g.start_ms for g in mine), "n_segments": len(mine),
            "sample_segment": segment(sample) if sample else None}


def assignee(a: m.TaskAssignee) -> dict:
    return {"speaker_id": a.speaker_id, "display_name": a.display_name, "user_id": a.user_id, "guest_id": a.guest_id,
            "avatar_url": avatar_url(a.user) if a.user_id else None}


NO_ASSIGNEE = {"speaker_id": None, "display_name": None, "user_id": None, "guest_id": None}


def task(t: m.Task, segs: dict[str, m.Segment], show_errors: bool = False) -> dict:
    """A task of tasks.schema.json 2.0.0 + review fields; evidence carries start/end so the player needs no lookup.

    D17: `assignees` lists every person; `assignee` is the first of them (or the all-null object, P02) for the
    tasks.schema.json shape. No work status since D20: work is tracked in Trello, so a task carries its Trello card
    (`trello_url` is null for a card of the fake client: the UI says "Xuất thử", D07). `export_error` only with
    `show_errors` (the host): it can describe the server's Trello setup."""
    ev = []
    for e in t.evidence:
        g = segs.get(e.segment_id)
        ev.append({"segment_id": e.segment_id, "quote": e.quote,
                   **({"start_ms": g.start_ms, "end_ms": g.end_ms, "speaker_id": g.speaker_id, "text": g.text} if g else {})})
    rows = sorted(t.assignees, key=lambda a: a.position)
    first = rows[0] if rows else None
    return {"task_id": t.task_id, "title": t.title,
            "assignee": {k: getattr(first, k) for k in NO_ASSIGNEE} if first else dict(NO_ASSIGNEE),
            "assignees": [assignee(a) for a in rows],
            "deadline": t.deadline, "deadline_text": t.deadline_text, "evidence": ev, "confidence": t.confidence,
            "status": t.review_status, "source": t.source, "updated_at": t.updated_at, **trello(t, show_errors)}


def exported(t: m.Task) -> bool:
    return t.trello_card is not None and t.trello_card.exported_at is not None


def trello(t: m.Task, show_errors: bool = False) -> dict:
    card = t.trello_card
    real = exported(t) and not card.card_id.startswith(FAKE_PREFIX)
    return {"trello_url": card.url if real else None, "exported_at": card.exported_at if card else None,
            "export_error": card.error if card and show_errors else None}
