"""E-mail notifications and 1-hour reminders for planned meetings (D20)."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import models as m
from ..settings import Settings
from . import mail


def _parse_local(value: str) -> dt.datetime:
    return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M").replace(tzinfo=mail.VN_TZ)


def _expires_iso(starts_at: str) -> str:
    return mail._iso(_parse_local(starts_at).astimezone(dt.timezone.utc))


def _time_text(starts_at: str, ends_at: str) -> str:
    s = _parse_local(starts_at)
    e = _parse_local(ends_at)
    if s.date() == e.date():
        return f"{s:%H:%M} - {e:%H:%M}, {s:%d/%m/%Y}"
    return f"{s:%H:%M %d/%m/%Y} - {e:%H:%M %d/%m/%Y}"


def _rows(cfg: Settings, plan: m.MeetingPlan, *, include_meet: bool) -> tuple[list[tuple[str, str]], tuple[str, str]]:
    rows: list[tuple[str, str]] = [
        ("Cuộc họp", plan.title),
        ("Thời gian", _time_text(plan.starts_at, plan.ends_at)),
    ]
    if plan.organizer is not None:
        rows.append(("Người tổ chức", plan.organizer.display_name))
    if plan.agenda:
        rows.append(("Nội dung", plan.agenda))
    if include_meet:
        rows.append(("Link Meet", plan.meet_url or "Link Meet sẽ được gửi sau"))
    button = ("Vào Google Meet", plan.meet_url) if (include_meet and plan.meet_url) else ("Mở MeetingOne", cfg.app_url)
    return rows, button


def _queue_for_users(
    s: Session,
    cfg: Settings,
    plan: m.MeetingPlan,
    users: list[m.User],
    *,
    kind: str,
    subject: str,
    heading: str,
    intro: str,
    include_meet: bool,
    send_at: str | None = None,
    expires_at: str | None = None,
) -> None:
    if not cfg.mail_on or not users:
        return
    rows, button = _rows(cfg, plan, include_meet=include_meet)
    exp = expires_at or _expires_iso(plan.starts_at)
    for u in users:
        text, html_body = mail.render(u.display_name, heading, intro, rows, button)
        mail.enqueue(
            s,
            u.user_id,
            kind,
            subject,
            text,
            html_body,
            plan_id=plan.plan_id,
            send_at=send_at,
            expires_at=exp,
        )


def invited(s: Session, cfg: Settings, plan: m.MeetingPlan, users: list[m.User]) -> None:
    _queue_for_users(
        s,
        cfg,
        plan,
        users,
        kind="invite",
        subject=mail.subject_line(f"Lời mời họp: {plan.title}"),
        heading="Lời mời tham dự cuộc họp",
        intro="Bạn được mời tham dự cuộc họp sau:",
        include_meet=True,
    )


def changed(s: Session, cfg: Settings, plan: m.MeetingPlan, users: list[m.User]) -> None:
    _queue_for_users(
        s,
        cfg,
        plan,
        users,
        kind="changed",
        subject=mail.subject_line(f"Lịch họp thay đổi: {plan.title}"),
        heading="Lịch họp đã thay đổi",
        intro="Thông tin cuộc họp sau đã được cập nhật:",
        include_meet=True,
    )


def cancelled(s: Session, cfg: Settings, plan: m.MeetingPlan, users: list[m.User]) -> None:
    _queue_for_users(
        s,
        cfg,
        plan,
        users,
        kind="cancelled",
        subject=mail.subject_line(f"Đã huỷ lịch họp: {plan.title}"),
        heading="Cuộc họp đã bị huỷ",
        intro="Cuộc họp sau đã bị huỷ:",
        include_meet=False,
    )


def removed(
    s: Session,
    cfg: Settings,
    plan: m.MeetingPlan,
    users: list[m.User],
    *,
    expires_at: str | None = None,
) -> None:
    _queue_for_users(
        s,
        cfg,
        plan,
        users,
        kind="removed",
        subject=mail.subject_line(f"Bạn không còn trong lịch họp: {plan.title}"),
        heading="Bạn không còn trong lịch họp",
        intro="Bạn đã được rút khỏi danh sách tham dự cuộc họp sau:",
        include_meet=False,
        expires_at=expires_at,
    )


def schedule_reminder(s: Session, cfg: Settings, plan: m.MeetingPlan) -> None:
    if not cfg.mail_on:
        return
    start_local = _parse_local(plan.starts_at)
    remind_utc = start_local.astimezone(dt.timezone.utc) - dt.timedelta(minutes=60)
    if remind_utc <= dt.datetime.now(dt.timezone.utc):
        return
    users = [a.user for a in plan.attendees]
    _queue_for_users(
        s,
        cfg,
        plan,
        users,
        kind="reminder",
        subject=mail.subject_line(f"Sắp họp lúc {start_local:%H:%M}: {plan.title}"),
        heading=f"Nhắc lịch họp lúc {start_local:%H:%M}",
        intro="Cuộc họp của bạn sắp bắt đầu trong 60 phút:",
        include_meet=True,
        send_at=mail._iso(remind_utc),
    )


def drop_unsent(s: Session, plan_id: int) -> None:
    """Drop what a newer e-mail replaces. A "removed" notice stays: that person gets nothing newer."""
    s.execute(
        delete(m.EmailOutbox).where(
            m.EmailOutbox.plan_id == plan_id,
            m.EmailOutbox.sent_at.is_(None),
            m.EmailOutbox.kind != "removed",
        )
    )


def unsent_user_ids(s: Session, plan_id: int, kind: str) -> set[int]:
    """Users with an unsent row of this kind (keep failed rows too, so the next edit sends a new invite)."""
    rows = s.execute(
        select(m.EmailOutbox.user_id).where(
            m.EmailOutbox.plan_id == plan_id,
            m.EmailOutbox.sent_at.is_(None),
            m.EmailOutbox.kind == kind,
        )
    ).scalars()
    return set(rows)
