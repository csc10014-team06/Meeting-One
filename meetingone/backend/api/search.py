"""Search across meetings: GET /search (contract stub).

OWNER: the Search member (see the parallel work plan). Only this file, backend/tests/test_search.py, the new
migration 0003_search_index and frontend/src/features/search/ belong to Search. The query parameters and the
response shape (SearchPage in docs/openapi.yaml) are the contract: change them only through a contract PR.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import models as m
from .deps import current_user, db
from .errors import ApiError

router = APIRouter(tags=["Search"])


@router.get("/search")
def search_segments(q: str = Query(min_length=2, max_length=200), limit: int = Query(20, ge=1, le=100),
                    offset: int = Query(0, ge=0), user: m.User = Depends(current_user), s: Session = Depends(db)):
    """-> {items: [SearchHit], total, limit, offset}, only meetings the user hosts or takes part in."""
    raise ApiError(501, "not_implemented", "search is not implemented yet")
