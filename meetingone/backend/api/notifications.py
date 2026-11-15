"""/me/notifications: the bell (D15). The frontend polls; nothing is pushed or e-mailed."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import models as m
from .deps import current_user, db

router = APIRouter(tags=["Notifications"])


def _out(n: m.Notification) -> dict:
    return {"notification_id": n.notification_id, "kind": n.kind, "params": json.loads(n.params or "{}"),
            "href": n.href, "created_at": n.created_at, "read": n.read_at is not None}


@router.get("/me/notifications")
def list_notifications(limit: int = Query(30, ge=1, le=100), s: Session = Depends(db),
                       user: m.User = Depends(current_user)):
    rows = s.execute(select(m.Notification).where(m.Notification.user_id == user.user_id)
                     .order_by(m.Notification.created_at.desc(), m.Notification.notification_id.desc())
                     .limit(limit)).scalars().all()
    unread = s.execute(select(func.count()).select_from(m.Notification).where(
        m.Notification.user_id == user.user_id, m.Notification.read_at.is_(None))).scalar_one()
    return {"items": [_out(n) for n in rows], "unread": unread}


class ReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int] | None = None


@router.post("/me/notifications/read")
def mark_read(body: ReadIn | None = None, s: Session = Depends(db), user: m.User = Depends(current_user)):
    """ids: mark these; no ids: mark all."""
    q = update(m.Notification).where(m.Notification.user_id == user.user_id, m.Notification.read_at.is_(None))
    if body and body.ids:
        q = q.where(m.Notification.notification_id.in_(body.ids))
    s.execute(q.values(read_at=m.now_iso()))
    s.flush()
    return list_notifications(30, s, user)
