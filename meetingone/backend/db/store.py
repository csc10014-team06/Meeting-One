"""Reference helpers for backend/db/schema.sql (DRAFT): store pipeline results, review tasks, export the API JSON.
Plain sqlite3 (standard library). One connection per thread; the background job and the API may run in parallel."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
_NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"


def connect(path: str | Path = "meetingone.db") -> sqlite3.Connection:
    """Open (and create on first use) the database. Foreign keys must be switched on for every connection."""
    new = str(path) == ":memory:" or not Path(path).exists()
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if new:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn


def create_meeting(conn, meeting_id: str, *, audio_path: str, meeting_date: str, title: str | None = None,
                   audio_file_name: str | None = None, timezone: str = "Asia/Ho_Chi_Minh") -> None:
    with conn:
        conn.execute("INSERT INTO meetings (meeting_id, title, meeting_date, timezone, audio_path, audio_file_name) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (meeting_id, title, meeting_date, timezone, audio_path, audio_file_name))


def set_status(conn, meeting_id: str, status: str, progress: int, stage_progress: int | None = None,
               message: str | None = None, error: dict | None = None) -> None:
    """For the pipeline's on_progress callback (and failures: error = PipelineError.to_dict())."""
    with conn:
        conn.execute(
            f"UPDATE meetings SET status = ?, progress = ?, stage_progress = ?, status_message = ?, "
            f"error_code = ?, error_message = ?, error_details = ?, "
            f"started_at = COALESCE(started_at, CASE WHEN ? NOT IN ('queued') THEN {_NOW} END), "
            f"finished_at = CASE WHEN ? IN ('done', 'failed') THEN {_NOW} ELSE finished_at END WHERE meeting_id = ?",
            (status, progress, stage_progress, message, error and error["code"], error and error["message"],
             error and json.dumps(error.get("details") or {}, ensure_ascii=False), status, status, meeting_id))


def save_result(conn, meeting_id: str, transcript: dict, tasks: dict) -> None:
    """Store ai.pipeline results (transcript 1.0.0 + tasks 2.0.0) in one transaction; every task starts as draft."""
    with conn:
        a = transcript["audio"]
        conn.execute("UPDATE meetings SET audio_duration_ms = ?, language = ?, summary = ? WHERE meeting_id = ?",
                     (a["duration_ms"], a["language"], tasks.get("summary"), meeting_id))
        conn.executemany("INSERT INTO speakers (meeting_id, speaker_id, display_name, named_by) VALUES (?, ?, ?, ?)",
                         [(meeting_id, s["speaker_id"], s["display_name"], "voice_profile" if s["display_name"] else None)
                          for s in transcript["speakers"]])
        conn.executemany("INSERT INTO segments (meeting_id, segment_id, speaker_id, start_ms, end_ms, text) "
                         "VALUES (?, ?, ?, ?, ?, ?)",
                         [(meeting_id, s["segment_id"], s["speaker_id"], s["start_ms"], s["end_ms"], s["text"])
                          for s in transcript["segments"]])
        for t in tasks["tasks"]:
            if not t["evidence"]:
                raise ValueError(f"{t['task_id']} has no evidence (rule 5)")
            conn.execute("INSERT INTO tasks (meeting_id, task_id, title, assignee_speaker_id, assignee_display_name, "
                         "deadline, deadline_text, confidence) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (meeting_id, t["task_id"], t["title"], t["assignee"]["speaker_id"],
                          t["assignee"]["display_name"], t["deadline"], t.get("deadline_text"), t["confidence"]))
            conn.executemany("INSERT INTO task_evidence (meeting_id, task_id, position, segment_id, quote) "
                             "VALUES (?, ?, ?, ?, ?)",
                             [(meeting_id, t["task_id"], i, e["segment_id"], e["quote"])
                              for i, e in enumerate(t["evidence"], 1)])


def save_run(conn, meeting_id: str, step: str, model: str | None, started_at: str, ok: bool, info: dict | None) -> None:
    with conn:
        conn.execute(f"INSERT INTO pipeline_runs (meeting_id, step, model, started_at, finished_at, ok, info) "
                     f"VALUES (?, ?, ?, ?, {_NOW}, ?, ?)",
                     (meeting_id, step, model, started_at, int(ok), json.dumps(info, ensure_ascii=False) if info else None))


def rename_speaker(conn, meeting_id: str, speaker_id: str, display_name: str | None) -> None:
    """PUT /meetings/{id}/speakers/{speaker_id}. A trigger renames the tasks assigned to that speaker too."""
    with conn:
        cur = conn.execute("UPDATE speakers SET display_name = ?, named_by = 'reviewer' WHERE meeting_id = ? AND speaker_id = ?",
                           (display_name, meeting_id, speaker_id))
        if cur.rowcount == 0:
            raise KeyError(f"unknown speaker {speaker_id} in {meeting_id}")


def review_task(conn, meeting_id: str, task_id: str, status: str, reviewed_by: str | None = None, **changes) -> None:
    """PATCH /meetings/{id}/tasks/{task_id}: status draft|approved|rejected + editable fields
    (title, assignee_speaker_id, assignee_display_name, deadline, deadline_text). Evidence/confidence are read-only."""
    allowed = {"title", "assignee_speaker_id", "assignee_display_name", "deadline", "deadline_text"}
    bad = set(changes) - allowed
    if bad:
        raise ValueError(f"not editable: {sorted(bad)}")
    sets = ", ".join(f"{k} = ?" for k in changes)
    with conn:
        cur = conn.execute(
            f"UPDATE tasks SET {sets + ', ' if sets else ''}review_status = ?, reviewed_by = ?, "
            f"reviewed_at = CASE WHEN ? = 'draft' THEN NULL ELSE {_NOW} END WHERE meeting_id = ? AND task_id = ?",
            (*changes.values(), status, reviewed_by, status, meeting_id, task_id))
        if cur.rowcount == 0:
            raise KeyError(f"unknown task {task_id} in {meeting_id}")


def export_transcript(conn, meeting_id: str) -> dict:
    """-> transcript JSON (transcript.schema.json 1.0.0) as currently edited."""
    m = conn.execute("SELECT * FROM meetings WHERE meeting_id = ?", (meeting_id,)).fetchone()
    if m is None:
        raise KeyError(meeting_id)
    return {
        "format_version": "1.0.0", "meeting_id": meeting_id, "meeting_date": m["meeting_date"], "timezone": m["timezone"],
        "audio": {"file_name": m["audio_file_name"], "duration_ms": m["audio_duration_ms"] or 0, "language": m["language"]},
        "speakers": [{"speaker_id": r["speaker_id"], "display_name": r["display_name"]} for r in conn.execute(
            "SELECT speaker_id, display_name FROM speakers WHERE meeting_id = ? ORDER BY speaker_id", (meeting_id,))],
        "segments": [dict(r) for r in conn.execute(
            "SELECT segment_id, speaker_id, start_ms, end_ms, text FROM segments WHERE meeting_id = ? "
            "ORDER BY start_ms, segment_id", (meeting_id,))],
    }


def export_tasks(conn, meeting_id: str, review_status: str | None = None) -> dict:
    """-> tasks JSON (tasks.schema.json 2.0.0) + the review fields of the API contract (status, updated_at)."""
    m = conn.execute("SELECT timezone, summary FROM meetings WHERE meeting_id = ?", (meeting_id,)).fetchone()
    if m is None:
        raise KeyError(meeting_id)
    q = "SELECT * FROM tasks WHERE meeting_id = ?" + (" AND review_status = ?" if review_status else "") + " ORDER BY task_id"
    tasks = []
    for t in conn.execute(q, (meeting_id, review_status) if review_status else (meeting_id,)).fetchall():
        ev = conn.execute("SELECT segment_id, quote FROM task_evidence WHERE meeting_id = ? AND task_id = ? ORDER BY position",
                          (meeting_id, t["task_id"])).fetchall()
        tasks.append({"task_id": t["task_id"], "title": t["title"],
                      "assignee": {"speaker_id": t["assignee_speaker_id"], "display_name": t["assignee_display_name"]},
                      "deadline": t["deadline"], "deadline_text": t["deadline_text"],
                      "evidence": [dict(e) for e in ev], "confidence": t["confidence"],
                      "status": t["review_status"], "updated_at": t["updated_at"]})
    return {"format_version": "2.0.0", "meeting_id": meeting_id, "timezone": m["timezone"], "source": "transcript",
            "summary": m["summary"], "tasks": tasks}
