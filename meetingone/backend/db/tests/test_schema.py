"""Offline tests of backend/db/schema.sql + store.py with the agreed sample meetings (no network)."""
import json
import sqlite3
from pathlib import Path

import jsonschema
import pytest

from backend.db import store

ROOT = Path(__file__).resolve().parents[3]  # meetingone/
SCHEMAS = ROOT / "docs" / "schemas"


def load(name):
    return json.loads((ROOT / "data" / "samples" / name).read_text(encoding="utf-8"))


@pytest.fixture
def db():
    conn = store.connect(":memory:")
    tr, tk = load("meetingone_demo_001.transcript.json"), load("meetingone_demo_001.tasks.json")
    store.create_meeting(conn, "meetingone_demo_001", audio_path="/private/uploads/demo_001.wav",
                         meeting_date=tr["meeting_date"], title="Họp tuần 1", audio_file_name=tr["audio"]["file_name"])
    store.save_result(conn, "meetingone_demo_001", tr, tk)
    return conn, tr, tk


def test_round_trip_matches_the_json_schemas(db):
    conn, tr, tk = db
    out_tr = store.export_transcript(conn, "meetingone_demo_001")
    jsonschema.validate(out_tr, json.loads((SCHEMAS / "transcript.schema.json").read_text(encoding="utf-8")))
    assert out_tr["segments"] == tr["segments"] and out_tr["speakers"] == tr["speakers"]
    out_tk = store.export_tasks(conn, "meetingone_demo_001")
    jsonschema.validate(out_tk, json.loads((SCHEMAS / "tasks.schema.json").read_text(encoding="utf-8")))
    strip = lambda t: {k: v for k, v in t.items() if k not in ("status", "updated_at")}
    assert [strip(t) for t in out_tk["tasks"]] == tk["tasks"]
    assert {t["status"] for t in out_tk["tasks"]} == {"draft"}  # rule 1: AI tasks start as drafts


def test_status_progress_and_failure(db):
    conn, _, _ = db
    store.set_status(conn, "meetingone_demo_001", "transcribing", 45, 30, "turn 40/145")
    m = conn.execute("SELECT * FROM meetings").fetchone()
    assert (m["status"], m["progress"], m["started_at"] is not None, m["finished_at"]) == ("transcribing", 45, True, None)
    store.set_status(conn, "meetingone_demo_001", "failed", 45,
                     error={"code": "asr_failed", "message": "HTTP 500", "details": {"x": 1}})
    m = conn.execute("SELECT * FROM meetings").fetchone()
    assert m["error_code"] == "asr_failed" and json.loads(m["error_details"]) == {"x": 1} and m["finished_at"]
    with pytest.raises(sqlite3.IntegrityError):  # failed without an error code is impossible
        conn.execute("UPDATE meetings SET status = 'failed', error_code = NULL")
    with pytest.raises(sqlite3.IntegrityError):  # unknown status
        conn.execute("UPDATE meetings SET status = 'thinking'")
    with pytest.raises(sqlite3.IntegrityError):  # done must be 100 %
        conn.execute("UPDATE meetings SET status = 'done', progress = 80, error_code = NULL")


def test_rename_speaker_propagates_to_tasks(db):
    conn, _, _ = db
    store.rename_speaker(conn, "meetingone_demo_001", "spk_02", "Nhật X")
    t = store.export_tasks(conn, "meetingone_demo_001")["tasks"]
    assert [x["assignee"]["display_name"] for x in t if x["assignee"]["speaker_id"] == "spk_02"] == ["Nhật X"]
    assert store.export_transcript(conn, "meetingone_demo_001")["speakers"][1]["display_name"] == "Nhật X"
    with pytest.raises(KeyError):
        store.rename_speaker(conn, "meetingone_demo_001", "spk_99", "X")


def test_review_task(db):
    conn, _, _ = db
    store.review_task(conn, "meetingone_demo_001", "task_0001", "approved", reviewed_by="Long", deadline="2026-10-26T21:00")
    t = store.export_tasks(conn, "meetingone_demo_001", review_status="approved")["tasks"]
    assert [(x["task_id"], x["deadline"]) for x in t] == [("task_0001", "2026-10-26T21:00")]
    with pytest.raises(ValueError):  # evidence/confidence are read-only
        store.review_task(conn, "meetingone_demo_001", "task_0001", "approved", confidence=1.0)
    with pytest.raises(sqlite3.IntegrityError):  # deadline must have a time of day
        store.review_task(conn, "meetingone_demo_001", "task_0002", "approved", deadline="2026-10-25")
    with pytest.raises(sqlite3.IntegrityError):  # approved/rejected needs reviewed_at
        conn.execute("UPDATE tasks SET review_status = 'rejected', reviewed_at = NULL WHERE task_id = 'task_0003'")


def test_evidence_rules(db):
    conn, _, _ = db
    with pytest.raises(sqlite3.IntegrityError):  # rule 4: a segment used as evidence cannot disappear
        with conn:
            conn.execute("DELETE FROM segments WHERE segment_id = 'seg_0002'")
    with pytest.raises(sqlite3.IntegrityError):  # evidence must point to an existing segment
        with conn:
            conn.execute("INSERT INTO task_evidence VALUES ('meetingone_demo_001', 'task_0001', 9, 'seg_9999', 'x')")
    tk = {"tasks": [{"task_id": "task_9", "title": "x", "assignee": {"speaker_id": None, "display_name": None},
                     "deadline": None, "deadline_text": None, "evidence": [], "confidence": None}]}
    conn2 = store.connect(":memory:")
    store.create_meeting(conn2, "m", audio_path="/a.wav", meeting_date="2026-11-09")
    tr = load("meetingone_demo_001.transcript.json")
    with pytest.raises(ValueError, match="rule 5"):
        store.save_result(conn2, "m", tr, tk)
    assert conn2.execute("SELECT count(*) FROM segments").fetchone()[0] == 0  # whole save rolled back


def test_segment_edit_keeps_ai_original(db):
    conn, tr, _ = db
    with conn:
        conn.execute("UPDATE segments SET text = 'sửa lại' WHERE segment_id = 'seg_0001'")
        conn.execute("UPDATE segments SET text = 'sửa lần hai' WHERE segment_id = 'seg_0001'")
    r = conn.execute("SELECT text, original_text, edited_at FROM segments WHERE segment_id = 'seg_0001'").fetchone()
    assert r["text"] == "sửa lần hai" and r["original_text"] == tr["segments"][0]["text"] and r["edited_at"]


def test_delete_meeting_cascades(db):
    conn, _, _ = db
    store.save_run(conn, "meetingone_demo_001", "llm", "gemini-4-hydrogen", "2026-11-15T04:00:00Z", True, {"issues": []})
    with conn:
        conn.execute("DELETE FROM meetings WHERE meeting_id = 'meetingone_demo_001'")
    for table in ("speakers", "segments", "tasks", "task_evidence", "pipeline_runs"):
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table


def test_bad_values_rejected():
    conn = store.connect(":memory:")
    for sql in ["INSERT INTO meetings (meeting_id, meeting_date, audio_path) VALUES ('a/../b', '2026-11-09', 'x')",
                "INSERT INTO meetings (meeting_id, meeting_date, audio_path) VALUES ('ok', '09/11/2026', 'x')"]:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)


def test_file_database_and_updated_at(tmp_path):
    p = tmp_path / "meetingone.db"
    c1 = store.connect(p)
    store.create_meeting(c1, "m1", audio_path="/a.wav", meeting_date="2026-11-09")
    c1.close()
    c2 = store.connect(p)  # existing file: schema not re-created
    before = c2.execute("SELECT updated_at FROM meetings").fetchone()[0]
    store.set_status(c2, "m1", "diarizing", 5)
    after = c2.execute("SELECT updated_at FROM meetings").fetchone()[0]
    assert after >= before and c2.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
