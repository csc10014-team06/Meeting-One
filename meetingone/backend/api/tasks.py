"""Host review (checkpoint 2): list / edit / approve / reject / add tasks, edit segment text, summary, confirm,
delete the meeting. AI tasks start as draft (rule 1); confidence is never used for a decision (rule 2).
D20: confirming queues the export of the approved tasks to the project's Trello board (services/export_trello.py);
from then on a task is changed in Trello, never here. Transcript text stays editable."""
from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models as m
from ..db import repo
from ..services import export_trello, storage
from ..services.notify import notify
from ..settings import Settings
from . import serialize
from .deps import MeetingAccess, access, db
from .errors import ApiError, conflict, invalid, not_found

log = logging.getLogger("meetingone.trello")
router = APIRouter(tags=["Tasks"])
DEADLINE = re.compile(r"^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d$")
REVIEW = ("draft", "approved", "rejected")
MAX_ASSIGNEES = 30


def _need_tasks(mt: m.Meeting) -> None:
    if mt.status != "done":
        raise ApiError(409, "not_ready", "summary and tasks are not ready yet", {"status": mt.status})


def _segs(s: Session, meeting_id: str) -> dict[str, m.Segment]:
    return {g.segment_id: g for g in repo.segments(s, meeting_id)}


def _tasks(s: Session, meeting_id: str) -> list[m.Task]:
    return list(s.execute(select(m.Task).where(m.Task.meeting_id == meeting_id).order_by(m.Task.task_id)).scalars())


def _task(s: Session, meeting_id: str, task_id: str) -> m.Task:
    t = s.get(m.Task, (meeting_id, task_id))
    if t is None:
        raise not_found("task")
    return t


def _check_deadline(v: str | None) -> str | None:
    if v is not None and not DEADLINE.match(v):
        raise ValueError("deadline must be local YYYY-MM-DDTHH:MM (23:59 when only the day is known)")
    return v


def _set_assignees(s: Session, mt: m.Meeting, t: m.Task, people: list[tuple[int | None, int | None]]) -> None:
    """Replace the task's assignees (D17) with participant accounts and/or guests of this meeting, in the given order;
    [] = nobody (P02). Duplicates or more than MAX_ASSIGNEES people are 422."""
    if len(people) > MAX_ASSIGNEES:
        raise invalid(f"at most {MAX_ASSIGNEES} assignees", {"field": "assignees"})
    seen: set[tuple[int | None, int | None]] = set()
    for user_id, guest_id in people:
        if (user_id is None) == (guest_id is None):
            raise invalid("each assignee is either a user_id or a guest_id", {"field": "assignees"})
        if (user_id, guest_id) in seen:
            raise invalid("the same person is listed twice", {"field": "assignees",
                                                              "user_id": user_id, "guest_id": guest_id})
        seen.add((user_id, guest_id))
        if user_id is not None and not repo.is_participant(mt, user_id):
            raise invalid("an assignee must be a participant of the meeting", {"field": "assignees", "user_id": user_id})
        if guest_id is not None and not any(g.guest_id == guest_id for g in mt.guests):
            raise invalid("an assignee must be a guest of this meeting", {"field": "assignees", "guest_id": guest_id})
    if t.assignees:  # delete the old rows first: the new ones reuse positions 1..n
        t.assignees.clear()
        s.flush()
    t.assignees = [repo.assignee_row(s, mt, t.task_id, i, user_id=u, guest_id=g)
                   for i, (u, g) in enumerate(people, 1)]


@router.get("/meetings/{meeting_id}/summary", tags=["Summary"])
def get_summary(a: MeetingAccess = Depends(access)):
    _need_tasks(a.meeting)
    return {"meeting_id": a.meeting.meeting_id, "summary": a.meeting.summary}


@router.get("/meetings/{meeting_id}/tasks")
def list_tasks(status: str | None = None, assignee_speaker_id: str | None = None,
               a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    mt = a.meeting
    _need_tasks(mt)
    if status and status not in REVIEW:
        raise invalid("unknown status", {"allowed": list(REVIEW)})
    segs = _segs(s, mt.meeting_id)
    items = [serialize.task(t, segs, show_errors=a.is_host) for t in _tasks(s, mt.meeting_id)
             if (not status or t.review_status == status)
             and (not assignee_speaker_id or any(x.speaker_id == assignee_speaker_id for x in t.assignees))]
    return {"format_version": "2.0.0", "meeting_id": mt.meeting_id, "timezone": mt.timezone, "source": "transcript",
            "summary": mt.summary, "tasks": items}


@router.get("/meetings/{meeting_id}/tasks/{task_id}")
def get_task(task_id: str, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    _need_tasks(a.meeting)
    return serialize.task(_task(s, a.meeting.meeting_id, task_id), _segs(s, a.meeting.meeting_id),
                          show_errors=a.is_host)


class AssigneeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int | None = None
    guest_id: int | None = None


def _people(items: list[AssigneeIn]) -> list[tuple[int | None, int | None]]:
    return [(x.user_id, x.guest_id) for x in items]


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    assignee: AssigneeIn | None = None  # old single-assignee form: a 1-item list; null or {} clears
    assignees: list[AssigneeIn] | None = Field(None, max_length=MAX_ASSIGNEES * 2)  # bound parsing; exact cap below
    deadline: str | None = None
    deadline_text: str | None = Field(default=None, max_length=300)
    status: str | None = None

    @field_validator("deadline")
    @classmethod
    def _deadline(cls, v: str | None) -> str | None:
        return _check_deadline(v)

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        if v is not None and v not in REVIEW:
            raise ValueError("status must be draft, approved or rejected")
        return v


IN_TRELLO = "the task is in Trello: change it there"


@router.patch("/meetings/{meeting_id}/tasks/{task_id}")
def update_task(task_id: str, body: TaskUpdate, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    a.require_host()
    mt = a.meeting
    _need_tasks(mt)
    t = _task(s, mt.meeting_id, task_id)
    if serialize.exported(t):
        raise conflict(IN_TRELLO)
    a.require_editable()
    fields = body.model_fields_set
    if not fields:
        raise invalid("nothing to change")
    if "title" in fields:
        if not body.title:
            raise invalid("title cannot be empty", {"field": "title"})
        t.title = body.title
    if "assignee" in fields and "assignees" in fields:
        raise invalid("give assignees or assignee, not both", {"field": "assignees"})
    if "assignees" in fields:
        _set_assignees(s, mt, t, _people(body.assignees or []))
    elif "assignee" in fields:
        one = body.assignee
        if one is not None and one.user_id is not None and one.guest_id is not None:
            raise invalid("give either user_id or guest_id, not both", {"field": "assignee"})
        _set_assignees(s, mt, t, [] if one is None or (one.user_id is None and one.guest_id is None)
                       else [(one.user_id, one.guest_id)])
    if "deadline" in fields:
        t.deadline = body.deadline
    if "deadline_text" in fields:
        t.deadline_text = body.deadline_text or None
    if "status" in fields and body.status:
        t.review_status = body.status
        t.reviewed_at = None if body.status == "draft" else m.now_iso()
        t.reviewed_by_user_id = None if body.status == "draft" else a.user.user_id
        t.reviewed_by = None if body.status == "draft" else a.user.display_name
    t.updated_at = m.now_iso()
    s.flush()
    return serialize.task(t, _segs(s, mt.meeting_id), show_errors=True)


class EvidenceIn(BaseModel):
    segment_id: str
    quote: str | None = None


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=300)
    assignee_user_id: int | None = None
    assignee_guest_id: int | None = None
    assignees: list[AssigneeIn] | None = Field(None, max_length=MAX_ASSIGNEES * 2)  # D17; not together with assignee_user_id / assignee_guest_id
    deadline: str | None = None
    deadline_text: str | None = Field(default=None, max_length=300)
    evidence: list[EvidenceIn] = Field(min_length=1, max_length=5)

    @field_validator("deadline")
    @classmethod
    def _deadline(cls, v: str | None) -> str | None:
        return _check_deadline(v)


@router.post("/meetings/{meeting_id}/tasks", status_code=201)
def create_task(body: TaskCreate, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """A task the AI missed. Evidence is mandatory (rule 5): each quote must be an exact part of its segment.
    After confirm, missed work is added in Trello (D20)."""
    a.require_host()
    if a.meeting.review_state == "confirmed":
        raise conflict("the meeting is confirmed: add missed work in Trello")
    mt = a.meeting
    _need_tasks(mt)
    segs = _segs(s, mt.meeting_id)
    evidence = []
    for i, e in enumerate(body.evidence, 1):
        g = segs.get(e.segment_id)
        if g is None:
            raise invalid(f"unknown segment {e.segment_id}", {"field": "evidence"})
        quote = (e.quote or "").strip() or g.text
        if quote not in g.text:
            raise invalid("the quote must be copied exactly from the segment", {"field": "evidence", "segment_id": g.segment_id})
        evidence.append(m.Evidence(meeting_id=mt.meeting_id, position=i, segment_id=g.segment_id, quote=quote))
    nums = [int(x.task_id.split("_")[1]) for x in _tasks(s, mt.meeting_id) if re.fullmatch(r"task_\d+", x.task_id)]
    task_id = f"task_{max(nums, default=0) + 1:04d}"
    for e in evidence:
        e.task_id = task_id
    now = m.now_iso()
    t = m.Task(meeting_id=mt.meeting_id, task_id=task_id, title=body.title, deadline=body.deadline,
               deadline_text=body.deadline_text, confidence=None, source="manual", review_status="approved",
               reviewed_at=now, reviewed_by_user_id=a.user.user_id, reviewed_by=a.user.display_name)
    if body.assignees is not None:
        if body.assignee_user_id is not None or body.assignee_guest_id is not None:
            raise invalid("give assignees or assignee_user_id / assignee_guest_id, not both", {"field": "assignees"})
        people = _people(body.assignees)
    elif body.assignee_user_id is not None and body.assignee_guest_id is not None:
        raise invalid("give either assignee_user_id or assignee_guest_id, not both", {"field": "assignee"})
    elif body.assignee_user_id is not None or body.assignee_guest_id is not None:
        people = [(body.assignee_user_id, body.assignee_guest_id)]
    else:
        people = []
    _set_assignees(s, mt, t, people)  # validates before anything is added
    t.evidence = evidence
    s.add(t)
    s.flush()
    return serialize.task(t, segs, show_errors=True)


class SegmentUpdate(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


@router.patch("/meetings/{meeting_id}/segments/{segment_id}", tags=["Transcript"])
def update_segment(segment_id: str, body: SegmentUpdate, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """Text only; segment_id never changes (rule 4). Refused when an evidence quote would stop matching, so the quotes
    already in Trello stay true. Allowed after confirm (D20: transcript fixes); Trello is not changed."""
    a.require_host()
    mt = a.meeting
    g = s.get(m.Segment, (mt.meeting_id, segment_id))
    if g is None:
        raise not_found("segment")
    text = " ".join(body.text.split())
    broken = sorted({e.task_id for e in s.execute(select(m.Evidence).where(
        m.Evidence.meeting_id == mt.meeting_id, m.Evidence.segment_id == segment_id)).scalars() if e.quote not in text})
    if broken:
        raise conflict("the new text no longer contains the quote used as evidence", {"task_ids": broken})
    g.text = text
    s.flush()
    s.refresh(g)
    return serialize.segment(g)


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # v2 review screen (D13): the host keeps or removes each task, then confirming approves every kept draft.
    # Without it, confirm still refuses while drafts are left (each task approved one by one).
    approve_drafts: bool = False


@router.post("/meetings/{meeting_id}/confirm")
def confirm(request: Request, body: ConfirmIn | None = None, a: MeetingAccess = Depends(access),
            s: Session = Depends(db)):
    """Checkpoint 2: the host alone confirms. Blocked while a kept task has no assignee, and, unless approve_drafts,
    while tasks are still draft. Confirming is the host's approval: AI tasks never skip a person (rule 1)."""
    a.require_host()
    mt = a.meeting
    if mt.review_state == "confirmed":
        raise conflict("the meeting is already confirmed")
    _need_tasks(mt)
    tasks = _tasks(s, mt.meeting_id)
    approve = bool(body and body.approve_drafts)
    drafts = [] if approve else [t.task_id for t in tasks if t.review_status == "draft"]
    # D17: a kept task needs at least one person, and no AI name left unresolved (neither account nor guest)
    unassigned = [t.task_id for t in tasks if t.review_status != "rejected"
                  and (not t.assignees or not all(x.resolved for x in t.assignees))]
    if drafts or unassigned:
        raise conflict("review every task and give each kept task an assignee before confirming",
                       {"draft_task_ids": drafts, "unassigned_task_ids": unassigned})
    now = m.now_iso()
    for t in tasks:
        if t.review_status == "draft":  # only reached with approve_drafts
            t.review_status, t.reviewed_at = "approved", now
            t.reviewed_by_user_id, t.reviewed_by = a.user.user_id, a.user.display_name
    mt.review_state, mt.confirmed_at = "confirmed", now
    per_person: dict[int, int] = {}  # accounts only: guests get no notifications (D16)
    for t in tasks:
        if t.review_status == "approved":
            for uid in {x.user_id for x in t.assignees if x.user_id is not None}:
                per_person[uid] = per_person.get(uid, 0) + 1
    for uid, n in per_person.items():
        notify(s, uid, "tasks_assigned", {"meeting_title": mt.title or mt.meeting_date, "count": n,
                                          "by": a.user.display_name}, "/tasks", skip=a.user.user_id)
    export_trello.request_export(s, mt, request.app.state.settings)  # D20: queued once this commits
    s.flush()
    return serialize.meeting(mt, a.user, repo.task_counts(s, mt.meeting_id))


@router.post("/meetings/{meeting_id}/export/trello/retry", status_code=202)
def retry_export(request: Request, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """Send again the approved tasks that are not in Trello yet (host only). Cards that exist are never created twice.
    Also turns a fake export into a real one once the Trello keys are set, and exports a meeting that was skipped
    because it was in no project once it is attached to one."""
    a.require_host()
    mt = a.meeting
    jobs = request.app.state.jobs
    if jobs.trello is None:
        raise conflict("the Trello export is off on this server (TRELLO_MODE=off)")
    retryable = ["partial", "failed"] + ([] if jobs.trello.fake else ["fake"])
    if export_trello.skip_reason(mt, request.app.state.settings) is None:
        retryable.append("skipped")  # attached to a project since, or the host may export now
    if not export_trello.claim(s, mt.meeting_id, retryable):  # one UPDATE: never two runs of the same export
        row = s.get(m.TrelloExport, mt.meeting_id, populate_existing=True)
        state = row.state if row else None
        raise conflict(_no_retry(mt, state, request.app.state.settings), {"export_state": state})
    s.commit()  # the export thread must see it
    try:
        jobs.submit_export(mt.meeting_id)
    except RuntimeError:  # the server is shutting down: still pending, recover() queues it at the next start
        log.warning("retry of %s not queued, it starts again with the server", mt.meeting_id)
    return serialize.meeting(mt, a.user, repo.task_counts(s, mt.meeting_id))


def _no_retry(mt: m.Meeting, state: str | None, settings: Settings) -> str:
    """Why Retry has nothing to do, in words the host can act on."""
    if mt.review_state != "confirmed":
        return "the meeting is not confirmed yet: confirming it sends the tasks to Trello"
    if state == "skipped":
        return export_trello.skip_reason(mt, settings) or "nothing to retry"
    return {None: "this meeting was confirmed before the Trello export was turned on: whoever runs the server can "
                  "export it once with `python -m backend.services.export_trello <meeting_id>`",
            "pending": "the export is already queued or running",
            "done": "every approved task is already in Trello",
            "fake": "the server still uses the fake Trello client: set TRELLO_API_KEY, TRELLO_TOKEN and "
                    "TRELLO_WORKSPACE_ID, restart the server, then retry",
            }.get(state, "nothing to retry")


@router.delete("/meetings/{meeting_id}", status_code=204, tags=["Meetings"])
def delete_meeting(request: Request, a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    a.require_host()
    mt = a.meeting
    if mt.status in ("queued", "diarizing", "transcribing", "summarizing"):
        raise conflict("wait until processing has finished or failed", {"status": mt.status})
    folder = storage.meeting_dir(request.app.state.settings.data_dir, mt.meeting_id)
    request.app.state.usage_book.add_deleted(mt)  # a deleted meeting still counts against today's quota (D18)
    s.delete(mt)
    s.commit()
    storage.remove_tree(folder)
    return Response(status_code=204)
