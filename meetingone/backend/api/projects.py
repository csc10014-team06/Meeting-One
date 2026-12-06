"""/projects (D15, v2 screens 12-13): a project groups the meetings of one team. Members see it; the owner edits it,
adds and removes members and archives it. Meeting access itself stays per meeting (host / participant)."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import models as m
from ..db import repo
from ..services import directory
from ..services.notify import notify
from . import serialize, work
from .deps import current_user, db
from .errors import conflict, forbidden, invalid, not_found

router = APIRouter(tags=["Projects"])


def _date(v: str | None) -> str | None:
    if v in (None, ""):
        return None
    dt.date.fromisoformat(v)  # ValueError -> 422
    return v


class ProjectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(None, max_length=500)
    start_date: str | None = None
    end_date: str | None = None
    member_ids: list[int] = []

    @field_validator("start_date", "end_date")
    @classmethod
    def _dates(cls, v):
        return _date(v)


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=1, max_length=80)
    description: str | None = Field(None, max_length=500)
    start_date: str | None = None
    end_date: str | None = None
    archived: bool | None = None

    @field_validator("start_date", "end_date")
    @classmethod
    def _dates(cls, v):
        return _date(v)


class MemberIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int


def member_project(s: Session, project_id: int, user: m.User) -> m.Project:
    """A project the user is not a member of is 404 (no information leak)."""
    p = s.get(m.Project, project_id)
    if p is None or not any(x.user_id == user.user_id for x in p.members):
        raise not_found("project")
    return p


def _owner(p: m.Project, user: m.User) -> None:
    if p.owner_user_id != user.user_id:
        raise forbidden("only the project owner can do this")


def _check_dates(start: str | None, end: str | None) -> None:
    if start and end and start > end:
        raise invalid("the project cannot end before it starts", {"field": "end_date"})


def stats(s: Session, p: m.Project, user: m.User) -> dict:
    vis = work.visible_meetings(user)
    n_meet = s.execute(select(func.count()).select_from(m.Meeting).where(
        m.Meeting.project_id == p.project_id, m.Meeting.meeting_id.in_(vis))).scalar_one()
    rows = s.execute(work.live_tasks().where(m.Meeting.project_id == p.project_id,
                                             m.Meeting.meeting_id.in_(vis))).all()  # same rows as overview()
    flags = work.open_flags(s, [(t.meeting_id, t.task_id) for t, _ in rows])
    # D17: done = every assignee (accounts and guests) is done and nobody has an open flag; flagged = >= 1 open flag
    done = sum(1 for t, _ in rows if t.work_status == "done" and (t.meeting_id, t.task_id) not in flags)
    last = s.execute(select(func.max(m.Meeting.meeting_date)).where(
        m.Meeting.project_id == p.project_id, m.Meeting.meeting_id.in_(vis))).scalar_one()
    return {"meetings": n_meet, "tasks": len(rows), "done": done, "open": len(rows) - done - len(flags),
            "flagged": len(flags), "progress": round(done / len(rows), 3) if rows else 0.0,
            "last_meeting_date": last}


def _hidden(request: Request, s: Session, user: m.User, ids: list[int]) -> list[int]:
    if not request.app.state.settings.private_directory:
        return []
    return directory.hidden(s, request.app.state.introductions, user.user_id, ids)


def _out(s: Session, p: m.Project, user: m.User) -> dict:
    return serialize.project(p, user, stats(s, p, user))


@router.get("/projects")
def list_projects(archived: bool = False, s: Session = Depends(db), user: m.User = Depends(current_user)):
    mine = select(m.ProjectMember.project_id).where(m.ProjectMember.user_id == user.user_id)
    rows = s.execute(select(m.Project).where(m.Project.project_id.in_(mine), m.Project.archived == int(archived))
                     .order_by(m.Project.created_at.desc(), m.Project.project_id.desc())).scalars().all()
    counts = s.execute(select(m.Project.archived, func.count()).where(m.Project.project_id.in_(mine))
                       .group_by(m.Project.archived)).all()
    c = {bool(a): n for a, n in counts}
    return {"items": [_out(s, p, user) for p in rows], "active": c.get(False, 0), "archived": c.get(True, 0)}


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, request: Request, s: Session = Depends(db), user: m.User = Depends(current_user)):
    _check_dates(body.start_date, body.end_date)
    ids = [i for i in dict.fromkeys(body.member_ids) if i != user.user_id]
    hidden = set(_hidden(request, s, user, ids))
    users = [u for u in (s.execute(select(m.User).where(m.User.user_id.in_(ids))).scalars() if ids else [])
             if u.user_id not in hidden]
    if len(users) != len(ids):
        raise invalid("unknown member", {"field": "member_ids"})
    p = m.Project(name=body.name.strip(), description=(body.description or "").strip() or None,
                  start_date=body.start_date, end_date=body.end_date, owner_user_id=user.user_id)
    p.members = [m.ProjectMember(user_id=user.user_id, role="owner")] + \
                [m.ProjectMember(user_id=u.user_id, role="member") for u in users]
    s.add(p)
    s.flush()
    for u in users:
        notify(s, u.user_id, "project_added", {"project_name": p.name, "by": user.display_name},
               f"/projects/{p.project_id}")
    s.flush()
    s.refresh(p)
    return _out(s, p, user)


@router.get("/projects/{project_id}")
def get_project(project_id: int, s: Session = Depends(db), user: m.User = Depends(current_user)):
    return _out(s, member_project(s, project_id, user), user)


@router.patch("/projects/{project_id}")
def update_project(project_id: int, body: ProjectPatch, s: Session = Depends(db),
                   user: m.User = Depends(current_user)):
    p = member_project(s, project_id, user)
    _owner(p, user)
    f = body.model_fields_set
    if "name" in f:
        if body.name is None:
            raise invalid("name is required", {"field": "name"})
        p.name = body.name.strip()
    if "description" in f:
        p.description = (body.description or "").strip() or None
    start = body.start_date if "start_date" in f else p.start_date
    end = body.end_date if "end_date" in f else p.end_date
    _check_dates(start, end)
    p.start_date, p.end_date = start, end
    if "archived" in f and body.archived is not None:
        p.archived = int(body.archived)
    s.flush()
    return _out(s, p, user)


@router.post("/projects/{project_id}/members", status_code=201)
def add_member(project_id: int, body: MemberIn, request: Request, s: Session = Depends(db),
               user: m.User = Depends(current_user)):
    p = member_project(s, project_id, user)
    _owner(p, user)
    u = s.get(m.User, body.user_id)
    if u is None or _hidden(request, s, user, [u.user_id]):  # a hidden person answers like an unknown one
        raise invalid("unknown user", {"field": "user_id"})
    if any(x.user_id == u.user_id for x in p.members):
        raise conflict("already a member")
    p.members.append(m.ProjectMember(user_id=u.user_id, role="member"))
    notify(s, u.user_id, "project_added", {"project_name": p.name, "by": user.display_name},
           f"/projects/{p.project_id}")
    s.flush()
    s.refresh(p)
    return _out(s, p, user)


@router.delete("/projects/{project_id}/members/{user_id}")
def remove_member(project_id: int, user_id: int, s: Session = Depends(db), user: m.User = Depends(current_user)):
    p = member_project(s, project_id, user)
    _owner(p, user)
    if user_id == p.owner_user_id:
        raise conflict("the owner cannot leave the project")
    row = next((x for x in p.members if x.user_id == user_id), None)
    if row is None:
        raise not_found("member")
    p.members.remove(row)
    s.flush()
    return _out(s, p, user)


@router.get("/projects/{project_id}/overview")
def overview(project_id: int, s: Session = Depends(db), user: m.User = Depends(current_user)):
    """Everything the project page shows: progress, tasks by member, task list, meetings, latest summaries."""
    p = member_project(s, project_id, user)
    vis = work.visible_meetings(user)
    meetings = s.execute(select(m.Meeting).where(m.Meeting.project_id == p.project_id, m.Meeting.meeting_id.in_(vis))
                         .order_by(m.Meeting.meeting_date.desc(), m.Meeting.created_at.desc())).scalars().all()
    rows = s.execute(work.live_tasks().where(m.Meeting.project_id == p.project_id,
                                             m.Meeting.meeting_id.in_(vis))).all()
    flags = work.open_flags(s, [(t.meeting_id, t.task_id) for t, _ in rows])
    cache: dict = {}
    tasks = sorted((work.work_item(s, t, mt, flags.get((t.meeting_id, t.task_id), []), cache) for t, mt in rows),
                   key=work.sort_key)
    by_member = []  # D17: each member's own part of each task (their row, their flag)
    for x in sorted(p.members, key=lambda x: (x.role != "owner", x.user.display_name.lower())):
        cols = [work.column(t, flags.get((t.meeting_id, t.task_id), []), x.user_id)
                for t, _ in rows if any(a.user_id == x.user_id for a in t.assignees)]
        by_member.append({**serialize.user_brief(x.user), "role": x.role, "total": len(cols),
                          "done": cols.count("done"), "open": cols.count("todo") + cols.count("in_progress"),
                          "flagged": cols.count("flagged")})
    summaries = [{"meeting_id": mt.meeting_id, "title": mt.title, "meeting_date": mt.meeting_date,
                  "summary": mt.summary} for mt in meetings if mt.review_state == "confirmed" and mt.summary][:3]
    return {"project": _out(s, p, user), "by_member": by_member, "tasks": tasks,
            "meetings": [serialize.meeting(mt, user, repo.task_counts(s, mt.meeting_id)) for mt in meetings],
            "summaries": summaries,
            "can_resolve_flags": p.owner_user_id == user.user_id
            or any(mt.host_user_id == user.user_id for mt in meetings)}
