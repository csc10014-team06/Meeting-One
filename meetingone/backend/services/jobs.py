"""Background jobs: ONE worker thread inside the API process; the queue state lives in the meetings table.

Two phases (the host names speakers in between, so task extraction knows who said "tui làm phần này"):
    speech: playback copy -> transcribe -> status awaiting_speakers (75 %)
    llm:    extract summary + tasks -> status done (100 %), review_state in_review
A PipelineError marks the meeting failed (failed_stage tells Retry which phase to re-run, with reuse_raw).
At startup, meetings left in a processing status are marked failed ("server restarted").
The Trello export of a confirmed meeting (D20) and the updates of board members run on their own thread, so they never
wait behind a long recording and a slow Trello never holds up a transcription; see export_trello.py."""
from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from pathlib import Path

from sqlalchemy import select

from ai.errors import INTERNAL_ERROR, INVALID_REQUEST, PipelineError

from ..db import models as m
from ..db import repo
from ..db.session import Database
from ..settings import Settings
from . import export_trello, storage
from .notify import notify
from .pipeline_adapter import PipelineAdapter
from .trello import make_client

log = logging.getLogger("meetingone.jobs")
PROCESSING = ("queued", "diarizing", "transcribing", "summarizing")
SPEECH_RANGE, LLM_RANGE = (0, 75), (75, 99)


class JobRunner:
    def __init__(self, db: Database, adapter: PipelineAdapter, settings: Settings):
        self.db, self.adapter, self.settings = db, adapter, settings
        self.pool = ThreadPoolExecutor(max_workers=max(1, settings.job_workers), thread_name_prefix="meetingone-job")
        self.export_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="meetingone-trello")
        self.trello = make_client(settings)  # None: TRELLO_MODE=off
        self._futures: list[Future] = []
        self._lock = threading.Lock()
        export_trello.install(db, self)

    # ---- public ----
    def submit(self, meeting_id: str, stage: str, reuse_raw: bool = False) -> Future:
        fn = self._speech if stage == "speech" else self._llm
        return self._track(self.pool.submit(self._guard, fn, meeting_id, reuse_raw))

    def submit_export(self, meeting_id: str) -> Future:
        """Send the approved tasks of a confirmed meeting to Trello in the background."""
        return self._track(self.export_pool.submit(self._guard, self._export, meeting_id, False))

    def submit_sync(self, project_id: int) -> Future:
        """Update the members of a project's Trello board (same thread as the exports: never at the same time)."""
        return self._track(self.export_pool.submit(self._sync, project_id))

    def _track(self, f: Future) -> Future:
        with self._lock:
            self._futures = [x for x in self._futures if not x.done()] + [f]
        return f

    def wait_idle(self, timeout: float = 30) -> None:
        """Tests: block until every submitted job finished."""
        with self._lock:
            pending = list(self._futures)
        wait(pending, timeout=timeout)

    def recover(self) -> int:
        with self.db.session() as s:
            stale = list(s.execute(select(m.Meeting).where(m.Meeting.status.in_(PROCESSING))).scalars())
            for mt in stale:
                self._set_failed(mt, {"code": "processing_failed", "message": "server restarted during processing",
                                      "details": {"status": mt.status}},
                                 "llm" if mt.status == "summarizing" else "speech")
        if stale:
            log.warning("marked %d interrupted meeting(s) as failed", len(stale))
        self._recover_exports()
        return len(stale)

    def _recover_exports(self) -> None:
        """Exports interrupted by the restart go on: pages that already exist are found again, not created twice."""
        if self.trello is None:
            return
        log.warning("Trello export: %s", "FAKE (nothing is sent)" if self.trello.fake else "REAL")
        if not self.trello.fake and self.settings.signup_open and not self.settings.trello_export_emails:
            log.warning("sign-up is open and TRELLO_EXPORT_EMAILS is empty: anyone can write to the team's Trello")
        with self.db.session() as s:
            waiting = export_trello.pending_meetings(s)
            boards = [] if self.trello.fake else export_trello.board_projects(s)
        for meeting_id in waiting:
            self.submit_export(meeting_id)
        for project_id in boards:  # a member change queued just before the stop is not lost
            self.submit_sync(project_id)

    def shutdown(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.export_pool.shutdown(wait=False, cancel_futures=True)  # still "pending": recover() queues it again

    # ---- internals ----
    def _guard(self, fn, meeting_id: str, reuse_raw: bool) -> None:
        try:
            fn(meeting_id, reuse_raw)
        except Exception:  # never let a job kill the worker thread
            log.exception("job crashed for %s", meeting_id)

    def _progress(self, meeting_id: str, rng: tuple[int, int], default_status: str):
        last = {"t": 0.0, "status": None}

        def cb(status: str, progress: int, stage_progress: int | None, message: str) -> None:
            if status == "done":
                return
            now = time.monotonic()
            if status == last["status"] and now - last["t"] < 1.0:  # one write per second at most
                return
            last.update(t=now, status=status)
            overall = rng[0] + int((rng[1] - rng[0]) * max(0, min(100, progress)) / 100)
            with self.db.session() as s:
                mt = s.get(m.Meeting, meeting_id)
                if mt is None or mt.status == "failed":
                    return
                mt.status = status if status in PROCESSING else default_status
                mt.progress = max(mt.progress, overall)
                mt.stage_progress = stage_progress
                mt.status_message = (message or "")[:300]

        return cb

    def _set_failed(self, mt: m.Meeting, err: dict, stage: str) -> None:
        mt.status = "failed"
        mt.error_code = err.get("code") or INTERNAL_ERROR
        mt.error_message = (err.get("message") or "processing failed")[:1000]
        mt.error_details = json.dumps(err.get("details") or {}, ensure_ascii=False, default=str)
        mt.failed_stage = stage
        mt.finished_at = m.now_iso()
        mt.status_message = None

    def _fail(self, meeting_id: str, err: dict, stage: str, started: str) -> None:
        with self.db.session() as s:
            mt = s.get(m.Meeting, meeting_id)
            if mt is None:
                return
            self._set_failed(mt, err, stage)
            repo.save_run(s, meeting_id, stage, None, started, False, {"error": err})
        log.warning("meeting %s failed in %s: %s", meeting_id, stage, err.get("message"))

    def _start(self, meeting_id: str, status: str, progress: int, message: str) -> m.Meeting | None:
        with self.db.session() as s:
            mt = s.get(m.Meeting, meeting_id)
            if mt is None:
                return None
            mt.status, mt.progress, mt.stage_progress, mt.status_message = status, progress, None, message
            mt.error_code = mt.error_message = mt.error_details = mt.failed_stage = None
            mt.started_at = mt.started_at or m.now_iso()
            mt.finished_at = None
            return mt

    def _speech(self, meeting_id: str, reuse_raw: bool) -> None:
        started = m.now_iso()
        mt = self._start(meeting_id, "diarizing", 0, "preparing audio")
        if mt is None:
            return
        folder = storage.meeting_dir(self.settings.data_dir, meeting_id)
        try:
            original = Path(mt.audio_path)
            playback = Path(mt.playback_path) if mt.playback_path else None
            if playback is None or not playback.exists():
                try:
                    playback = storage.make_playback(original, folder)
                except Exception as e:  # ffmpeg cannot read it: not audio or corrupt
                    raise PipelineError(INVALID_REQUEST, f"cannot read audio: {str(e)[:200]}") from e
            dur = storage.duration_ms(playback)
            with self.db.session() as s:
                row = s.get(m.Meeting, meeting_id)
                row.playback_path = str(playback)
                row.audio_duration_ms = dur or row.audio_duration_ms
                people = repo.pipeline_participants(s, row)
            transcript, report = self.adapter.transcribe(
                original, meeting_id=meeting_id, meeting_date=mt.meeting_date, participants=people,
                workdir=folder / "work", reuse_raw=reuse_raw,
                on_progress=self._progress(meeting_id, SPEECH_RANGE, "transcribing"), duration_ms=dur)
            with self.db.session() as s:
                row = s.get(m.Meeting, meeting_id)
                if row is None:
                    return
                repo.save_transcript(s, row, transcript, report)
                row.status, row.progress, row.stage_progress = "awaiting_speakers", 75, None
                row.review_state, row.status_message = "naming_speakers", "waiting for the host to name speakers"
                notify(s, row.host_user_id, "speakers_waiting", {"meeting_title": row.title or row.meeting_date},
                       f"/meetings/{meeting_id}/speakers")
                repo.save_run(s, meeting_id, "speech", (report.get("params") or {}).get("transcription_model")
                              or self.adapter.name, started, True, report)
        except PipelineError as e:
            self._fail(meeting_id, e.to_dict(), "speech", started)
        except Exception as e:
            log.exception("speech job failed")
            self._fail(meeting_id, {"code": INTERNAL_ERROR, "message": str(e)[:500]}, "speech", started)

    def _llm(self, meeting_id: str, reuse_raw: bool) -> None:
        started = m.now_iso()
        if self._start(meeting_id, "summarizing", 75, "summary + tasks") is None:
            return
        folder = storage.meeting_dir(self.settings.data_dir, meeting_id)
        try:
            with self.db.session() as s:
                row = s.get(m.Meeting, meeting_id)
                row.review_state = None
                transcript = repo.export_transcript(s, row)
                people = repo.pipeline_participants(s, row)
                date = row.meeting_date
            tasks, info = self.adapter.extract(
                transcript, meeting_date=date, participants=people, workdir=folder / "work", reuse_raw=reuse_raw,
                on_progress=self._progress(meeting_id, LLM_RANGE, "summarizing"))
            with self.db.session() as s:
                row = s.get(m.Meeting, meeting_id)
                if row is None:
                    return
                repo.save_tasks(s, row, tasks)
                row.status, row.progress, row.stage_progress = "done", 100, 100
                row.review_state, row.status_message, row.finished_at = "in_review", None, m.now_iso()
                notify(s, row.host_user_id, "review_waiting", {"meeting_title": row.title or row.meeting_date},
                       f"/meetings/{meeting_id}/review")
                repo.save_run(s, meeting_id, "llm", info.get("model"), started, True, info)
        except PipelineError as e:
            self._fail(meeting_id, e.to_dict(), "llm", started)
        except Exception as e:
            log.exception("llm job failed")
            self._fail(meeting_id, {"code": INTERNAL_ERROR, "message": str(e)[:500]}, "llm", started)

    def _export(self, meeting_id: str, _reuse_raw: bool) -> None:
        if self.trello is None:
            return
        try:
            export_trello.export_meeting(self.db, meeting_id, self.trello, self.settings.link_base_url)
        except Exception as e:  # a bug or a database error: say so instead of staying "pending"
            log.exception("Trello export failed for %s", meeting_id)
            try:
                export_trello.mark_failed(self.db, meeting_id, f"internal error ({type(e).__name__})")
            except Exception:  # the database is still failing: the row stays "pending" until recover() at start
                log.exception("Trello export of %s could not be marked failed; it is retried at the next start",
                              meeting_id)

    def _sync(self, project_id: int) -> None:
        if self.trello is None:
            return
        try:
            export_trello.sync_project(self.db, self.trello, project_id)
        except Exception:  # a bug or a database error: the next export of the project updates the members again
            log.exception("Trello board members of project %s not updated", project_id)
