"""Export a meeting as Markdown minutes (biên bản). PDF is made in the browser from the print page (frontend
/meetings/:id/print), so the server needs no PDF library or Vietnamese font files."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..db import repo
from ..services import export_md
from . import serialize
from .deps import MeetingAccess, access, db
from .errors import invalid
from .tasks import _need_tasks, _tasks

router = APIRouter(tags=["Export"])


@router.get("/meetings/{meeting_id}/export.md", response_class=Response,
            responses={200: {"content": {"text/markdown": {}}}})
def export_markdown(lang: str = "vi", a: MeetingAccess = Depends(access), s: Session = Depends(db)):
    """Any participant may export (same rule as viewing). One fixed document: summary as bullet points and the tasks
    grouped by person with their deadlines. Needs status `done`, otherwise 409 `not_ready`."""
    if lang not in export_md.LANGS:
        raise invalid("unknown lang", {"field": "lang", "allowed": list(export_md.LANGS)})
    mt = a.meeting
    _need_tasks(mt)
    by_id = {g.segment_id: g for g in repo.segments(s, mt.meeting_id)}
    tasks = [serialize.task(t, by_id) for t in _tasks(s, mt.meeting_id)]
    body = export_md.render_meeting_markdown(mt, tasks=tasks, lang=lang, simulated=serialize.simulated(mt))
    name = export_md.slug(mt.title, mt.meeting_id) + ".md"
    return Response(body, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"',
                             "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
