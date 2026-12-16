"""In-app notifications (the bell, D15). Text is a kind + params so the frontend shows it in Vietnamese or English.

Kinds and params:
    speakers_waiting  {meeting_title}                     host: checkpoint 1 is ready
    review_waiting    {meeting_title}                     host: checkpoint 2 is ready
    tasks_assigned    {meeting_title, count, by}          every account assignee: the host confirmed the meeting
    flag_sent         {task_title, by, reason}            meeting host / project owner: a member flagged a task
    flag_resolved     {task_title, by, reply}             the member who flagged: the host fixed it in Trello (D20)
    project_added     {project_name, by}                  a new project member
    meeting_planned        {title, starts_at, by}         attendees when a meeting is planned or they are added
    meeting_plan_changed   {title, starts_at, by}         kept attendees when title, agenda, time or Meet link changes
    meeting_plan_cancelled {title, by}                    attendees when a planned meeting is cancelled
    meeting_mail_failed    {title, to, mail_kind, reason} organizer: an e-mail of the plan was given up (mail.py)
Old rows may still have kinds task_done, task_reassigned and task_edited, and flag_resolved with an `action`
(removed in D20: the app no longer changes tasks after confirm); the bell keeps showing them.
No push; e-mails are in services/mail.py."""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from ..db import models as m


def notify(s: Session, user_id: int | None, kind: str, params: dict, href: str | None = None,
           *, skip: int | None = None) -> None:
    """skip: the person who caused the event never notifies themself."""
    if user_id is None or user_id == skip:
        return
    s.add(m.Notification(user_id=user_id, kind=kind, params=json.dumps(params, ensure_ascii=False), href=href))
