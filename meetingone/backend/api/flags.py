"""/flags (v2 screen 17, D15): the host of the meeting (or the owner of its project) answers the flags members sent on
tasks that are in Notion. D20: the host fixes the task in Notion, then resolves the flag here with an optional reply;
the flagger is notified. A resolved flag is kept as history (older ones may say kept / edited / reassigned / removed).
D17: a task can have several assignees and each can flag it."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models as m
from ..services.notify import notify
from . import serialize, work
from .deps import current_user, db
from .errors import conflict, not_found

router = APIRouter(tags=["Flags"])


def _item(s: Session, f: m.TaskFlag, cache: dict, open_: dict | None = None) -> dict:
    """The task as the flagger sees it (their own row and flag); task.flags lists every open flag of the task.
    `open_` = work.open_flags() loaded once for a whole list (no query per item)."""
    t = s.get(m.Task, (f.meeting_id, f.task_id))
    mt = s.get(m.Meeting, f.meeting_id)
    if open_ is None:
        open_ = work.open_flags(s, [(t.meeting_id, t.task_id)])
    flags = open_.get((t.meeting_id, t.task_id), [])
    item = work.work_item(s, t, mt, flags, cache, me=f.by_user_id, show_errors=True)  # host or project owner
    if f.by_user_id is None:  # the flagger's account is gone: show this flag, not "the first open one"
        item["flag"] = None if f.resolved_at else serialize.flag(f)
    return {**serialize.flag(f), "task": item}


def _mine(s: Session, user: m.User, project_id: int | None):
    """Flags on meetings the user hosts, or in projects the user owns."""
    owned = select(m.Project.project_id).where(m.Project.owner_user_id == user.user_id)
    q = (select(m.TaskFlag).join(m.Meeting, m.Meeting.meeting_id == m.TaskFlag.meeting_id)
         .where((m.Meeting.host_user_id == user.user_id) | m.Meeting.project_id.in_(owned)))
    if project_id is not None:
        q = q.where(m.Meeting.project_id == project_id)
    return q


@router.get("/flags")
def list_flags(project_id: int | None = None, s: Session = Depends(db), user: m.User = Depends(current_user)):
    q = _mine(s, user, project_id)
    cache: dict = {}
    open_ = s.execute(q.where(m.TaskFlag.resolved_at.is_(None)).order_by(m.TaskFlag.created_at.desc())).scalars().all()
    done = s.execute(q.where(m.TaskFlag.resolved_at.is_not(None), m.TaskFlag.resolution != "withdrawn")
                     .order_by(m.TaskFlag.resolved_at.desc()).limit(20)).scalars().all()
    flags = work.open_flags(s, list({(f.meeting_id, f.task_id) for f in [*open_, *done]}))
    items = [_item(s, f, cache, flags) for f in open_]
    projects = {x["task"]["project"]["project_id"]: x["task"]["project"] for x in items if x["task"]["project"]}
    return {"items": items, "resolved": [_item(s, f, cache, flags) for f in done],
            "projects": sorted(projects.values(), key=lambda p: p["name"].lower())}


class ResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # the old action / title / deadline / user_id are refused (422)
    reply: str | None = Field(None, max_length=500)


@router.post("/flags/{flag_id}/resolve")
def resolve(flag_id: int, body: ResolveIn | None = None, s: Session = Depends(db),
            user: m.User = Depends(current_user)):
    """The host (or project owner) fixed the task in Notion: close the flag with an optional reply and tell the flagger.
    The app never changes the task itself after confirm (D20)."""
    f = s.get(m.TaskFlag, flag_id)
    mt = s.get(m.Meeting, f.meeting_id) if f else None
    if f is None or not work.can_resolve(user, mt):
        raise not_found("flag")
    if f.resolved_at:
        raise conflict("the flag is already resolved")
    t = s.get(m.Task, (f.meeting_id, f.task_id))
    reply = ((body.reply if body else None) or "").strip() or None
    f.resolved_at, f.resolved_by_user_id, f.resolution, f.reply = m.now_iso(), user.user_id, "resolved", reply
    notify(s, f.by_user_id, "flag_resolved", {"task_title": t.title, "by": user.display_name, "reply": reply},
           "/tasks", skip=user.user_id)
    s.flush()
    return _item(s, f, {})
