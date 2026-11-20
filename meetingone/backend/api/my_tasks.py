"""/me/tasks: the task manager (v2 screen 14). My approved tasks of confirmed meetings, in four columns:
To do / In progress / Done (work_status, the assignee changes it) and Flagged (an open flag: the assignee told the
host the task is wrong; only the host resolves it, the assignee can withdraw it). Plus a short progress note."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ..db import models as m
from ..services.notify import notify
from . import work
from .deps import current_user, db
from .errors import conflict, invalid, not_found

router = APIRouter(tags=["MyTasks"])
WORK = ("todo", "in_progress", "done")
COLUMNS = (*WORK, "flagged")
REASONS = ("not_my_task", "wrong_description", "wrong_deadline", "not_a_task", "blocked", "other")


def _mine(user: m.User):
    return work.live_tasks().where(m.Task.assignee_user_id == user.user_id)


def _row(s: Session, user: m.User, meeting_id: str, task_id: str) -> tuple[m.Task, m.Meeting]:
    row = s.execute(_mine(user).where(m.Task.meeting_id == meeting_id, m.Task.task_id == task_id)).first()
    if row is None:
        raise not_found("task")
    return row[0], row[1]


def _item(s: Session, t: m.Task, mt: m.Meeting) -> dict:
    flag = work.open_flags(s, [(t.meeting_id, t.task_id)]).get((t.meeting_id, t.task_id))
    return work.work_item(s, t, mt, flag, {})


@router.get("/me/tasks")
def my_tasks(status: str | None = None, project_id: int | None = None, s: Session = Depends(db),
             user: m.User = Depends(current_user)):
    """status filters by board column (todo | in_progress | done | flagged)."""
    if status and status not in COLUMNS:
        raise invalid("unknown status", {"allowed": list(COLUMNS)})
    q = _mine(user)
    if project_id is not None:
        q = q.where(m.Meeting.project_id == project_id)
    rows = s.execute(q).all()
    flags = work.open_flags(s, [(t.meeting_id, t.task_id) for t, _ in rows])
    cache: dict = {}
    items = [work.work_item(s, t, mt, flags.get((t.meeting_id, t.task_id)), cache) for t, mt in rows]
    if status:
        items = [x for x in items if x["column"] == status]
    items.sort(key=work.sort_key)
    projects = {x["project"]["project_id"]: x["project"] for x in items if x["project"]}
    counts = {c: sum(1 for x in items if x["column"] == c) for c in COLUMNS}
    return {"items": items, "counts": counts, "projects": sorted(projects.values(), key=lambda p: p["name"].lower())}


class WorkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_status: str | None = None
    progress_note: str | None = Field(None, max_length=500)


@router.patch("/me/tasks/{meeting_id}/{task_id}")
def update_my_task(meeting_id: str, task_id: str, body: WorkIn, s: Session = Depends(db),
                   user: m.User = Depends(current_user)):
    t, mt = _row(s, user, meeting_id, task_id)
    f = body.model_fields_set
    if not f:
        raise invalid("give work_status and/or progress_note")
    now = m.now_iso()
    if "work_status" in f:
        if body.work_status not in WORK:
            raise invalid("work_status must be todo, in_progress or done", {"allowed": list(WORK)})
        if work.open_flags(s, [(meeting_id, task_id)]):
            raise conflict("the task is flagged: withdraw the flag or wait for the host first")
        if body.work_status != t.work_status:
            t.work_status, t.work_updated_at = body.work_status, now
            if body.work_status == "done":
                notify(s, mt.host_user_id, "task_done", {"task_title": t.title, "by": user.display_name},
                       f"/projects/{mt.project_id}" if mt.project_id else f"/meetings/{mt.meeting_id}?tab=tasks",
                       skip=user.user_id)
    if "progress_note" in f:
        t.progress_note = (body.progress_note or "").strip() or None
        t.progress_note_at = now if t.progress_note else None
    s.flush()
    return _item(s, t, mt)


class FlagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str
    note: str | None = Field(None, max_length=500)
    suggested_user_id: int | None = None


@router.post("/me/tasks/{meeting_id}/{task_id}/flag", status_code=201)
def flag_task(meeting_id: str, task_id: str, body: FlagIn, s: Session = Depends(db),
              user: m.User = Depends(current_user)):
    """The task moves to "Flagged" until the host resolves it; the host and the project owner are notified."""
    t, mt = _row(s, user, meeting_id, task_id)
    if body.reason not in REASONS:
        raise invalid("unknown reason", {"field": "reason", "allowed": list(REASONS)})
    if work.open_flags(s, [(meeting_id, task_id)]):
        raise conflict("the task is already flagged")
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
    return _item(s, t, mt)


@router.delete("/me/tasks/{meeting_id}/{task_id}/flag")
def withdraw_flag(meeting_id: str, task_id: str, s: Session = Depends(db), user: m.User = Depends(current_user)):
    t, mt = _row(s, user, meeting_id, task_id)
    f = work.open_flags(s, [(meeting_id, task_id)]).get((meeting_id, task_id))
    if f is None or f.by_user_id != user.user_id:
        raise not_found("flag")
    f.resolved_at, f.resolution, f.resolved_by_user_id = m.now_iso(), "withdrawn", user.user_id
    s.flush()
    return _item(s, t, mt)

