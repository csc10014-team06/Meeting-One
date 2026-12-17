"""/me/tasks ("My tasks"): my approved tasks of confirmed meetings, read-only. Since D20 people track their work on
their project's Trello board, so there is no work status or progress note here. An assignee who sees a problem with a
task that is in Trello flags it here; the host or project owner fixes it in Trello and answers the flag (the assignee
can withdraw it).
D17: a task can have several assignees; each person sees and flags only their own part."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..db import models as m
from ..services.notify import notify
from . import serialize, work
from .deps import current_user, db
from .errors import conflict, invalid, not_found

router = APIRouter(tags=["MyTasks"])
REASONS = ("not_my_task", "wrong_description", "wrong_deadline", "not_a_task", "blocked", "other")


def _mine(user: m.User):
    """One row per (task, me): the partial unique index allows one assignee row per person and task."""
    return work.live_tasks().join(m.TaskAssignee, (m.TaskAssignee.meeting_id == m.Task.meeting_id)
                                  & (m.TaskAssignee.task_id == m.Task.task_id)).where(
        m.TaskAssignee.user_id == user.user_id)


def _row(s: Session, user: m.User, meeting_id: str, task_id: str) -> tuple[m.Task, m.Meeting]:
    row = s.execute(_mine(user).where(m.Task.meeting_id == meeting_id, m.Task.task_id == task_id)).first()
    if row is None:
        raise not_found("task")
    return row[0], row[1]


def _my_flag(s: Session, t: m.Task, user: m.User) -> m.TaskFlag | None:
    return work.my_flag(work.open_flags(s, [(t.meeting_id, t.task_id)]).get((t.meeting_id, t.task_id), []),
                        user.user_id)


def _item(s: Session, t: m.Task, mt: m.Meeting, user: m.User) -> dict:
    flags = work.open_flags(s, [(t.meeting_id, t.task_id)]).get((t.meeting_id, t.task_id), [])
    return work.work_item(s, t, mt, flags, {}, me=user.user_id, private=True)


@router.get("/me/tasks")
def my_tasks(project_id: int | None = None, flag: str | None = None, s: Session = Depends(db),
             user: m.User = Depends(current_user)):
    """Sorted by deadline (no deadline last). `flagged` = how many of them carry my own open flag.
    flag=open: only the tasks I flagged."""
    if flag not in (None, "open"):
        raise invalid("flag can only be open", {"field": "flag", "allowed": ["open"]})
    q = _mine(user)
    if project_id is not None:
        q = q.where(m.Meeting.project_id == project_id)
    rows = s.execute(q).all()
    flags = work.open_flags(s, [(t.meeting_id, t.task_id) for t, _ in rows])
    cache: dict = {}
    items = [work.work_item(s, t, mt, flags.get((t.meeting_id, t.task_id), []), cache, me=user.user_id,
                            private=True) for t, mt in rows]
    if flag == "open":
        items = [x for x in items if x["flag"]]
    items.sort(key=work.sort_key)
    projects = {x["project"]["project_id"]: x["project"] for x in items if x["project"]}
    return {"items": items, "flagged": sum(1 for x in items if x["flag"]),
            "projects": sorted(projects.values(), key=lambda p: p["name"].lower())}


class FlagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str
    note: str | None = Field(None, max_length=500)
    suggested_user_id: int | None = None


@router.post("/me/tasks/{meeting_id}/{task_id}/flag", status_code=201)
def flag_task(meeting_id: str, task_id: str, body: FlagIn, s: Session = Depends(db),
              user: m.User = Depends(current_user)):
    """The flag stays open until the host resolves it or I withdraw it; the host and the project owner are notified."""
    t, mt = _row(s, user, meeting_id, task_id)
    if not serialize.exported(t):  # before that the host fixes it before confirming, or retries the export
        raise conflict("the task is not in Trello yet")
    if body.reason not in REASONS:
        raise invalid("unknown reason", {"field": "reason", "allowed": list(REASONS)})
    if _my_flag(s, t, user):
        raise conflict("you already flagged this task")
    sugg = body.suggested_user_id
    if sugg is not None:
        if sugg == user.user_id or not any(p.user_id == sugg for p in mt.participants):
            raise invalid("suggest someone else who took part in the meeting", {"field": "suggested_user_id"})
    s.add(m.TaskFlag(meeting_id=meeting_id, task_id=task_id, by_user_id=user.user_id, reason=body.reason,
                     note=(body.note or "").strip() or None, suggested_user_id=sugg))
    params = {"task_title": t.title, "by": user.display_name, "reason": body.reason}
    notify(s, mt.host_user_id, "flag_sent", params, "/flags", skip=user.user_id)
    owner = mt.project.owner_user_id if mt.project else None
    if owner != mt.host_user_id:
        notify(s, owner, "flag_sent", params, "/flags", skip=user.user_id)
    s.flush()
    return _item(s, t, mt, user)


@router.delete("/me/tasks/{meeting_id}/{task_id}/flag")
def withdraw_flag(meeting_id: str, task_id: str, s: Session = Depends(db), user: m.User = Depends(current_user)):
    t, mt = _row(s, user, meeting_id, task_id)
    f = _my_flag(s, t, user)
    if f is None:
        raise not_found("flag")
    f.resolved_at, f.resolution, f.resolved_by_user_id = m.now_iso(), "withdrawn", user.user_id
    s.flush()
    return _item(s, t, mt, user)

