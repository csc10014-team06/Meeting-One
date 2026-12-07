"""Search across meetings: GET /search (SQLite FTS5 over transcript segments).

OWNER: the Search member (see the parallel work plan). Only this file, backend/tests/test_search.py, the new
migration 0004_search_index and frontend/src/features/search/ belong to Search. The query parameters and the
response shape (SearchPage in docs/openapi.yaml) are the contract: change them only through a contract PR.
"""
from __future__ import annotations

import re
import unicodedata

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import models as m
from .deps import current_user, db
from .errors import invalid

router = APIRouter(tags=["Search"])

_MAX_SNIPPET_CHARS = 160
_LEAD_CONTEXT_CHARS = 50
_TOKEN_RE = re.compile(r"[^\W_]+")

_BASE_FROM = """
FROM segments_fts
JOIN segments seg
  ON seg.meeting_id = segments_fts.meeting_id AND seg.segment_id = segments_fts.segment_id
JOIN meetings mt
  ON mt.meeting_id = seg.meeting_id
LEFT JOIN meeting_participants mp
  ON mp.meeting_id = mt.meeting_id AND mp.user_id = :uid
LEFT JOIN speakers sp
  ON sp.meeting_id = seg.meeting_id AND sp.speaker_id = seg.speaker_id
WHERE segments_fts MATCH :expr
  AND (mt.host_user_id = :uid OR mp.user_id IS NOT NULL)
"""


def _fts_query(q: str) -> str:
    """Quote every whitespace-separated term so FTS5 operators/punctuation never cause syntax errors."""
    return " ".join('"' + term.replace('"', '""') + '"' for term in q.split())


def _fold_with_map(value: str) -> tuple[str, list[tuple[int, int]]]:
    """Fold Unicode diacritics (matching FTS5 unicode61 remove_diacritics 2) while keeping original char spans."""
    folded_chars: list[str] = []
    spans: list[tuple[int, int]] = []
    n = len(value)
    i = 0
    while i < n:
        j = i + 1
        while j < n and unicodedata.category(value[j]) == "Mn":
            j += 1
        base = "".join(
            ch for ch in unicodedata.normalize("NFD", value[i:j]) if unicodedata.category(ch) != "Mn"
        ).lower()
        for ch in base:
            folded_chars.append(ch)
            spans.append((i, j))
        i = j
    return "".join(folded_chars), spans


def _snippet_window(value: str, hits: list[tuple[int, int]]) -> tuple[int, int]:
    if len(value) <= _MAX_SNIPPET_CHARS:
        return 0, len(value)
    anchor_start, anchor_end = hits[0] if hits else (0, 0)
    win_start = max(0, anchor_start - _LEAD_CONTEXT_CHARS)
    win_end = win_start + _MAX_SNIPPET_CHARS
    if win_end > len(value):
        win_end = len(value)
        win_start = max(0, win_end - _MAX_SNIPPET_CHARS)

    limit_start = anchor_start if hits else win_end
    if win_start > 0:
        if not value[win_start - 1].isspace() and not value[win_start].isspace():
            sp = value.find(" ", win_start, limit_start)
            if sp != -1:
                win_start = sp + 1
        while win_start < limit_start and value[win_start].isspace():
            win_start += 1

    limit_end = anchor_end if hits else win_start
    if win_end < len(value):
        if not value[win_end].isspace() and not value[win_end - 1].isspace():
            sp = value.rfind(" ", limit_end, win_end)
            if sp > limit_end:
                win_end = sp
        while win_end > limit_end and value[win_end - 1].isspace():
            win_end -= 1
    return win_start, win_end


def _build_snippet(value: str, query: str) -> list[dict]:
    """Shorten long segments around the first hit and split into plain-text {text, hit} parts."""
    folded_text, spans = _fold_with_map(value)
    folded_query, _ = _fold_with_map(query)
    query_tokens = set(_TOKEN_RE.findall(folded_query))

    hits: list[tuple[int, int]] = []
    if query_tokens:
        for match in _TOKEN_RE.finditer(folded_text):
            if match.group(0) in query_tokens:
                hits.append((spans[match.start()][0], spans[match.end() - 1][1]))

    win_start, win_end = _snippet_window(value, hits)
    parts: list[dict] = []

    def append_part(piece: str, is_hit: bool) -> None:
        if not piece:
            return
        if parts and parts[-1]["hit"] == is_hit:
            parts[-1]["text"] += piece
        else:
            parts.append({"text": piece, "hit": is_hit})

    if win_start > 0:
        append_part("…", False)

    cursor = win_start
    for h_start, h_end in hits:
        if h_end <= win_start or h_start >= win_end:
            continue
        s_idx = max(h_start, win_start)
        e_idx = min(h_end, win_end)
        if s_idx > cursor:
            append_part(value[cursor:s_idx], False)
        append_part(value[s_idx:e_idx], True)
        cursor = e_idx

    if cursor < win_end:
        append_part(value[cursor:win_end], False)
    if win_end < len(value):
        append_part("…", False)
    return parts


@router.get("/search")
def search_segments(q: str = Query(min_length=2, max_length=200), limit: int = Query(20, ge=1, le=100),
                    offset: int = Query(0, ge=0), user: m.User = Depends(current_user), s: Session = Depends(db)):
    """-> {items: [SearchHit], total, limit, offset}, only meetings the user hosts or takes part in."""
    cleaned = q.replace("\x00", "").strip()
    if len(cleaned) < 2:
        raise invalid("q must be at least 2 characters", {"field": "q"})

    expr = _fts_query(cleaned)
    params = {"expr": expr, "uid": user.user_id, "limit": limit, "offset": offset}
    total = s.execute(text(f"SELECT COUNT(*) {_BASE_FROM}"), params).scalar_one()
    rows = s.execute(
        text(
            f"""
            SELECT mt.meeting_id, mt.title, mt.meeting_date,
                   seg.segment_id, seg.speaker_id, sp.display_name,
                   seg.start_ms, seg.end_ms, seg.text
            {_BASE_FROM}
            ORDER BY mt.meeting_date DESC, mt.created_at DESC, mt.meeting_id DESC,
                     seg.start_ms ASC, seg.segment_id ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).all()

    items = [
        {
            "meeting_id": row.meeting_id,
            "meeting_title": row.title,
            "meeting_date": row.meeting_date,
            "segment_id": row.segment_id,
            "speaker_id": row.speaker_id,
            "speaker_name": row.display_name,
            "start_ms": row.start_ms,
            "end_ms": row.end_ms,
            "snippet": _build_snippet(row.text, cleaned),
        }
        for row in rows
    ]
    return {"items": items, "total": total, "limit": limit, "offset": offset}
