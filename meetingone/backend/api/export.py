"""Export a meeting as Markdown minutes (biên bản). PDF is made in the browser from the print page (frontend
/meetings/:id/print), so the server needs no PDF library or Vietnamese font files."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..db import models as m
from ..db import repo
from ..services import export_md
from . import serialize
from .deps import MeetingAccess, access, db
from .errors import ApiError, invalid
from .tasks import _need_tasks, _tasks

router = APIRouter(tags=["Export"])


def _sections(include: str | None) -> list[str]:
    wanted = [x.strip() for x in (include or ",".join(export_md.DEFAULT_SECTIONS)).split(",") if x.strip()]
    bad = [x for x in wanted if x not in export_md.SECTIONS]
    if bad or not wanted:
        raise invalid("unknown or empty include", {"field": "include", "allowed": list(export_md.SECTIONS)})
    return [x for x in export_md.SECTIONS if x in wanted]


@router.get("/meetings/{meeting_id}/export.md", response_class=Response,
            responses={200: {"content": {"text/markdown": {}}}})
def export_markdown(include: str | None = None, lang: str = "vi",
                    a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """Any participant may export (same rule as viewing). Summary/tasks need status `done`, the transcript needs
    segments; otherwise 409 `not_ready`."""
    if lang not in export_md.LANGS:
        raise invalid("unknown lang", {"field": "lang", "allowed": list(export_md.LANGS)})
    sections = _sections(include)
    mt = a.meeting
    if "summary" in sections or "tasks" in sections:
        _need_tasks(mt)
    segs = repo.segments(s, mt.meeting_id)
    if "transcript" in sections and not segs:
        raise ApiError(409, "not_ready", "the transcript is not ready yet", {"status": mt.status})
    by_id = {g.segment_id: g for g in segs}
    tasks = [serialize.task(t, by_id) for t in _tasks(s, mt.meeting_id)] if "tasks" in sections else []
    body = export_md.render_meeting_markdown(
        mt, speakers=repo.speakers(s, mt.meeting_id), segments=segs, tasks=tasks, include=sections, lang=lang,
        exported_by=a.user.display_name, simulated=serialize.simulated(mt), now=m.now_iso())
    name = export_md.slug(mt.title, mt.meeting_id) + ".md"
    return Response(body, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"',
                             "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
