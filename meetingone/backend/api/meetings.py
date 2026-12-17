"""/meetings: upload (caller = host), list mine, get, status, retry, playback audio with Range, guests (D16),
attach to / detach from a project."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ..db import models as m
from ..db import repo
from ..services import directory, mail, quota, storage
from ..services.trello import FAKE_PREFIX
from ..settings import Settings
from . import serialize
from .deps import MeetingAccess, access, current_user, db, settings
from .errors import ApiError, conflict, invalid, not_found
from .plans import _visible_plan
from .projects import member_project

router = APIRouter(tags=["Meetings"])
STATUSES = ("queued", "diarizing", "transcribing", "awaiting_speakers", "summarizing", "done", "failed")
MAX_GUESTS = 20


def jobs(request: Request):
    return request.app.state.jobs


def _ids(raw: str | None) -> list[int]:
    out = []
    for part in (raw or "").replace(";", ",").split(","):
        part = part.strip()
        if part:
            if not part.isdigit():
                raise invalid("participant_ids must be comma-separated user ids", {"field": "participant_ids"})
            out.append(int(part))
    return list(dict.fromkeys(out))


def _guest_name(raw: str | None, field: str) -> str:
    """Stored NFC with whitespace collapsed; invisible/control characters or no letter/digit -> 422."""
    name = repo.clean_name(raw)
    if not 1 <= len(name) <= 60:
        raise invalid("a guest name has 1 to 60 characters", {"field": field})
    if not repo.name_ok(name):
        raise invalid(repo.NAME_RULE, {"field": field})
    return name


def _guest_names(raw: list[str], people: list[m.User]) -> list[str]:
    """Guests (D16) given at upload: names unique in the meeting, never a participant's name, nickname or full name."""
    given = [x for x in raw if repo.clean_name(x)]
    if len(given) > MAX_GUESTS:
        raise invalid(f"at most {MAX_GUESTS} guests", {"field": "guest_names"})
    names = [_guest_name(x, "guest_names") for x in given]
    taken = set().union(*(repo.user_names(u) for u in people))
    for n in names:
        key = repo.norm_name(n)
        if key in taken:
            raise invalid("this name is already used in the meeting", {"field": "guest_names", "name": n})
        taken.add(key)
    return names


def _plan_for_upload(s: Session, plan_id: int | None, user: m.User) -> m.MeetingPlan | None:
    if plan_id is None:
        return None
    try:
        plan = _visible_plan(s, plan_id, user)
    except ApiError:
        raise invalid("unknown meeting plan", {"field": "plan_id"})
    if plan.organizer_user_id != user.user_id and not any(a.user_id == user.user_id for a in plan.attendees):
        raise ApiError(403, "forbidden", "only the organizer or an attendee can upload a recording for this plan",
                       {"field": "plan_id"})
    if plan.status == "cancelled":
        raise conflict("the meeting plan is cancelled")
    if plan.starts_at > dt.datetime.now(mail.VN_TZ).strftime("%Y-%m-%dT%H:%M"):
        raise conflict("the meeting has not started yet")
    if plan.meeting_id is not None:
        raise conflict("the meeting plan already has a recording")
    return plan


@router.post("/meetings", status_code=202)
def create_meeting(request: Request, file: UploadFile = File(...), title: str | None = Form(None),
                   meeting_date: str | None = Form(None), language: str = Form("vi-VN"),
                   participant_ids: str | None = Form(None), project_id: int | None = Form(None),
                   plan_id: int | None = Form(None), guest_names: list[str] = Form([]),
                   s: Session = Depends(db), user: m.User = Depends(current_user),
                   cfg: Settings = Depends(settings)):
    ext = storage.extension(file, storage.MEETING_EXT)
    date = (meeting_date or "").strip() or dt.date.today().isoformat()
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        raise invalid("meeting_date must be YYYY-MM-DD", {"field": "meeting_date"})
    plan = _plan_for_upload(s, plan_id, user)
    if title is None and plan is not None:
        title = plan.title
    if participant_ids is not None:
        ids = [i for i in _ids(participant_ids) if i != user.user_id]
    elif plan is not None:
        ids = [a.user_id for a in plan.attendees if a.user_id != user.user_id]
    else:
        ids = []
    project = None
    if project_id is not None:
        project = s.get(m.Project, project_id)
        if project is None or not any(x.user_id == user.user_id for x in project.members):
            raise invalid("unknown project", {"field": "project_id"})
        if project.archived:
            raise invalid("the project is archived", {"field": "project_id"})
        if participant_ids is None and plan is None:  # default: everyone in the project
            ids = [x.user_id for x in project.members if x.user_id != user.user_id]
        # same rule as PUT /meetings/{id}/project: attaching gives the project owner flag rights on the meeting
        if project.owner_user_id != user.user_id and project.owner_user_id not in ids:
            raise ApiError(403, "forbidden", "the project owner must take part in the meeting", {"field": "project_id"})
    elif plan is not None and plan.project is not None:
        p = plan.project
        if (
            any(x.user_id == user.user_id for x in p.members)
            and not p.archived
            and (p.owner_user_id == user.user_id or p.owner_user_id in ids)
        ):
            project = p
    plan_attendees = {a.user_id for a in plan.attendees} if plan is not None else set()
    check_hidden = [i for i in ids if i not in plan_attendees]
    hidden = set(directory.hidden(s, request.app.state.introductions, user.user_id, check_hidden)) \
        if (cfg.private_directory and check_hidden) else set()
    members = list(s.execute(select(m.User).where(m.User.user_id.in_(ids))).scalars()) if ids else []
    members = [u for u in members if u.user_id not in hidden]  # hidden people answer like unknown ones
    if len(members) != len(ids):
        raise invalid("unknown participant", {"field": "participant_ids",
                                              "unknown": sorted(set(ids) - {u.user_id for u in members})})
    guests = _guest_names(guest_names, [user, *members])
    book = request.app.state.usage_book
    token = quota.before_upload(s, cfg, book, user)  # reserves one meeting until the row below is committed
    try:
        return _store(request, s, cfg, book, token, user, file, ext, title, date, language, project, members,
                      guests, plan_id=plan.plan_id if plan is not None else None)
    finally:
        book.release(token)


def _link_plan(s: Session, plan_id: int, meeting_id: str) -> bool:
    """One conditional UPDATE: of two uploads that both passed the check, only the first gets the plan."""
    s.flush()  # the meeting row must exist before the foreign key points at it
    return s.execute(update(m.MeetingPlan).where(
        m.MeetingPlan.plan_id == plan_id, m.MeetingPlan.meeting_id.is_(None), m.MeetingPlan.status == "planned",
    ).values(meeting_id=meeting_id)).rowcount == 1


def _store(request: Request, s: Session, cfg: Settings, book, token: str, user: m.User, file: UploadFile, ext: str,
           title: str | None, date: str, language: str, project, members: list,
           guests: list[str], *, plan_id: int | None = None) -> dict:
    meeting_id = storage.new_meeting_id()
    folder = storage.meeting_dir(cfg.data_dir, meeting_id)
    original = folder / f"original{ext}"
    try:
        size = storage.save_upload(file, original, cfg.max_upload_mb)
        duration = quota.after_upload(s, cfg, book, user, original, size, token)
    except BaseException:
        storage.remove_tree(folder)
        raise
    mt = m.Meeting(meeting_id=meeting_id, title=(title or "").strip()[:200] or None, meeting_date=date,
                   audio_path=str(original), audio_file_name=(file.filename or f"upload{ext}")[:255],
                   language=language or "vi-VN", status="queued", host_user_id=user.user_id,
                   status_message="queued", project_id=project.project_id if project else None,
                   audio_duration_ms=duration)
    mt.participants = [m.Participant(user_id=user.user_id, role="host")] + \
                      [m.Participant(user_id=u.user_id, role="member") for u in members]
    mt.guests = [m.Guest(display_name=n, added_by_user_id=user.user_id) for n in guests]
    s.add(mt)
    with book.lock:  # commit + release together: in between, quota checks would count this meeting twice
        if plan_id is not None and not _link_plan(s, plan_id, meeting_id):
            s.rollback()
            storage.remove_tree(folder)
            raise conflict("the meeting plan is cancelled or already has a recording")
        s.commit()  # the worker thread must see the row
        book.release(token)
    jobs(request).submit(meeting_id, "speech")
    s.refresh(mt)
    return serialize.meeting(mt, user)


@router.get("/meetings")
def list_meetings(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), status: str | None = None,
                  project_id: int | None = None, s: Session = Depends(db), user: m.User = Depends(current_user)):
    mine = select(m.Participant.meeting_id).where(m.Participant.user_id == user.user_id)
    cond = or_(m.Meeting.host_user_id == user.user_id, m.Meeting.meeting_id.in_(mine))
    q = select(m.Meeting).where(cond)
    if project_id is not None:
        q = q.where(m.Meeting.project_id == project_id)
    if status:
        if status not in STATUSES:
            raise invalid("unknown status", {"allowed": list(STATUSES)})
        q = q.where(m.Meeting.status == status)
    total = s.execute(select(func.count()).select_from(q.subquery())).scalar_one()
    rows = s.execute(q.order_by(m.Meeting.created_at.desc()).limit(limit).offset(offset)).scalars().all()
    return {"items": [serialize.meeting(mt, user, repo.task_counts(s, mt.meeting_id)) for mt in rows],
            "total": total, "limit": limit, "offset": offset}


@router.get("/meetings/{meeting_id}")
def get_meeting(a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    return serialize.meeting(a.meeting, a.user, repo.task_counts(s, a.meeting.meeting_id))


@router.get("/meetings/{meeting_id}/status")
def get_status(a: MeetingAccess = Depends(access)):
    return serialize.status(a.meeting)


@router.post("/meetings/{meeting_id}/retry", status_code=202)
def retry(request: Request, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    a.require_host()
    mt = a.meeting
    if mt.status != "failed":
        raise conflict("only a failed meeting can be retried", {"status": mt.status})
    stage = mt.failed_stage or "speech"
    if stage == "llm" and not repo.segments(s, mt.meeting_id):
        stage = "speech"
    mt.status = "summarizing" if stage == "llm" else "queued"
    mt.progress = 75 if stage == "llm" else 0
    mt.error_code = mt.error_message = mt.error_details = mt.failed_stage = None
    mt.status_message = "retrying"
    s.commit()
    jobs(request).submit(mt.meeting_id, stage, reuse_raw=True)
    return serialize.meeting(mt, a.user, repo.task_counts(s, mt.meeting_id))


@router.get("/meetings/{meeting_id}/audio")
def audio(a: MeetingAccess = Depends(access)):
    """Starlette's FileResponse answers Range requests (206 + Content-Range); the session cookie is what lets a plain
    <audio src> reach this protected URL."""
    path = Path(a.meeting.playback_path) if a.meeting.playback_path else None
    if path is None or not path.exists():
        raise ApiError(409, "not_ready", "the playback file is not ready yet")
    return FileResponse(path, media_type=storage.media_type(path), headers={"Cache-Control": "private, max-age=3600"})


class GuestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str


@router.post("/meetings/{meeting_id}/guests", status_code=201)
def add_guest(body: GuestIn, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """A guest (D16) is a name only: a speaker name and an assignee, never access to the meeting."""
    a.require_editable()
    mt = a.meeting
    name = _guest_name(body.display_name, "display_name")
    if len(mt.guests) >= MAX_GUESTS:
        raise invalid(f"at most {MAX_GUESTS} guests", {"field": "display_name"})
    if repo.name_taken(s, mt, name):
        raise invalid("this name is already used in the meeting", {"field": "display_name", "name": name})
    mt.guests.append(m.Guest(display_name=name, added_by_user_id=a.user.user_id))
    s.flush()
    return serialize.meeting(mt, a.user, repo.task_counts(s, mt.meeting_id))


@router.delete("/meetings/{meeting_id}/guests/{guest_id}", status_code=204)
def remove_guest(guest_id: int, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    a.require_editable()
    mt = a.meeting
    g = next((x for x in mt.guests if x.guest_id == guest_id), None)
    if g is None:
        raise not_found("guest")
    task_ids = list(s.execute(select(m.TaskAssignee.task_id).where(m.TaskAssignee.meeting_id == mt.meeting_id,
                                                                   m.TaskAssignee.guest_id == guest_id)
                              .distinct().order_by(m.TaskAssignee.task_id)).scalars())
    speaker_ids = list(s.execute(select(m.Speaker.speaker_id).where(m.Speaker.meeting_id == mt.meeting_id,
                                                                    m.Speaker.guest_id == guest_id)
                                 .order_by(m.Speaker.speaker_id)).scalars())
    if task_ids or speaker_ids:
        raise conflict("the guest is still a speaker name or an assignee",
                       {"task_ids": task_ids, "speaker_ids": speaker_ids})
    mt.guests.remove(g)
    s.flush()
    return Response(status_code=204)


class MeetingProjectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: int | None


@router.put("/meetings/{meeting_id}/project")
def set_project(body: MeetingProjectIn, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """Attach the meeting to a project the host is a member of (also after confirm), or detach it with null.
    Attaching gives the project owner flag rights on the meeting, so the caller must own the project or its owner must
    have taken part in the meeting. The current project again is a no-op. Participants are not added to the project.
    Once tasks of the meeting are on a project's Trello board, the meeting stays in that project (D20): its other
    tasks would land on another board."""
    a.require_host()
    mt = a.meeting
    if body.project_id != mt.project_id and _on_trello(s, mt.meeting_id):
        raise conflict("tasks of this meeting are already on the project's Trello board: it stays in that project")
    if body.project_id is None:
        mt.project_id = None
    elif body.project_id != mt.project_id:
        p = member_project(s, body.project_id, a.user)
        if p.archived:
            raise invalid("the project is archived", {"field": "project_id"})
        if p.owner_user_id != a.user.user_id and not repo.is_participant(mt, p.owner_user_id):
            raise ApiError(403, "forbidden", "the project owner must take part in the meeting", {"field": "project_id"})
        mt.project_id = p.project_id
    s.flush()
    s.refresh(mt)
    return serialize.meeting(mt, a.user, repo.task_counts(s, mt.meeting_id))


def _on_trello(s: Session, meeting_id: str) -> bool:
    """A real card exists (cards of the fake client do not count: nothing was sent)."""
    return s.execute(select(m.TrelloCard.task_id).where(
        m.TrelloCard.meeting_id == meeting_id, m.TrelloCard.card_id.is_not(None),
        m.TrelloCard.card_id.not_like(FAKE_PREFIX + "%")).limit(1)).first() is not None
