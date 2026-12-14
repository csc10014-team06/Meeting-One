"""/meeting-plans (D20): schedule planned meetings, Google Meet links, and e-mail invitations/reminders."""
from __future__ import annotations

import datetime as dt
import logging
import re

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import models as m
from ..services import directory, mail, meet, plan_mail
from ..services.notify import notify
from ..settings import Settings
from . import serialize
from .deps import current_user, db, settings
from .errors import ApiError, conflict, forbidden, invalid, not_found
from .projects import member_project

log = logging.getLogger("meetingone.plans")
router = APIRouter(tags=["Plans"])

LOCAL_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_ATTENDEES = 50
MAX_DURATION = dt.timedelta(hours=8)


class PlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    agenda: str | None = Field(default=None, max_length=2000)
    project_id: int | None = None
    starts_at: str
    ends_at: str
    attendee_ids: list[int] = []
    meet_url: str | None = None


class PlanPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    agenda: str | None = Field(default=None, max_length=2000)
    project_id: int | None = None
    starts_at: str | None = None
    ends_at: str | None = None
    attendee_ids: list[int] | None = None
    meet_url: str | None = None


def _parse_local_dt(value: str, field: str) -> dt.datetime:
    if not LOCAL_DT_RE.fullmatch(value):
        raise invalid("must be YYYY-MM-DDTHH:MM", {"field": field})
    try:
        return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M").replace(tzinfo=mail.VN_TZ)
    except ValueError:
        raise invalid("must be a valid date and time YYYY-MM-DDTHH:MM", {"field": field})


def _parse_date(value: str, field: str) -> str:
    if not DATE_RE.fullmatch(value):
        raise invalid("must be YYYY-MM-DD", {"field": field})
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        raise invalid("must be a valid date YYYY-MM-DD", {"field": field})
    return value


def _validate_times(starts_at: str, ends_at: str) -> tuple[dt.datetime, dt.datetime]:
    start_dt = _parse_local_dt(starts_at, "starts_at")
    end_dt = _parse_local_dt(ends_at, "ends_at")
    if start_dt <= dt.datetime.now(mail.VN_TZ):
        raise invalid("meeting must start in the future", {"field": "starts_at"})
    if end_dt <= start_dt:
        raise invalid("ends_at must be after starts_at", {"field": "ends_at"})
    if end_dt - start_dt > MAX_DURATION:
        raise invalid("meeting cannot last more than 8 hours", {"field": "ends_at"})
    return start_dt, end_dt


def _clean_meet_url(raw: str | None) -> str | None:
    url = (raw or "").strip()
    if not url:
        return None
    if not meet.is_valid_url(url):
        raise invalid("meet_url must be a valid https://meet.google.com/ link", {"field": "meet_url"})
    return url


def _check_project(s: Session, project_id: int | None, user: m.User) -> None:
    if project_id is None:
        return
    try:
        member_project(s, project_id, user)
    except ApiError:
        raise invalid("unknown project", {"field": "project_id"})


def _check_attendees(
    request: Request, s: Session, cfg: Settings, user: m.User, raw_ids: list[int],
    *, organizer_id: int | None, existing_ids: set[int] | None = None,
) -> list[int]:
    ordered = [organizer_id, *raw_ids] if organizer_id is not None else list(raw_ids)
    ids = list(dict.fromkeys(ordered))
    if not 1 <= len(ids) <= MAX_ATTENDEES:
        raise invalid(f"a meeting must have 1 to {MAX_ATTENDEES} attendees", {"field": "attendee_ids"})
    skip = set(existing_ids or ()) | {user.user_id}
    check_ids = [uid for uid in ids if uid not in skip]
    if check_ids:
        hidden = set(directory.hidden(s, request.app.state.introductions, user.user_id, check_ids)) \
            if cfg.private_directory else set()
        found = {
            uid for uid in s.execute(select(m.User.user_id).where(m.User.user_id.in_(check_ids))).scalars()
            if uid not in hidden
        }
        if len(found) != len(check_ids):
            raise invalid("unknown attendee", {"field": "attendee_ids"})
    return ids


def _visible_plan(s: Session, plan_id: int, user: m.User) -> m.MeetingPlan:
    plan = s.get(m.MeetingPlan, plan_id)
    if plan is None:
        raise not_found("meeting plan")
    is_visible = (
        plan.organizer_user_id == user.user_id
        or any(a.user_id == user.user_id for a in plan.attendees)
        or (plan.project is not None and any(x.user_id == user.user_id for x in plan.project.members))
    )
    if not is_visible:
        raise not_found("meeting plan")
    return plan


def _require_organizer_editable(plan: m.MeetingPlan, user: m.User) -> None:
    if plan.organizer_user_id != user.user_id:
        raise forbidden("only the organizer can do this")
    if plan.status == "cancelled":
        raise conflict("the meeting plan is cancelled")
    if _parse_local_dt(plan.starts_at, "starts_at") <= dt.datetime.now(mail.VN_TZ):
        raise conflict("the meeting has already started")


def _notify_plan(s: Session, user_ids: list[int], kind: str, plan: m.MeetingPlan, actor: m.User) -> None:
    params = {"title": plan.title, "by": actor.display_name}
    if kind != "meeting_plan_cancelled":
        params["starts_at"] = plan.starts_at
    href = f"/plans/{plan.plan_id}"
    for uid in user_ids:
        notify(s, uid, kind, params, href, skip=actor.user_id)


@router.post("/meeting-plans", status_code=201)
def create_plan(
    body: PlanIn,
    request: Request,
    s: Session = Depends(db),
    user: m.User = Depends(current_user),
    cfg: Settings = Depends(settings),
):
    _validate_times(body.starts_at, body.ends_at)
    meet_url = _clean_meet_url(body.meet_url)
    _check_project(s, body.project_id, user)
    ids = _check_attendees(request, s, cfg, user, body.attendee_ids, organizer_id=user.user_id)
    organizer_id = user.user_id

    # End any open SQLite write transaction (e.g. session last_seen_at) before calling Google.
    s.commit()

    meet_state = "manual" if meet_url is not None else "none"
    meet_error: str | None = None
    if meet_url is None and cfg.meet_on:
        try:
            meet_url = meet.create_link(cfg)
            meet_state = "created"
        except meet.MeetError as exc:
            log.warning("meet link creation failed: %s", exc)
            meet_url = None
            meet_state = "failed"
            meet_error = str(exc)

    plan = m.MeetingPlan(
        title=body.title,
        agenda=(body.agenda or "").strip() or None,
        project_id=body.project_id,
        organizer_user_id=organizer_id,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        status="planned",
        meet_url=meet_url,
        meet_state=meet_state,
        meet_error=meet_error,
    )
    plan.attendees = [m.MeetingPlanAttendee(user_id=uid) for uid in ids]
    s.add(plan)
    s.flush()
    s.refresh(plan)
    plan_mail.invited(s, cfg, plan, [a.user for a in plan.attendees])
    plan_mail.schedule_reminder(s, cfg, plan)
    _notify_plan(s, ids, "meeting_planned", plan, user)
    s.commit()  # here and below: deps.db commits only after the response is sent, so an immediate refetch could miss it
    return serialize.meeting_plan(plan, user)


@router.get("/meeting-plans")
def list_plans(
    from_date: str | None = Query(None, alias="from"),
    to_date: str | None = Query(None, alias="to"),
    project_id: int | None = None,
    include_cancelled: bool = False,
    s: Session = Depends(db),
    user: m.User = Depends(current_user),
):
    att_plans = select(m.MeetingPlanAttendee.plan_id).where(m.MeetingPlanAttendee.user_id == user.user_id)
    my_projects = select(m.ProjectMember.project_id).where(m.ProjectMember.user_id == user.user_id)
    stmt = select(m.MeetingPlan).where(
        or_(
            m.MeetingPlan.organizer_user_id == user.user_id,
            m.MeetingPlan.plan_id.in_(att_plans),
            m.MeetingPlan.project_id.in_(my_projects),
        )
    )
    if not include_cancelled:
        stmt = stmt.where(m.MeetingPlan.status == "planned")
    if from_date is not None:
        d = _parse_date(from_date, "from")
        stmt = stmt.where(m.MeetingPlan.starts_at >= f"{d}T00:00")
    else:
        now_local = dt.datetime.now(mail.VN_TZ).strftime("%Y-%m-%dT%H:%M")
        stmt = stmt.where(m.MeetingPlan.starts_at >= now_local)
    if to_date is not None:
        d = _parse_date(to_date, "to")
        stmt = stmt.where(m.MeetingPlan.starts_at <= f"{d}T23:59")
    if project_id is not None:
        stmt = stmt.where(m.MeetingPlan.project_id == project_id)
    rows = s.execute(stmt.order_by(m.MeetingPlan.starts_at.asc(), m.MeetingPlan.plan_id.asc())).scalars().all()
    return {"items": [serialize.meeting_plan(p, user) for p in rows]}


@router.get("/meeting-plans/{plan_id}")
def get_plan(plan_id: int, s: Session = Depends(db), user: m.User = Depends(current_user)):
    return serialize.meeting_plan(_visible_plan(s, plan_id, user), user)


@router.patch("/meeting-plans/{plan_id}")
def update_plan(
    plan_id: int,
    body: PlanPatch,
    request: Request,
    s: Session = Depends(db),
    user: m.User = Depends(current_user),
    cfg: Settings = Depends(settings),
):
    plan = _visible_plan(s, plan_id, user)
    _require_organizer_editable(plan, user)
    f = body.model_fields_set
    for required_field in ("title", "starts_at", "ends_at", "attendee_ids"):
        if required_field in f and getattr(body, required_field) is None:
            raise invalid(f"{required_field} cannot be null", {"field": required_field})

    new_title = body.title if "title" in f else plan.title
    new_agenda = ((body.agenda or "").strip() or None) if "agenda" in f else plan.agenda
    new_project_id = body.project_id if "project_id" in f else plan.project_id
    new_starts_at = body.starts_at if "starts_at" in f else plan.starts_at
    new_ends_at = body.ends_at if "ends_at" in f else plan.ends_at
    new_meet_url = _clean_meet_url(body.meet_url) if "meet_url" in f else plan.meet_url

    _validate_times(new_starts_at, new_ends_at)
    if new_project_id != plan.project_id:
        _check_project(s, new_project_id, user)

    old_ids_list = [a.user_id for a in plan.attendees]
    old_id_set = set(old_ids_list)
    if "attendee_ids" in f:
        new_ids_list = _check_attendees(
            request, s, cfg, user, body.attendee_ids,
            organizer_id=plan.organizer_user_id, existing_ids=old_id_set,
        )
    else:
        new_ids_list = old_ids_list
    new_id_set = set(new_ids_list)

    meet_changed = new_meet_url != plan.meet_url
    content_changed = (
        new_title != plan.title
        or new_agenda != plan.agenda
        or new_starts_at != plan.starts_at
        or new_ends_at != plan.ends_at
        or meet_changed
    )
    attendees_changed = new_id_set != old_id_set
    project_changed = new_project_id != plan.project_id

    if not (content_changed or attendees_changed or project_changed):
        return serialize.meeting_plan(plan, user)

    old_users = {a.user_id: a.user for a in plan.attendees}
    removed_users = [old_users[uid] for uid in old_ids_list if uid not in new_id_set]
    added_ids = [uid for uid in new_ids_list if uid not in old_id_set]
    kept_ids = [uid for uid in new_ids_list if uid in old_id_set]

    if content_changed or attendees_changed:
        unsent_invites = plan_mail.unsent_user_ids(s, plan.plan_id, "invite")
        unsent_changes = plan_mail.unsent_user_ids(s, plan.plan_id, "changed")
        plan_mail.drop_unsent(s, plan.plan_id)
        removed_to_mail = [u for u in removed_users if u.user_id not in unsent_invites]
        if removed_to_mail:
            # Removed email uses the OLD title and time before plan is mutated.
            plan_mail.removed(s, cfg, plan, removed_to_mail, expires_at=plan_mail._expires_iso(new_starts_at))

    plan.title = new_title
    plan.agenda = new_agenda
    plan.project_id = new_project_id
    plan.starts_at = new_starts_at
    plan.ends_at = new_ends_at
    plan.meet_url = new_meet_url
    if meet_changed:
        plan.meet_state = "manual" if new_meet_url is not None else "none"
        plan.meet_error = None
    if attendees_changed:
        plan.attendees.clear()
        s.flush()
        plan.attendees = [m.MeetingPlanAttendee(user_id=uid) for uid in new_ids_list]
        plan.updated_at = m.now_iso()
    s.flush()
    s.refresh(plan)

    if content_changed or attendees_changed:
        by_uid = {a.user_id: a.user for a in plan.attendees}
        need_invite = [by_uid[uid] for uid in new_ids_list if uid in added_ids or (uid in kept_ids and uid in unsent_invites)]
        need_changed = [by_uid[uid] for uid in kept_ids
                        if uid not in unsent_invites and (content_changed or uid in unsent_changes)]
        plan_mail.invited(s, cfg, plan, need_invite)
        plan_mail.changed(s, cfg, plan, need_changed)
        plan_mail.schedule_reminder(s, cfg, plan)
        _notify_plan(s, added_ids, "meeting_planned", plan, user)
        if content_changed:
            _notify_plan(s, kept_ids, "meeting_plan_changed", plan, user)

    s.commit()
    return serialize.meeting_plan(plan, user)


@router.post("/meeting-plans/{plan_id}/cancel")
def cancel_plan(
    plan_id: int,
    s: Session = Depends(db),
    user: m.User = Depends(current_user),
    cfg: Settings = Depends(settings),
):
    plan = _visible_plan(s, plan_id, user)
    _require_organizer_editable(plan, user)
    plan.status = "cancelled"
    plan_mail.drop_unsent(s, plan.plan_id)
    plan_mail.cancelled(s, cfg, plan, [a.user for a in plan.attendees])
    _notify_plan(s, [a.user_id for a in plan.attendees], "meeting_plan_cancelled", plan, user)
    s.commit()
    s.refresh(plan)
    return serialize.meeting_plan(plan, user)


@router.post("/meeting-plans/{plan_id}/meet-link")
def create_meet_link(
    plan_id: int,
    s: Session = Depends(db),
    user: m.User = Depends(current_user),
    cfg: Settings = Depends(settings),
):
    plan = _visible_plan(s, plan_id, user)
    _require_organizer_editable(plan, user)
    if plan.meet_url is not None:
        raise conflict("the meeting plan already has a Meet link")
    if not cfg.meet_on:
        raise ApiError(503, "meet_failed", "Google Meet is not configured")

    s.commit()
    try:
        url = meet.create_link(cfg)
    except meet.MeetError as exc:
        s.refresh(plan)
        if plan.meet_url is None and plan.status != "cancelled":
            plan.meet_state = "failed"
            plan.meet_error = str(exc)
            s.commit()
        raise ApiError(503, "meet_failed", str(exc))

    s.refresh(plan)
    if (
        plan.meet_url is not None
        or plan.status == "cancelled"
        or _parse_local_dt(plan.starts_at, "starts_at") <= dt.datetime.now(mail.VN_TZ)
    ):
        raise conflict("the meeting plan changed while creating the Meet link")

    plan.meet_url = url
    plan.meet_state = "created"
    plan.meet_error = None
    s.flush()
    s.refresh(plan)

    unsent_invites = plan_mail.unsent_user_ids(s, plan.plan_id, "invite")
    plan_mail.drop_unsent(s, plan.plan_id)
    users = [a.user for a in plan.attendees]
    need_invite = [u for u in users if u.user_id in unsent_invites]
    need_changed = [u for u in users if u.user_id not in unsent_invites]
    plan_mail.invited(s, cfg, plan, need_invite)
    plan_mail.changed(s, cfg, plan, need_changed)
    plan_mail.schedule_reminder(s, cfg, plan)
    _notify_plan(s, [u.user_id for u in users], "meeting_plan_changed", plan, user)
    s.commit()
    return serialize.meeting_plan(plan, user)
