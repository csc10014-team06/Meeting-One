"""Private user directory for the shared server (D16, PRIVATE_DIRECTORY=true).

Anyone may sign up on the shared link, so a new account must not be able to list every user (names + e-mails) or
add strangers to its projects and meetings by guessing user ids. A user is visible to you when you share a project
or a meeting, or when you typed their exact e-mail address in the people search (an "introduction", kept in memory
for INTRODUCTION_S; after a restart you just search the e-mail again)."""
from __future__ import annotations

import threading
import time
from typing import Iterable

from sqlalchemy import select, union
from sqlalchemy.orm import Session

from ..db import models as m

INTRODUCTION_S = 24 * 3600


class Introductions:
    def __init__(self, ttl_s: int = INTRODUCTION_S):
        self.ttl = ttl_s
        self._seen: dict[tuple[int, int], float] = {}
        self._lock = threading.Lock()

    def remember(self, me: int, other: int) -> None:
        with self._lock:
            now = time.monotonic()
            self._seen = {k: t for k, t in self._seen.items() if t > now}  # drop expired ones
            self._seen[(me, other)] = now + self.ttl

    def known(self, me: int, other: int) -> bool:
        with self._lock:
            return self._seen.get((me, other), 0) > time.monotonic()


def contact_ids(me: int):
    """SELECT of every user id that shares a project or a meeting with `me` (`me` included)."""
    my_projects = select(m.ProjectMember.project_id).where(m.ProjectMember.user_id == me)
    my_meetings = select(m.Participant.meeting_id).where(m.Participant.user_id == me)
    hosted = select(m.Meeting.meeting_id).where(m.Meeting.host_user_id == me)
    return union(
        select(m.ProjectMember.user_id).where(m.ProjectMember.project_id.in_(my_projects)),
        select(m.Participant.user_id).where(m.Participant.meeting_id.in_(my_meetings)),
        select(m.Participant.user_id).where(m.Participant.meeting_id.in_(hosted)),
        select(m.User.user_id).where(m.User.user_id == me),
    )


def hidden(s: Session, intro: Introductions, me: int, ids: Iterable[int]) -> list[int]:
    """The ids in `ids` that `me` may not reference (callers answer them exactly like unknown users)."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    visible = set(s.execute(select(contact_ids(me).subquery().c[0])).scalars())
    return [i for i in ids if i not in visible and not intro.known(me, i)]
