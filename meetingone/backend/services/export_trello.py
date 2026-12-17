"""Export the approved tasks of a confirmed meeting to its project's Trello board, once and one way (D20 plan 2).

How it starts: POST /meetings/{id}/confirm calls `request_export()`, which stores a `trello_exports` row (pending) in
the confirm's transaction; once that commits, the hook from `install()` queues the job. Nothing else starts an export:
a script that sets review_state itself sends nothing. The row survives a restart: JobRunner.recover() queues pending
exports again. A meeting in no project is `skipped`: boards are per project (attach it, then Retry).

Board members: the project's members with a linked Trello account are added to its private board, and removed when
they leave the project or unlink their account (only people the app added, never people added by hand). This runs at
each export, through `request_sync()` after a change of project members or of a person's linked account, and for every
board at start-up (a change queued just before a stop is not lost). The fake client stores no board and tracks no
member, so switching between fake and real never touches the real boards.

One run at a time: "pending" means queued or running. The app's Retry and the command line both take the export with
`claim()`, a single UPDATE that only succeeds when no other run holds it, so two runs never create the same cards.

No duplicates: each finished task is committed at once, tasks that have a card are never sent again, and before
creating anything Trello is asked which cards of the board it already has (a stop between "created" and "saved").

The host retries from the app (POST /meetings/{id}/export/trello/retry). On the host machine, also for meetings
confirmed before this feature or exported with the fake client:
    python -m backend.services.export_trello <meeting_id>"""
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
from ..db.models import (
    TrelloBoard,
    TrelloBoardMember,
    TrelloCard,
    TrelloCardMember,
    TrelloExport,
    TrelloInstall,
)
from ..db.session import Database, upgrade
from ..settings import Settings, get_settings
from .trello import (
    FAKE_PREFIX,
    Board,
    TrelloClient,
    TrelloError,
    card_fields,
    external_id,
    make_client,
)

log = logging.getLogger("meetingone.trello")
QUEUE = "trello_export"  # key in Session.info: meetings to queue after the commit
SYNC = "trello_sync"     # key in Session.info: projects whose board members to update after the commit
NO_PROJECT = "the meeting is in no project: Trello boards are per project (attach it to a project, then Retry)"
NOT_ALLOWED = "the host's e-mail is not in TRELLO_EXPORT_EMAILS, so this meeting is not exported"
NOT_CONFIRMED = "the meeting is not confirmed any more: nothing was sent"


# ---- trigger ----
def request_export(s: Session, mt: m.Meeting, settings: Settings) -> None:
    """Called by confirm() inside its transaction. The job is queued only once that transaction commits."""
    if settings.trello_mode == "off" or s.get(TrelloExport, mt.meeting_id) is not None:
        return
    reason = skip_reason(mt, settings)
    row = TrelloExport(meeting_id=mt.meeting_id, state="skipped" if reason else "pending", error=reason)
    s.add(row)
    set_committed_value(mt, "trello_export", row)  # the confirm's answer already shows the state
    if reason is None:
        s.info.setdefault(QUEUE, []).append(mt.meeting_id)


def request_sync(s: Session, project_ids: Iterable[int], settings: Settings) -> None:
    """Update the board members of these projects once the caller's transaction commits."""
    if settings.trello_mode != "off":
        s.info.setdefault(SYNC, set()).update(project_ids)


def install(db: Database, runner) -> None:
    """After a commit, queue the exports and board-member updates that the transaction asked for."""

    @event.listens_for(db.Session, "after_commit")
    def _queue(s: Session) -> None:
        for meeting_id in s.info.pop(QUEUE, []):
            try:
                runner.submit_export(meeting_id)
            except RuntimeError:  # the server is shutting down: the confirm stands, recover() queues the export again
                log.warning("export of %s not queued, it starts again with the server", meeting_id)
        for project_id in sorted(s.info.pop(SYNC, set())):
            try:
                runner.submit_sync(project_id)
            except RuntimeError:  # the next export of the project updates its board members
                log.warning("board members of project %s not updated: the server is stopping", project_id)

    @event.listens_for(db.Session, "after_rollback")
    def _forget(s: Session) -> None:
        s.info.pop(QUEUE, None)
        s.info.pop(SYNC, None)


def skip_reason(mt: m.Meeting, settings: Settings) -> str | None:
    """Why this meeting is not exported, or None. TRELLO_EXPORT_EMAILS: one token serves the whole server, so the list
    limits who writes to the team's Trello."""
    if mt.project is None:
        return NO_PROJECT
    emails = settings.trello_export_emails
    if emails and (mt.host is None or mt.host.email.strip().lower() not in emails):
        return NOT_ALLOWED
    return None


def claim(s: Session, meeting_id: str, from_states: Iterable[str] | None = None) -> bool:
    """Set the export to pending in one statement; False when another run holds it (or its state is not in
    `from_states`). None: any state but pending, and a meeting without a row (confirmed before this feature) gets one."""
    held = TrelloExport.state.in_(tuple(from_states)) if from_states is not None else TrelloExport.state != "pending"
    took = s.execute(update(TrelloExport).where(TrelloExport.meeting_id == meeting_id, held)
                     .values(state="pending", error=None, updated_at=m.now_iso())).rowcount
    if took or from_states is not None:
        return bool(took)
    return bool(s.execute(insert(TrelloExport).values(meeting_id=meeting_id, state="pending")
                          .on_conflict_do_nothing()).rowcount)


def pending_meetings(s: Session) -> list[str]:
    return list(s.execute(select(TrelloExport.meeting_id).where(TrelloExport.state == "pending")
                          .order_by(TrelloExport.created_at)).scalars())


# ---- job ----
def export_meeting(db: Database, meeting_id: str, client: TrelloClient, base_url: str) -> str | None:
    """Send what is not in Trello yet; returns the new state (None: the meeting was deleted or is not confirmed).
    Order: the board, then its members, then the cards, so a card only names people who are on the board now."""
    with db.session() as s:
        mt = s.get(m.Meeting, meeting_id)
        if mt is None:  # deleted: its export row went with it (ON DELETE CASCADE)
            return None
        if mt.review_state != "confirmed":  # rule 1: nothing leaves before a person confirmed it
            row = s.get(TrelloExport, meeting_id)  # no row = never queued: keep it that way
            if row is not None and row.state == "pending":  # never leave it "pending" (Retry would answer 409)
                row.state, row.error = "failed", NOT_CONFIRMED
            return None
        if mt.project is None:
            _set_state(s, meeting_id, "skipped", NO_PROJECT)
            return "skipped"
        project_id, project_name, key = mt.project.project_id, mt.project.name, board_key_of(s, mt.project.project_id)
    error = None
    todo: list[tuple[str, dict | TrelloError]] = []
    on_board: set[str] = set()
    try:
        board = _board(db, client, project_id, key, project_name)
        on_board = _sync_members(db, client, project_id, board.board_id)
        with db.session() as s:
            mt = s.get(m.Meeting, meeting_id)
            if mt is None:
                return None
            todo = _payloads(s, mt, client, base_url, on_board)
        known = client.existing_cards(board.board_id) if todo else {}
    except TrelloError as e:
        todo, error = [], str(e)
    for i, (task_id, fields) in enumerate(todo):
        try:
            if isinstance(fields, TrelloError):  # the content itself is wrong (an unreadable deadline)
                raise fields
            found = known.get(external_id(meeting_id, task_id))
            card = found or client.create_card(board.todo_list_id, fields)
        except TrelloError as e:
            rest = [x[0] for x in todo[i:]] if e.stop else [task_id]
            for tid in rest:
                _save(db, meeting_id, tid, error=str(e))
            if e.stop:
                break
            continue
        members = [] if found else [x for x in fields.get("idMembers", "").split(",") if x]
        if not _save(db, meeting_id, task_id, card=card, members=members):
            break  # deleted meanwhile: send nothing more
    if on_board and error is None:
        try:  # people who linked their account since the other cards of the project were sent
            _fill_cards(db, client, project_id, on_board)
        except TrelloError as e:  # this meeting's own cards are fine; the next sync tries the others again
            log.warning("members not added to older cards of project %s: %s", project_id, e)
    return _finish(db, meeting_id, client.fake, error)


def sync_project(db: Database, client: TrelloClient, project_id: int) -> None:
    """Board members after a change of project members or of a linked account, and for every board at start-up. A
    project without a board yet gets its members when its first meeting is exported."""
    if client.fake:  # fake boards are never stored and real ones are not the fake client's to change
        return
    with db.session() as s:
        row = s.get(TrelloBoard, project_id)
        board_id = row.board_id if row else None
    if board_id is None:
        return
    try:
        _fill_cards(db, client, project_id, _sync_members(db, client, project_id, board_id))
    except TrelloError as e:  # the next export of the project, or the next start, tries again
        log.warning("board members of project %s not updated: %s", project_id, e)


def board_projects(s: Session) -> list[int]:
    """Projects that have a board: their members are checked again at start-up (a change may have been lost)."""
    return list(s.execute(select(TrelloBoard.project_id).order_by(TrelloBoard.project_id)).scalars())


def board_key_of(s: Session, project_id: int) -> str:
    """"<install id>/<project id>": the ID line of the project's board, unique to this server's database."""
    return f"{s.execute(select(TrelloInstall.install_id)).scalar_one()}/{project_id}"


def _linked_members(p: m.Project, fake: bool) -> set[str]:
    """Trello member ids of the project's members who linked an account: the people who belong on its board. An
    account linked while the server used the fake client has a fake id: the real client leaves it out (link again)."""
    return {x.user.trello_member_id for x in p.members
            if x.user is not None and x.user.trello_member_id
            and (fake or not x.user.trello_member_id.startswith(FAKE_PREFIX))}


def _board(db: Database, client: TrelloClient, project_id: int, key: str, name: str) -> Board:
    if client.fake:  # never stored: the project's real board, if it has one, stays its board
        return client.open_board(key, name)
    with db.session() as s:
        row = s.get(TrelloBoard, project_id)
        if row is not None:
            return Board(row.board_id, row.url, row.todo_list_id)
    board = client.open_board(key, name)
    with db.session() as s:  # saved at once: the next run does not look for it again
        row = s.get(TrelloBoard, project_id) or TrelloBoard(project_id=project_id)
        row.board_id, row.url, row.todo_list_id = board.board_id, board.url, board.todo_list_id
        s.add(row)
    return board


def _sync_members(db: Database, client: TrelloClient, project_id: int, board_id: str) -> set[str]:
    """Make the board's members match the project's linked members; returns who may be put on cards.

    Removals come first and stop the export when they fail, so a person who left never sees new cards. A person
    already on the board (added by hand) is not tracked, so the app never removes them. The tracking row is written
    before the add, so a stop right after the add still lets the app remove them later. An add that Trello refuses
    for that person only (a closed account) leaves them off the cards and does not stop the rest."""
    with db.session() as s:
        p = s.get(m.Project, project_id)
        want = _linked_members(p, client.fake) if p else set()
    if client.fake:  # nothing is tracked for fake boards
        for member_id in sorted(want):
            client.add_board_member(board_id, member_id)
        return want
    with db.session() as s:
        added = set(s.execute(select(TrelloBoardMember.member_id)
                              .where(TrelloBoardMember.project_id == project_id)).scalars())
    for member_id in sorted(added - want):
        client.remove_board_member(board_id, member_id)
        _untrack(db, project_id, member_id)
    present = client.board_members(board_id)
    for member_id in sorted(want - added - present):
        with db.session() as s:
            if s.get(TrelloBoard, project_id) is None:  # the project was deleted meanwhile
                return set()
            s.add(TrelloBoardMember(project_id=project_id, member_id=member_id))
        try:
            client.add_board_member(board_id, member_id)
        except TrelloError as e:
            if e.status not in (400, 403, 404):
                raise
            log.warning("Trello member %s not added to the board of project %s: %s", member_id, project_id, e)
            _untrack(db, project_id, member_id)
            continue
        present.add(member_id)
    return want & present


def _untrack(db: Database, project_id: int, member_id: str) -> None:
    with db.session() as s:
        row = s.get(TrelloBoardMember, (project_id, member_id))
        if row is not None:
            s.delete(row)


def _payloads(s: Session, mt: m.Meeting, client: TrelloClient, base_url: str,
              on_board: set[str]) -> list[tuple[str, dict | TrelloError]]:
    cards = {c.task_id: c for c in s.execute(select(TrelloCard).where(TrelloCard.meeting_id == mt.meeting_id)).scalars()}
    out: list[tuple[str, dict | TrelloError]] = []
    for t in _approved(s, mt.meeting_id):
        if _exported(cards.get(t.task_id), client.fake):
            continue
        rows = sorted(t.assignees, key=lambda a: a.position)
        members = list(dict.fromkeys(a.user.trello_member_id for a in rows
                                     if a.user is not None and a.user.trello_member_id in on_board))
        try:
            fields: dict | TrelloError = card_fields(
                meeting_id=mt.meeting_id, task_id=t.task_id, title=t.title,
                assignees=[a.display_name for a in rows if a.display_name], member_ids=members,
                deadline=t.deadline, timezone=mt.timezone, deadline_text=t.deadline_text,
                meeting=f"{mt.title} ({mt.meeting_date})" if mt.title else mt.meeting_date,
                evidence=[(e.segment_id, e.quote) for e in t.evidence], base_url=base_url)
        except TrelloError as e:
            fields = e
        out.append((t.task_id, fields))
    return out


def _approved(s: Session, meeting_id: str) -> list[m.Task]:
    return list(s.execute(select(m.Task).where(m.Task.meeting_id == meeting_id, m.Task.review_status == "approved")
                          .order_by(m.Task.task_id)).scalars())


def _exported(card: TrelloCard | None, fake: bool) -> bool:
    """A card written by the fake client does not count once the real one is configured."""
    return card is not None and card.card_id is not None and (fake or not card.card_id.startswith(FAKE_PREFIX))


def _save(db: Database, meeting_id: str, task_id: str, *, card=None, error: str | None = None,
          members: Sequence[str] = ()) -> bool:
    """One transaction per task, so a stop never loses the id of a card that was created. False: the task is gone.
    `members`: the people the card was created with (they are not added to it again)."""
    with db.session() as s:
        if s.get(m.Task, (meeting_id, task_id)) is None:
            return False
        row = s.get(TrelloCard, (meeting_id, task_id))
        if row is None:
            row = TrelloCard(meeting_id=meeting_id, task_id=task_id)
            s.add(row)
        if card is not None:
            row.card_id, row.url, row.exported_at = card.card_id, card.url, m.now_iso()
        row.error = error
        s.flush()
        for member_id in members:
            if s.get(TrelloCardMember, (meeting_id, task_id, member_id)) is None:
                s.add(TrelloCardMember(meeting_id=meeting_id, task_id=task_id, member_id=member_id))
    return True


def _fill_cards(db: Database, client: TrelloClient, project_id: int, on_board: set[str]) -> None:
    """Put on the cards already in Trello the assignees who are on the board now but were not when the card was sent
    (they linked their account or joined the project later). The only change the app makes to a card after the export
    (D20 is one way: title, deadline and text are never touched). Each person is added to a card once: someone who
    took themselves off stays off. A card Trello refuses (deleted, archived board) is not tried again, and the refusal
    is kept in the card's `error` so the host sees it on the task (the export itself stays done)."""
    if client.fake or not on_board:
        return
    with db.session() as s:
        # One query: approved tasks of the project that have a real card, with each account assignee on the board.
        rows = s.execute(
            select(TrelloCard.meeting_id, TrelloCard.task_id, TrelloCard.card_id, m.User.trello_member_id)
            .join(m.Meeting, m.Meeting.meeting_id == TrelloCard.meeting_id)
            .join(m.Task, (m.Task.meeting_id == TrelloCard.meeting_id) & (m.Task.task_id == TrelloCard.task_id))
            .join(m.TaskAssignee, (m.TaskAssignee.meeting_id == TrelloCard.meeting_id)
                  & (m.TaskAssignee.task_id == TrelloCard.task_id))
            .join(m.User, m.User.user_id == m.TaskAssignee.user_id)
            .where(m.Meeting.project_id == project_id, TrelloCard.card_id.is_not(None),
                   TrelloCard.card_id.not_like(FAKE_PREFIX + "%"), m.Task.review_status == "approved",
                   m.User.trello_member_id.in_(on_board))
            .order_by(TrelloCard.meeting_id, TrelloCard.task_id, m.TaskAssignee.position)).all()
        done = {tuple(r) for r in s.execute(
            select(TrelloCardMember.meeting_id, TrelloCardMember.task_id, TrelloCardMember.member_id)
            .join(m.Meeting, m.Meeting.meeting_id == TrelloCardMember.meeting_id)
            .where(m.Meeting.project_id == project_id))}
        todo = []
        for meeting_id, task_id, card_id, member_id in rows:
            if (meeting_id, task_id, member_id) not in done:
                todo.append((meeting_id, task_id, card_id, member_id))
                done.add((meeting_id, task_id, member_id))
    for meeting_id, task_id, card_id, member_id in todo:
        refused = None
        try:
            client.add_card_member(card_id, member_id)
        except TrelloError as e:
            if e.status not in (400, 403, 404):  # not about this card: stop, the next sync tries again
                raise
            refused = f"an assignee could not be added to the Trello card: {e}"
            log.warning("Trello card %s/%s: member not added: %s", meeting_id, task_id, e)
        with db.session() as s:
            card = s.get(TrelloCard, (meeting_id, task_id))
            if card is not None:
                s.add(TrelloCardMember(meeting_id=meeting_id, task_id=task_id, member_id=member_id))
                if refused:
                    card.error = refused


def _finish(db: Database, meeting_id: str, fake: bool, error: str | None) -> str | None:
    with db.session() as s:
        if s.get(m.Meeting, meeting_id) is None:
            return None
        cards = {c.task_id: c for c in s.execute(
            select(TrelloCard).where(TrelloCard.meeting_id == meeting_id)).scalars()}
        tasks = [t.task_id for t in _approved(s, meeting_id)]
        sent = [cards[t].card_id for t in tasks if _exported(cards.get(t), fake)]
        ok = len(sent)
        if ok < len(tasks) or error:
            state = "partial" if ok else "failed"
        else:  # read from the cards, not from the client: cards sent earlier by the real one stay "done"
            state = "fake" if any(c.startswith(FAKE_PREFIX) for c in sent) else "done"
        _set_state(s, meeting_id, state, error)
    log.info("export of %s: %s (%d of %d tasks)%s", meeting_id, state, ok, len(tasks), f", {error}" if error else "")
    return state


def mark_failed(db: Database, meeting_id: str, error: str) -> None:
    with db.session() as s:
        if s.get(m.Meeting, meeting_id) is not None:
            _set_state(s, meeting_id, "failed", error)


def _set_state(s: Session, meeting_id: str, state: str, error: str | None) -> None:
    row = s.get(TrelloExport, meeting_id)
    if row is None:  # confirmed before this feature, or with TRELLO_MODE=off: exported by hand
        row = TrelloExport(meeting_id=meeting_id)
        s.add(row)
    row.state, row.error = state, error


# ---- command line ----
def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m backend.services.export_trello",
                                 description="Export a confirmed meeting to Trello, or retry the tasks that failed.")
    ap.add_argument("meeting_id")
    a = ap.parse_args(argv)
    cfg = get_settings()
    client = make_client(cfg)
    if client is None:
        print("TRELLO_MODE=off: nothing exported", file=sys.stderr)
        return 1
    upgrade(cfg.db_url)
    db = Database(cfg.db_url)
    with db.session() as s:
        mt = s.get(m.Meeting, a.meeting_id)
        problem = ("no such meeting" if mt is None else
                   "the host has not confirmed this meeting yet" if mt.review_state != "confirmed" else
                   NO_PROJECT if mt.project is None else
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
        row = s.get(TrelloExport, a.meeting_id)
        errors = s.execute(select(TrelloCard.task_id, TrelloCard.error).where(
            TrelloCard.meeting_id == a.meeting_id, TrelloCard.error.is_not(None))).all()
        print(f"{a.meeting_id}: {state}" + (f" ({row.error})" if row is not None and row.error else ""))
    for task_id, error in errors:
        print(f"  {task_id}: {error}")
    if state == "fake":
        print("  fake client: nothing was sent to Trello (set TRELLO_API_KEY, TRELLO_TOKEN and TRELLO_WORKSPACE_ID)")
    return 0 if state in ("done", "fake") else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
