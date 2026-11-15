"""Shared helpers for the task manager, flags and projects: which tasks are live work, open flags, who may resolve."""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import models as m
from ..db import repo
from . import serialize


def live_tasks():
    """Approved tasks of confirmed meetings: the work people do after the host confirmed (rule 1)."""
    return (select(m.Task, m.Meeting).join(m.Meeting, m.Meeting.meeting_id == m.Task.meeting_id)
            .where(m.Task.review_status == "approved", m.Meeting.review_state == "confirmed"))


def visible_meetings(user: m.User):
    """Meeting ids the user may open (host or participant)."""
    mine = select(m.Participant.meeting_id).where(m.Participant.user_id == user.user_id)
    return select(m.Meeting.meeting_id).where(or_(m.Meeting.host_user_id == user.user_id,
                                                  m.Meeting.meeting_id.in_(mine)))


def open_flags(s: Session, keys: list[tuple[str, str]]) -> dict[tuple[str, str], m.TaskFlag]:
    if not keys:
        return {}
    meetings = {a for a, _ in keys}
    rows = s.execute(select(m.TaskFlag).where(m.TaskFlag.resolved_at.is_(None),
                                              m.TaskFlag.meeting_id.in_(meetings))).scalars()
    wanted = set(keys)
    return {(f.meeting_id, f.task_id): f for f in rows if (f.meeting_id, f.task_id) in wanted}


def can_resolve(user: m.User, mt: m.Meeting) -> bool:
    """The meeting host, or the owner of the meeting's project."""
    return mt.host_user_id == user.user_id or bool(mt.project and mt.project.owner_user_id == user.user_id)


def column(t: m.Task, flag: m.TaskFlag | None) -> str:
    return "flagged" if flag else (t.work_status or "todo")


def work_item(s: Session, t: m.Task, mt: m.Meeting, flag: m.TaskFlag | None, cache: dict) -> dict:
    """A task as the task manager shows it: task + meeting + project + open flag + board column."""
    if mt.meeting_id not in cache:
        cache[mt.meeting_id] = {g.segment_id: g for g in repo.segments(s, mt.meeting_id)}
    return {**serialize.task(t, cache[mt.meeting_id]),
            "meeting": {"meeting_id": mt.meeting_id, "title": mt.title, "meeting_date": mt.meeting_date,
                        "host": serialize.brief_or_none(mt.host)},
            "project": serialize.project_brief(mt.project) if mt.project else None,
            "flag": serialize.flag(flag) if flag else None,
            "column": column(t, flag)}


def sort_key(item: dict):
    return (item["deadline"] is None, item["deadline"] or "", item["meeting"]["meeting_date"], item["task_id"])
