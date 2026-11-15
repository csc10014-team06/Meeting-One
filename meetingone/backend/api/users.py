"""GET /users?q= (participant picker)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..db import models as m
from . import serialize
from .deps import current_user, db

router = APIRouter(tags=["Users"])


@router.get("/users")
def search_users(q: str = "", limit: int = Query(20, ge=1, le=100), s: Session = Depends(db),
                 _user: m.User = Depends(current_user)):
    stmt = select(m.User).order_by(m.User.display_name).limit(limit)
    q = q.strip()
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(m.User.display_name.ilike(like), m.User.full_name.ilike(like), m.User.email.ilike(like)))
    return {"items": [serialize.user_brief(u) for u in s.execute(stmt).scalars()]}
