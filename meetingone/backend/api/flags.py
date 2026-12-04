"""/flags (v2 screen 17, D15): the host of the meeting (or the owner of its project) resolves the flags members sent
from their task manager: keep as is (with a reply), edit, reassign or remove the task. Every action notifies the
people involved. A resolved flag is kept as history.
D17: a task can have several assignees and each can flag it; a flag only concerns its flagger's own part of the task
(edit resets the flagger's status, reassign replaces the flagger), except remove, which rejects the whole task."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models as m
from ..db import repo
from ..services.notify import notify
from . import serialize, work
from .deps import current_user, db
from .errors import conflict, invalid, not_found

router = APIRouter(tags=["Flags"])
DEADLINE = re.compile(r"^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d$")
ACTIONS = ("keep", "edit", "reassign", "remove")


def _item(s: Session, f: m.TaskFlag, cache: dict, open_: dict | None = None) -> dict:
    """The task as the flagger sees it (their own row and flag); task.flags lists every open flag of the task.
    `open_` = work.open_flags() loaded once for a whole list (no query per item)."""
    t = s.get(m.Task, (f.meeting_id, f.task_id))
    mt = s.get(m.Meeting, f.meeting_id)
    if open_ is None:
        open_ = work.open_flags(s, [(t.meeting_id, t.task_id)])
    flags = open_.get((t.meeting_id, t.task_id), [])
    item = work.work_item(s, t, mt, flags, cache, me=f.by_user_id)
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
    model_config = ConfigDict(extra="forbid")
    action: str
    reply: str | None = Field(None, max_length=500)
    title: str | None = Field(None, min_length=1, max_length=300)
    deadline: str | None = None
    user_id: int | None = None


@router.post("/flags/{flag_id}/resolve")
def resolve(flag_id: int, body: ResolveIn, s: Session = Depends(db), user: m.User = Depends(current_user)):
    f = s.get(m.TaskFlag, flag_id)
    mt = s.get(m.Meeting, f.meeting_id) if f else None
    if f is None or not work.can_resolve(user, mt):
        raise not_found("flag")
    if f.resolved_at:
        raise conflict("the flag is already resolved")
    if body.action not in ACTIONS:
        raise invalid("unknown action", {"field": "action", "allowed": list(ACTIONS)})
    t = s.get(m.Task, (f.meeting_id, f.task_id))
    now = m.now_iso()
    reply = (body.reply or "").strip() or None
    by = user.display_name
    flagger = f.by_user_id
    resolution = {"keep": "kept", "edit": "edited", "reassign": "reassigned", "remove": "removed"}[body.action]

    rows = list(t.assignees)
    mine = next((x for x in rows if flagger is not None and x.user_id == flagger), None)

    if body.action == "edit":
        fields = body.model_fields_set
        if "title" not in fields and "deadline" not in fields:
            raise invalid("give a new title and/or deadline")
        if "title" in fields and body.title:
            t.title = body.title.strip()
        if "deadline" in fields:
            if body.deadline is not None and not DEADLINE.match(body.deadline):
                raise invalid("deadline must be local YYYY-MM-DDTHH:MM", {"field": "deadline"})
            t.deadline = body.deadline
        if mine is not None:  # only the flagger's part starts again
            mine.work_status, mine.work_updated_at = "todo", now
        t.updated_at = now
        notify(s, flagger, "flag_resolved", {"task_title": t.title, "by": by, "action": "edited", "reply": reply},
               "/tasks", skip=user.user_id)
        for x in rows:  # the title/deadline are the whole task's: the other assignees are told too
            if x.user_id is not None and x.user_id != flagger:
                notify(s, x.user_id, "task_edited", {"task_title": t.title, "by": by}, "/tasks", skip=user.user_id)
    elif body.action == "reassign":
        if body.user_id is None:
            raise invalid("choose who gets the task", {"field": "user_id"})
        if body.user_id == flagger:
            raise invalid("the task already belongs to this person", {"field": "user_id"})
        if not repo.is_participant(mt, body.user_id):
            raise invalid("the new assignee must have taken part in the meeting", {"field": "user_id"})
        u = s.get(m.User, body.user_id)
        already = any(x.user_id == u.user_id for x in rows)
        if mine is not None:  # the flagger leaves the task; the new person takes their place in the list
            pos = mine.position
            t.assignees.remove(mine)
            s.flush()
            if not already:
                new = repo.assignee_row(s, mt, t.task_id, pos, user_id=u.user_id)
                new.work_status, new.work_updated_at = "todo", now
                t.assignees.append(new)
        elif not already:
            new = repo.assignee_row(s, mt, t.task_id, max((x.position for x in rows), default=0) + 1,
                                    user_id=u.user_id)
            new.work_status, new.work_updated_at = "todo", now
            t.assignees.append(new)
        t.updated_at = now
        if not already:
            notify(s, u.user_id, "task_reassigned", {"task_title": t.title, "by": by}, "/tasks", skip=user.user_id)
        if flagger != u.user_id:
            notify(s, flagger, "flag_resolved", {"task_title": t.title, "by": by, "action": "reassigned",
                                                 "to": u.display_name, "reply": reply}, "/tasks", skip=user.user_id)
    elif body.action == "remove":
        t.review_status, t.updated_at = "rejected", now
        t.reviewed_by_user_id, t.reviewed_by, t.reviewed_at = user.user_id, user.display_name, now
        for x in rows:
            x.work_status, x.work_updated_at = None, now
        others = [o for o in work.open_flags(s, [(t.meeting_id, t.task_id)]).get((t.meeting_id, t.task_id), [])
                  if o.flag_id != f.flag_id]
        for o in others:  # the task is gone: every open flag on it is answered
            o.resolved_at, o.resolved_by_user_id, o.resolution, o.reply = now, user.user_id, "removed", reply
        for who in {x.user_id for x in rows} | {flagger} | {o.by_user_id for o in others}:
            notify(s, who, "flag_resolved", {"task_title": t.title, "by": by, "action": "removed", "reply": reply},
                   "/tasks", skip=user.user_id)
    else:  # keep
        notify(s, flagger, "flag_resolved", {"task_title": t.title, "by": by, "action": "kept", "reply": reply},
               "/tasks", skip=user.user_id)

    f.resolved_at, f.resolved_by_user_id, f.resolution, f.reply = now, user.user_id, resolution, reply
    s.flush()
    return _item(s, f, {})
