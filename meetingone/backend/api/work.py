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


def open_flags(s: Session, keys: list[tuple[str, str]]) -> dict[tuple[str, str], list[m.TaskFlag]]:
    """Open flags per task, oldest first. Several assignees can each have one open flag on a task (D17)."""
    if not keys:
        return {}
    meetings = {a for a, _ in keys}
    rows = s.execute(select(m.TaskFlag).where(m.TaskFlag.resolved_at.is_(None), m.TaskFlag.meeting_id.in_(meetings))
                     .order_by(m.TaskFlag.created_at, m.TaskFlag.flag_id)).scalars()
    wanted = set(keys)
    out: dict[tuple[str, str], list[m.TaskFlag]] = {}
    for f in rows:
        if (f.meeting_id, f.task_id) in wanted:
            out.setdefault((f.meeting_id, f.task_id), []).append(f)
    return out


def my_flag(flags: list[m.TaskFlag], user_id: int) -> m.TaskFlag | None:
    return next((f for f in flags if f.by_user_id == user_id), None)


def can_resolve(user: m.User, mt: m.Meeting) -> bool:
    """The meeting host, or the owner of the meeting's project."""
    return mt.host_user_id == user.user_id or bool(mt.project and mt.project.owner_user_id == user.user_id)


def column(t: m.Task, flags: list[m.TaskFlag], me: int | None = None) -> str:
    """Board column. For one person (My tasks): flagged while their own flag is open, else their own row's status.
    For the whole task (projects, flags): flagged while anyone's flag is open, else the computed task status."""
    if me is not None:
        if my_flag(flags, me):
            return "flagged"
        row = next((a for a in t.assignees if a.user_id == me), None)
        if row is not None:
            return row.work_status or "todo"
        return t.work_status or "todo"
    return "flagged" if flags else (t.work_status or "todo")


def work_item(s: Session, t: m.Task, mt: m.Meeting, flags: list[m.TaskFlag], cache: dict,
              me: int | None = None, private: bool = False) -> dict:
    """A task as the task manager shows it: task + meeting + project + open flags + board column. With `me`, the
    work status / note / flag / column are that person's own (D17); `flags` always lists every open flag.
    `private` (a member's own My tasks): other people's flags keep only who/why, not their note or suggestion,
    which are meant for the host."""
    if mt.meeting_id not in cache:
        cache[mt.meeting_id] = {g.segment_id: g for g in repo.segments(s, mt.meeting_id)}
    flag = my_flag(flags, me) if me is not None else (flags[0] if flags else None)
    return {**serialize.task(t, cache[mt.meeting_id], me),
            "meeting": {"meeting_id": mt.meeting_id, "title": mt.title, "meeting_date": mt.meeting_date,
                        "host": serialize.brief_or_none(mt.host)},
            "project": serialize.project_brief(mt.project) if mt.project else None,
            "flag": serialize.flag(flag) if flag else None,
            "flags": [_shown(f, me if private else None) for f in flags],
            "column": column(t, flags, me)}


def _shown(f: m.TaskFlag, viewer: int | None) -> dict:
    out = serialize.flag(f)
    if viewer is not None and f.by_user_id != viewer:
        out["note"], out["suggested"] = None, None
    return out


def sort_key(item: dict):
    return (item["deadline"] is None, item["deadline"] or "", item["meeting"]["meeting_date"], item["task_id"])
