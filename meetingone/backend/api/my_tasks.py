"""/me/tasks: my approved tasks of confirmed meetings; the assignee updates work_status only."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models as m
from ..db import repo
from . import serialize
from .deps import current_user, db
from .errors import invalid, not_found

router = APIRouter(tags=["MyTasks"])
WORK = ("todo", "in_progress", "done")


def _mine(s: Session, user: m.User):
    return (select(m.Task, m.Meeting).join(m.Meeting, m.Meeting.meeting_id == m.Task.meeting_id)
            .where(m.Task.assignee_user_id == user.user_id, m.Task.review_status == "approved",
                   m.Meeting.review_state == "confirmed"))


def _out(s: Session, t: m.Task, mt: m.Meeting, cache: dict) -> dict:
    if mt.meeting_id not in cache:
        cache[mt.meeting_id] = {g.segment_id: g for g in repo.segments(s, mt.meeting_id)}
    return {**serialize.task(t, cache[mt.meeting_id]),
            "meeting": {"meeting_id": mt.meeting_id, "title": mt.title, "meeting_date": mt.meeting_date}}


@router.get("/me/tasks")
def my_tasks(status: str | None = None, s: Session = Depends(db), user: m.User = Depends(current_user)):
    q = _mine(s, user)
    if status:
        if status not in WORK:
            raise invalid("unknown status", {"allowed": list(WORK)})
        q = q.where(m.Task.work_status == status)
    rows = s.execute(q).all()
    rows.sort(key=lambda r: (r[0].deadline is None, r[0].deadline or "", r[1].meeting_date, r[0].task_id))
    cache: dict = {}
    return {"items": [_out(s, t, mt, cache) for t, mt in rows]}


class WorkIn(BaseModel):
    work_status: str


@router.patch("/me/tasks/{meeting_id}/{task_id}")
def update_my_task(meeting_id: str, task_id: str, body: WorkIn, s: Session = Depends(db),
                   user: m.User = Depends(current_user)):
    if body.work_status not in WORK:
        raise invalid("work_status must be todo, in_progress or done", {"allowed": list(WORK)})
    row = s.execute(_mine(s, user).where(m.Task.meeting_id == meeting_id, m.Task.task_id == task_id)).first()
    if row is None:
        raise not_found("task")
    t, mt = row
    t.work_status, t.work_updated_at = body.work_status, m.now_iso()
    s.flush()
    return _out(s, t, mt, {})
