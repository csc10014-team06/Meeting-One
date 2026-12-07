"""GET /users?q= (participant picker).

With PRIVATE_DIRECTORY=true (shared server, D16) the list only holds people you share a project or a meeting with;
anyone else is found only by typing their exact e-mail, which also lets you add them (directory.Introductions)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import models as m
from ..services import directory
from . import serialize
from .deps import current_user, db

router = APIRouter(tags=["Users"])


@router.get("/users")
def search_users(request: Request, q: str = "", limit: int = Query(20, ge=1, le=100), s: Session = Depends(db),
                 user: m.User = Depends(current_user)):
    stmt = select(m.User).order_by(m.User.display_name).limit(limit)
    q = q.strip()
    match = None
    if q:
        like = f"%{q}%"
        match = or_(m.User.display_name.ilike(like), m.User.full_name.ilike(like), m.User.email.ilike(like))
    if request.app.state.settings.private_directory:
        known = m.User.user_id.in_(select(directory.contact_ids(user.user_id).subquery().c[0]))
        cond = known if match is None else (known & match)
        if q:
            cond = or_(cond, func.lower(m.User.email) == q.lower())
        stmt = stmt.where(cond)
    elif match is not None:
        stmt = stmt.where(match)
    rows = list(s.execute(stmt).scalars())
    if request.app.state.settings.private_directory and q:
        for u in rows:
            if u.email.lower() == q.lower():
                request.app.state.introductions.remember(user.user_id, u.user_id)
    return {"items": [serialize.user_brief(u) for u in rows]}
