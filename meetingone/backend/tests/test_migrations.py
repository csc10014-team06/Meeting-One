"""Alembic migrations: from empty, and upgrading a database made with the draft schema.sql (data kept)."""
import json
import sqlite3

import pytest
from alembic import command
from alembic.config import Config

from backend.db import store
from backend.db.session import MIGRATIONS, upgrade
from backend.db.migrations import sqlutil
from backend.settings import ROOT


def _cfg(url):
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def _tables(path):
    c = sqlite3.connect(path)
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'trigger')")}


def test_upgrade_from_empty(tmp_path):
    db = tmp_path / "a.db"
    upgrade(f"sqlite:///{db.as_posix()}")
    t = _tables(db)
    assert {"users", "user_nicknames", "sessions", "voice_samples", "meeting_participants", "meetings", "speakers",
            "segments", "tasks", "task_evidence", "pipeline_runs", "speakers_rename", "meetings_touch", "projects",
            "project_members", "task_flags", "notifications"} <= t
    upgrade(f"sqlite:///{db.as_posix()}")  # idempotent


def test_upgrade_keeps_a_draft_database(tmp_path):
    db = tmp_path / "draft.db"
    conn = store.connect(db)
    tr = json.loads((ROOT / "data/samples/meetingone_demo_001.transcript.json").read_text(encoding="utf-8"))
    tk = json.loads((ROOT / "data/samples/meetingone_demo_001.tasks.json").read_text(encoding="utf-8"))
    store.create_meeting(conn, "m1", audio_path="x.wav", meeting_date=tr["meeting_date"])
    store.save_result(conn, "m1", tr, tk)
    store.set_status(conn, "m1", "done", 100)
    conn.close()
    url = f"sqlite:///{db.as_posix()}"
    command.stamp(_cfg(url), "0001")
    command.upgrade(_cfg(url), "head")
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys = ON")
    assert c.execute("SELECT status, review_state FROM meetings").fetchone() == ("done", "in_review")
    assert c.execute("SELECT count(*) FROM tasks").fetchone()[0] == len(tk["tasks"])
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    # extended trigger: naming a speaker with an account renames + assigns its tasks
    c.execute("INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('a@b.vn','h','A','N.Nhật2')")
    c.execute("UPDATE speakers SET user_id = 1, display_name = 'N.Nhật2' WHERE meeting_id = 'm1' AND speaker_id = 'spk_02'")
    assert c.execute("SELECT DISTINCT assignee_user_id, assignee_display_name FROM tasks "
                     "WHERE assignee_speaker_id = 'spk_02'").fetchall() == [(1, "N.Nhật2")]
    # 0003: the old meeting went into the project "General"
    assert c.execute("SELECT p.name FROM meetings m JOIN projects p USING (project_id)").fetchall() == [("General",)]


def test_constraints(tmp_path):
    db = tmp_path / "c.db"
    upgrade(f"sqlite:///{db.as_posix()}")
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('a@b.vn','h','A','An')")
    with pytest.raises(sqlite3.IntegrityError):  # email unique, case-insensitive
        c.execute("INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('A@B.VN','h','B','Bo')")
    with pytest.raises(sqlite3.IntegrityError):  # display_name unique
        c.execute("INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('c@b.vn','h','B','an')")
    c.execute("INSERT INTO voice_samples (user_id, file_path, duration_ms, consent_at) VALUES (1, 'a.wav', 30000, 'x')")
    with pytest.raises(sqlite3.IntegrityError):  # one active sample per user
        c.execute("INSERT INTO voice_samples (user_id, file_path, duration_ms, consent_at) VALUES (1, 'b.wav', 30000, 'x')")
    c.execute("INSERT INTO meetings (meeting_id, meeting_date, audio_path, status) VALUES ('m', '2026-11-16', 'a', 'awaiting_speakers')")
    with pytest.raises(sqlite3.IntegrityError):  # confirmed needs confirmed_at
        c.execute("UPDATE meetings SET review_state = 'confirmed' WHERE meeting_id = 'm'")


def test_statement_splitter_keeps_triggers_whole():
    s = sqlutil.statements("PRAGMA x = 1;\n-- c\nCREATE TABLE a (b);\nCREATE TRIGGER t AFTER INSERT ON a BEGIN\n"
                           "  UPDATE a SET b = 1; UPDATE a SET b = 2;\nEND;\n")
    assert len(s) == 2 and s[1].startswith("CREATE TRIGGER") and s[1].endswith("END;")


def test_flag_constraints(tmp_path):
    db = tmp_path / "f.db"
    upgrade(f"sqlite:///{db.as_posix()}")
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys = ON")
    assert c.execute("SELECT count(*) FROM projects").fetchone()[0] == 0  # empty database: no "General" project
    c.execute("INSERT INTO meetings (meeting_id, meeting_date, audio_path) VALUES ('m', '2026-11-16', 'a')")
    c.execute("INSERT INTO tasks (meeting_id, task_id, title) VALUES ('m', 'task_001', 'Viết báo cáo')")
    c.execute("INSERT INTO task_flags (meeting_id, task_id, reason) VALUES ('m', 'task_001', 'blocked')")
    with pytest.raises(sqlite3.IntegrityError):  # one open flag per task
        c.execute("INSERT INTO task_flags (meeting_id, task_id, reason) VALUES ('m', 'task_001', 'other')")
    with pytest.raises(sqlite3.IntegrityError):  # resolved needs a resolution
        c.execute("UPDATE task_flags SET resolved_at = 'x'")
    c.execute("UPDATE task_flags SET resolved_at = 'x', resolution = 'kept'")
    c.execute("INSERT INTO task_flags (meeting_id, task_id, reason) VALUES ('m', 'task_001', 'other')")  # history kept
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO task_flags (meeting_id, task_id, reason) VALUES ('m', 'task_001', 'bad reason')")
    c.execute("DELETE FROM tasks")
    assert c.execute("SELECT count(*) FROM task_flags").fetchone()[0] == 0
