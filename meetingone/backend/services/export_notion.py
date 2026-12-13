"""Export the approved tasks of a confirmed meeting to Notion, once and one way (D20 plan 2).

How it starts: POST /meetings/{id}/confirm calls `request_export()`, which stores a `notion_exports` row (pending) in
the confirm's transaction; once that commits, the hook from `install()` queues the job. Nothing else starts an export:
a script that sets review_state itself sends nothing. The row survives a restart: JobRunner.recover() queues pending
exports again.

One run at a time: "pending" means queued or running. The app's Retry and the command line both take the export with
`claim()`, a single UPDATE that only succeeds when no other run holds it, so two runs never create the same pages.

No duplicates: each finished task is committed at once, tasks that have a page are never sent again, and before creating
anything Notion is asked which pages of this meeting it already has (a stop between "created" and "saved").

The host retries from the app (POST /meetings/{id}/export/notion/retry). On the host machine, also for meetings
confirmed before this feature or exported with the fake client:
    python -m backend.services.export_notion <meeting_id>"""
from __future__ import annotations

import argparse
import logging
import sys
from typing import Iterable, Sequence

from sqlalchemy import event, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from ..db import models as m
from ..db.models import NotionExport, NotionTaskPage
from ..db.session import Database, upgrade
from ..settings import Settings, get_settings
from .notion import (FAKE_PREFIX, NotionClient, NotionError, Page, external_id, make_client, page_children,
                     page_properties)

log = logging.getLogger("meetingone.notion")
QUEUE = "notion_export"  # key in Session.info: meetings to queue after the commit


# ---- trigger ----
def request_export(s: Session, mt: m.Meeting, settings: Settings) -> None:
    """Called by confirm() inside its transaction. The job is queued only once that transaction commits."""
    if settings.notion_mode == "off" or s.get(NotionExport, mt.meeting_id) is not None:
        return
    allowed = _may_export(mt, settings)
    row = NotionExport(meeting_id=mt.meeting_id, state="pending" if allowed else "skipped")
    s.add(row)
    set_committed_value(mt, "notion_export", row)  # the confirm's answer already shows the state
    if allowed:
        s.info.setdefault(QUEUE, []).append(mt.meeting_id)


def install(db: Database, runner) -> None:
    """After a commit, `runner.submit_export(meeting_id)` for each meeting `request_export` stored in it."""

    @event.listens_for(db.Session, "after_commit")
    def _queue(s: Session) -> None:
        for meeting_id in s.info.pop(QUEUE, []):
            try:
                runner.submit_export(meeting_id)
            except RuntimeError:  # the server is shutting down: the confirm stands, recover() queues the export again
                log.warning("export of %s not queued, it starts again with the server", meeting_id)

    @event.listens_for(db.Session, "after_rollback")
    def _forget(s: Session) -> None:
        s.info.pop(QUEUE, None)


def _may_export(mt: m.Meeting, settings: Settings) -> bool:
    """NOTION_EXPORT_EMAILS: one token serves the whole server, so the list limits who writes to the team's Notion."""
    emails = settings.notion_export_emails
    return not emails or (mt.host is not None and mt.host.email.strip().lower() in emails)


def claim(s: Session, meeting_id: str, from_states: Iterable[str] | None = None) -> bool:
    """Set the export to pending in one statement; False when another run holds it (or its state is not in
    `from_states`). None: any state but pending, and a meeting without a row (confirmed before this feature) gets one."""
    held = NotionExport.state.in_(tuple(from_states)) if from_states is not None else NotionExport.state != "pending"
    took = s.execute(update(NotionExport).where(NotionExport.meeting_id == meeting_id, held)
                     .values(state="pending", error=None, updated_at=m.now_iso())).rowcount
    if took or from_states is not None:
        return bool(took)
    return bool(s.execute(insert(NotionExport).values(meeting_id=meeting_id, state="pending")
                          .on_conflict_do_nothing()).rowcount)


def pending_meetings(s: Session) -> list[str]:
    return list(s.execute(select(NotionExport.meeting_id).where(NotionExport.state == "pending")
                          .order_by(NotionExport.created_at)).scalars())


# ---- job ----
def export_meeting(db: Database, meeting_id: str, client: NotionClient, base_url: str) -> str | None:
    """Send what is not in Notion yet; returns the new state (None: the meeting was deleted or is not confirmed)."""
    with db.session() as s:
        mt = s.get(m.Meeting, meeting_id)
        if mt is None or mt.review_state != "confirmed":  # rule 1: nothing leaves before a person confirmed it
            return None
        todo = _payloads(s, mt, client, base_url)
    error = None
    try:
        known = client.existing_pages(meeting_id) if todo else {}
    except NotionError as e:
        todo, error = [], str(e)
    for i, (task_id, properties, children) in enumerate(todo):
        try:
            page = known.get(external_id(meeting_id, task_id)) or client.create_page(properties, children)
        except NotionError as e:
            rest = [x[0] for x in todo[i:]] if e.stop else [task_id]
            for tid in rest:
                _save(db, meeting_id, tid, error=str(e))
            if e.stop:
                break
            continue
        if not _save(db, meeting_id, task_id, page=page):
            break  # deleted meanwhile: send nothing more
    return _finish(db, meeting_id, client.fake, error)


def _payloads(s: Session, mt: m.Meeting, client: NotionClient, base_url: str) -> list[tuple[str, dict, list[dict]]]:
    pages = {p.task_id: p for p in s.execute(
        select(NotionTaskPage).where(NotionTaskPage.meeting_id == mt.meeting_id)).scalars()}
    out = []
    for t in _approved(s, mt.meeting_id):
        if _exported(pages.get(t.task_id), client.fake):
            continue
        evidence = [(e.segment_id, e.quote) for e in t.evidence]
        out.append((t.task_id, page_properties(
            meeting_id=mt.meeting_id, task_id=t.task_id, title=t.title,
            assignees=[a.display_name for a in t.assignees if a.display_name],
            deadline=t.deadline, timezone=mt.timezone, deadline_text=t.deadline_text,
            meeting=f"{mt.title} ({mt.meeting_date})" if mt.title else mt.meeting_date,
            project=mt.project.name if mt.project else None, evidence=evidence, confidence=t.confidence,
            base_url=base_url), page_children(evidence)))
    return out


def _approved(s: Session, meeting_id: str) -> list[m.Task]:
    return list(s.execute(select(m.Task).where(m.Task.meeting_id == meeting_id, m.Task.review_status == "approved")
                          .order_by(m.Task.task_id)).scalars())


def _exported(page: NotionTaskPage | None, fake: bool) -> bool:
    """A page written by the fake client does not count once the real one is configured."""
    return page is not None and page.page_id is not None and (fake or not page.page_id.startswith(FAKE_PREFIX))


def _save(db: Database, meeting_id: str, task_id: str, *, page: Page | None = None, error: str | None = None) -> bool:
    """One transaction per task, so a stop never loses the id of a page that was created. False: the task is gone."""
    with db.session() as s:
        if s.get(m.Task, (meeting_id, task_id)) is None:
            return False
        row = s.get(NotionTaskPage, (meeting_id, task_id))
        if row is None:
            row = NotionTaskPage(meeting_id=meeting_id, task_id=task_id)
            s.add(row)
        if page is not None:
            row.page_id, row.url, row.exported_at = page.page_id, page.url, m.now_iso()
        row.error = error
    return True


def _finish(db: Database, meeting_id: str, fake: bool, error: str | None) -> str | None:
    with db.session() as s:
        if s.get(m.Meeting, meeting_id) is None:
            return None
        pages = {p.task_id: p for p in s.execute(
            select(NotionTaskPage).where(NotionTaskPage.meeting_id == meeting_id)).scalars()}
        tasks = [t.task_id for t in _approved(s, meeting_id)]
        sent = [pages[t].page_id for t in tasks if _exported(pages.get(t), fake)]
        ok = len(sent)
        if ok < len(tasks) or error:
            state = "partial" if ok else "failed"
        else:  # read from the pages, not from the client: pages sent earlier by the real one stay "done"
            state = "fake" if any(p.startswith(FAKE_PREFIX) for p in sent) else "done"
        _set_state(s, meeting_id, state, error)
    log.info("export of %s: %s (%d of %d tasks)%s", meeting_id, state, ok, len(tasks), f", {error}" if error else "")
    return state


def mark_failed(db: Database, meeting_id: str, error: str) -> None:
    with db.session() as s:
        if s.get(m.Meeting, meeting_id) is not None:
            _set_state(s, meeting_id, "failed", error)


def _set_state(s: Session, meeting_id: str, state: str, error: str | None) -> None:
    row = s.get(NotionExport, meeting_id)
    if row is None:  # confirmed before this feature, or with NOTION_MODE=off: exported by hand
        row = NotionExport(meeting_id=meeting_id)
        s.add(row)
    row.state, row.error = state, error


# ---- command line ----
def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m backend.services.export_notion",
                                 description="Export a confirmed meeting to Notion, or retry the tasks that failed.")
    ap.add_argument("meeting_id")
    a = ap.parse_args(argv)
    cfg = get_settings()
    client = make_client(cfg)
    if client is None:
        print("NOTION_MODE=off: nothing exported", file=sys.stderr)
        return 1
    upgrade(cfg.db_url)
    db = Database(cfg.db_url)
    with db.session() as s:
        mt = s.get(m.Meeting, a.meeting_id)
        problem = ("no such meeting" if mt is None else
                   "the host has not confirmed this meeting yet" if mt.review_state != "confirmed" else
                   None if claim(s, a.meeting_id) else
                   "this export is queued or running; if the server is off, it continues when the server starts")
    if problem:
        print(f"{a.meeting_id}: {problem}", file=sys.stderr)
        return 1
    try:
        state = export_meeting(db, a.meeting_id, client, cfg.link_base_url)
    except Exception as e:  # never leave it pending: the server would take it over at its next start
        mark_failed(db, a.meeting_id, f"internal error ({type(e).__name__})")
        raise
    with db.session() as s:
        row = s.get(NotionExport, a.meeting_id)
        errors = s.execute(select(NotionTaskPage.task_id, NotionTaskPage.error).where(
            NotionTaskPage.meeting_id == a.meeting_id, NotionTaskPage.error.is_not(None))).all()
        print(f"{a.meeting_id}: {state}" + (f" ({row.error})" if row is not None and row.error else ""))
    for task_id, error in errors:
        print(f"  {task_id}: {error}")
    if state == "fake":
        print("  fake client: nothing was sent to Notion (set NOTION_TOKEN and NOTION_DATABASE_ID)")
    return 0 if state in ("done", "fake") else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
