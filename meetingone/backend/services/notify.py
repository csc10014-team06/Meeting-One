"""In-app notifications (the bell, D15). Text is a kind + params so the frontend shows it in Vietnamese or English.

Kinds and params:
    speakers_waiting  {meeting_title}                     host: checkpoint 1 is ready
    review_waiting    {meeting_title}                     host: checkpoint 2 is ready
    tasks_assigned    {meeting_title, count, by}          every account assignee: the host confirmed the meeting
    task_done         {task_title, by, done_all}          meeting host: an assignee finished their part of a task;
                                                          done_all = every assignee (accounts and guests) is done
    flag_sent         {task_title, by, reason}            meeting host / project owner: a member flagged a task
    flag_resolved     {task_title, by, action, reply}     the member who flagged
    task_reassigned   {task_title, by}                    the new assignee
    task_edited       {task_title, by}                    the other account assignees, when a flag's "edit"
                                                          changed the task's title / deadline (D17)
    project_added     {project_name, by}                  a new project member
No e-mail or push (out of scope)."""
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
