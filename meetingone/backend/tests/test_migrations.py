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
            "project_members", "task_flags", "notifications", "meeting_guests", "task_assignees", "tasks_touch"} <= t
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
    # 0005: each named assignee became row 1 of task_assignees
    named = [t for t in tk["tasks"] if t["assignee"]["speaker_id"] or t["assignee"]["display_name"]]
    assert c.execute("SELECT count(*), max(position) FROM task_assignees").fetchone() == (len(named), 1)
    # extended trigger: naming a speaker with an account renames + assigns its tasks
    c.execute("INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('a@b.vn','h','A','N.Nhật2')")
    c.execute("UPDATE speakers SET user_id = 1, display_name = 'N.Nhật2' WHERE meeting_id = 'm1' AND speaker_id = 'spk_02'")
    assert c.execute("SELECT DISTINCT user_id, display_name FROM task_assignees "
                     "WHERE speaker_id = 'spk_02'").fetchall() == [(1, "N.Nhật2")]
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
    for i in (1, 2):
        c.execute(f"INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('u{i}@b.vn','h','U','U{i}')")
    c.execute("INSERT INTO task_flags (meeting_id, task_id, by_user_id, reason) VALUES ('m', 'task_001', 1, 'blocked')")
    with pytest.raises(sqlite3.IntegrityError):  # one open flag per task and person (D17)
        c.execute("INSERT INTO task_flags (meeting_id, task_id, by_user_id, reason) VALUES ('m', 'task_001', 1, 'other')")
    c.execute("INSERT INTO task_flags (meeting_id, task_id, by_user_id, reason) VALUES ('m', 'task_001', 2, 'other')")
    c.execute("DELETE FROM task_flags WHERE by_user_id = 2")
    with pytest.raises(sqlite3.IntegrityError):  # resolved needs a resolution
        c.execute("UPDATE task_flags SET resolved_at = 'x'")
    c.execute("UPDATE task_flags SET resolved_at = 'x', resolution = 'kept'")
    c.execute("INSERT INTO task_flags (meeting_id, task_id, by_user_id, reason) VALUES ('m', 'task_001', 1, 'other')")  # history kept
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO task_flags (meeting_id, task_id, reason) VALUES ('m', 'task_001', 'bad reason')")
    c.execute("DELETE FROM tasks")
    assert c.execute("SELECT count(*) FROM task_flags").fetchone()[0] == 0


def test_guests_0004(tmp_path):
    """0004 (D16): guests per meeting; naming a speaker as a guest assigns that speaker's tasks to the guest."""
    db = tmp_path / "g.db"
    url = f"sqlite:///{db.as_posix()}"
    command.upgrade(_cfg(url), "0004")
    c = sqlite3.connect(db)
    idx = "SELECT name FROM sqlite_master WHERE type = 'index' AND name IN ('tasks_assignee_guest', 'speakers_guest')"
    assert {r[0] for r in c.execute(idx)} == {"tasks_assignee_guest", "speakers_guest"}
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("INSERT INTO meetings (meeting_id, meeting_date, audio_path) VALUES ('m', '2026-11-16', 'a')")
    c.execute("INSERT INTO meeting_guests (meeting_id, display_name) VALUES ('m', 'Cô Hoa')")
    with pytest.raises(sqlite3.IntegrityError):  # 1..60 characters
        c.execute("INSERT INTO meeting_guests (meeting_id, display_name) VALUES ('m', '')")
    c.execute("INSERT INTO speakers (meeting_id, speaker_id) VALUES ('m', 'spk_01')")
    c.execute("INSERT INTO tasks (meeting_id, task_id, title, assignee_speaker_id) VALUES ('m', 'task_001', 'X', 'spk_01')")
    c.execute("UPDATE speakers SET guest_id = 1, display_name = 'Cô Hoa' WHERE speaker_id = 'spk_01'")
    assert c.execute("SELECT assignee_guest_id, assignee_user_id, assignee_display_name FROM tasks").fetchone() == \
        (1, None, "Cô Hoa")
    c.execute("DELETE FROM meeting_guests")  # ON DELETE SET NULL
    assert c.execute("SELECT assignee_guest_id FROM tasks").fetchone() == (None,)
    assert c.execute("SELECT guest_id FROM speakers").fetchone() == (None,)
    c.execute("DELETE FROM meetings")  # cascade
    c.commit()
    c.close()
    command.downgrade(_cfg(url), "0003")
    t = _tables(db)
    assert "meeting_guests" not in t and "speakers_rename" in t
    c = sqlite3.connect(db)
    assert "guest_id" not in {r[1] for r in c.execute("PRAGMA table_info(speakers)")}
    assert list(c.execute(idx)) == []
    c.close()
    command.upgrade(_cfg(url), "head")
    assert "meeting_guests" in _tables(db)


def _db_at_0004_with_tasks(tmp_path):
    """A 0004 database: users An (1), Vy (2); guest Cô Hoa (1); speakers spk_01 (An), spk_02 (unnamed); tasks:
    t1 An in_progress + note, t2 guest done, t3 AI name only, t4 nobody, t5 speaker spk_02 only, t6 draft An."""
    db = tmp_path / "m.db"
    url = f"sqlite:///{db.as_posix()}"
    command.upgrade(_cfg(url), "0004")
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys = ON")
    for i, n in ((1, "An"), (2, "Vy")):
        c.execute(f"INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('{n}@b.vn','h','{n}','{n}')")
    c.execute("INSERT INTO meetings (meeting_id, meeting_date, audio_path, status, progress, review_state, confirmed_at) "
              "VALUES ('m', '2026-11-16', 'a', 'done', 100, 'confirmed', 'x')")
    c.execute("INSERT INTO meeting_guests (meeting_id, display_name) VALUES ('m', 'Cô Hoa')")
    c.execute("INSERT INTO speakers (meeting_id, speaker_id, display_name, user_id) VALUES ('m', 'spk_01', 'An', 1)")
    c.execute("INSERT INTO speakers (meeting_id, speaker_id) VALUES ('m', 'spk_02')")
    ok = "review_status, reviewed_at) VALUES"
    c.execute(f"INSERT INTO tasks (meeting_id, task_id, title, assignee_speaker_id, assignee_display_name, "
              f"assignee_user_id, work_status, work_updated_at, progress_note, progress_note_at, {ok} "
              f"('m', 't1', 'A', 'spk_01', 'An', 1, 'in_progress', 'w', 'half', 'n', 'approved', 'r')")
    c.execute(f"INSERT INTO tasks (meeting_id, task_id, title, assignee_display_name, assignee_guest_id, work_status, "
              f"{ok} ('m', 't2', 'B', 'Cô Hoa', 1, 'done', 'approved', 'r')")
    c.execute("INSERT INTO tasks (meeting_id, task_id, title, assignee_display_name) VALUES ('m', 't3', 'C', 'Ai đó')")
    c.execute("INSERT INTO tasks (meeting_id, task_id, title) VALUES ('m', 't4', 'D')")
    c.execute("INSERT INTO tasks (meeting_id, task_id, title, assignee_speaker_id) VALUES ('m', 't5', 'E', 'spk_02')")
    c.execute("INSERT INTO tasks (meeting_id, task_id, title, assignee_user_id) VALUES ('m', 't6', 'F', 1)")
    c.execute("INSERT INTO task_flags (meeting_id, task_id, by_user_id, reason) VALUES ('m', 't1', 1, 'blocked')")
    c.commit()
    c.close()
    return db, url


def test_multi_assignee_0005(tmp_path):
    """0005 (D17): assignee + work status + note move into task_assignees row 1; constraints; trigger; down and up."""
    db, url = _db_at_0004_with_tasks(tmp_path)
    command.upgrade(_cfg(url), "head")
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys = ON")
    cols = {r[1] for r in c.execute("PRAGMA table_info(tasks)")}
    assert not cols & {"assignee_speaker_id", "assignee_display_name", "assignee_user_id", "assignee_guest_id",
                       "work_status", "work_updated_at", "progress_note", "progress_note_at"}
    rows = c.execute("SELECT task_id, position, user_id, guest_id, speaker_id, display_name, work_status, "
                     "work_updated_at, progress_note, progress_note_at FROM task_assignees ORDER BY task_id").fetchall()
    assert rows == [("t1", 1, 1, None, "spk_01", "An", "in_progress", "w", "half", "n"),
                    ("t2", 1, None, 1, None, "Cô Hoa", "done", None, None, None),
                    ("t3", 1, None, None, None, "Ai đó", None, None, None, None),
                    ("t5", 1, None, None, "spk_02", None, None, None, None, None),
                    ("t6", 1, 1, None, None, None, None, None, None, None)]
    assert c.execute("SELECT count(*) FROM tasks").fetchone()[0] == 6
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    assert c.execute("SELECT count(*) FROM task_flags").fetchone()[0] == 1

    # XOR: never an account and a guest on the same row; one row per person and task
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO task_assignees (meeting_id, task_id, position, user_id, guest_id) VALUES ('m','t4',1,1,1)")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO task_assignees (meeting_id, task_id, position, user_id) VALUES ('m','t1',2,1)")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO task_assignees (meeting_id, task_id, position, guest_id) VALUES ('m','t2',2,1)")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO task_assignees (meeting_id, task_id, position, work_status) VALUES ('m','t4',1,'late')")
    c.execute("INSERT INTO task_assignees (meeting_id, task_id, position, user_id, work_status) "
              "VALUES ('m','t1',2,2,'done')")  # a second person on t1
    c.execute("INSERT INTO task_flags (meeting_id, task_id, by_user_id, reason) VALUES ('m', 't1', 2, 'other')")

    # trigger: naming spk_02 as Vy assigns t5 to her; naming spk_01 as Vy drops t1's row 1 (Vy is already on t1)
    c.execute("UPDATE speakers SET user_id = 2, display_name = 'Vy' WHERE speaker_id = 'spk_02'")
    assert c.execute("SELECT user_id, display_name FROM task_assignees WHERE task_id = 't5'").fetchall() == [(2, "Vy")]
    c.execute("UPDATE speakers SET user_id = 2, display_name = 'Vy' WHERE speaker_id = 'spk_01'")
    assert c.execute("SELECT position, user_id FROM task_assignees WHERE task_id = 't1'").fetchall() == [(2, 2)]
    c.execute("UPDATE speakers SET user_id = NULL, guest_id = 1, display_name = 'Cô Hoa' WHERE speaker_id = 'spk_02'")
    assert c.execute("SELECT user_id, guest_id FROM task_assignees WHERE task_id = 't5'").fetchall() == [(None, 1)]
    # cascade: deleting a task deletes its rows; deleting a user leaves an unresolved row
    c.execute("DELETE FROM tasks WHERE task_id = 't6'")
    assert c.execute("SELECT count(*) FROM task_assignees WHERE task_id = 't6'").fetchone()[0] == 0
    c.commit()
    c.close()

    command.downgrade(_cfg(url), "0004")
    c = sqlite3.connect(db)
    assert "task_assignees" not in _tables(db)
    got = dict((r[0], r[1:]) for r in c.execute(
        "SELECT task_id, assignee_user_id, assignee_guest_id, assignee_display_name, work_status, progress_note "
        "FROM tasks ORDER BY task_id"))
    assert got["t1"] == (2, None, None, "done", None)  # the first remaining row (position 2)
    assert got["t2"] == (None, 1, "Cô Hoa", "done", None) and got["t4"] == (None, None, None, None, None)
    assert c.execute("SELECT count(*) FROM task_flags WHERE resolved_at IS NULL").fetchone()[0] == 1  # one per task
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    c.close()
    command.upgrade(_cfg(url), "head")
    c = sqlite3.connect(db)
    assert c.execute("SELECT task_id, user_id FROM task_assignees WHERE task_id = 't1'").fetchall() == [("t1", 2)]
    c.close()


def test_meeting_plans_0008(tmp_path):
    """0008 (D20): meeting_plans, meeting_plan_attendees, email_outbox; constraints, cascades, down and up."""
    db = tmp_path / "p.db"
    url = f"sqlite:///{db.as_posix()}"
    command.upgrade(_cfg(url), "head")
    c = sqlite3.connect(db)
    t = _tables(db)
    assert {"meeting_plans", "meeting_plan_attendees", "email_outbox"} <= t
    idx = "SELECT name FROM sqlite_master WHERE type = 'index' AND name IN " \
          "('meeting_plans_starts', 'meeting_plan_attendees_user', 'email_outbox_plan')"
    assert {r[0] for r in c.execute(idx)} == {"meeting_plans_starts", "meeting_plan_attendees_user", "email_outbox_plan"}

    c.execute("PRAGMA foreign_keys = ON")
    cols = {r[1] for r in c.execute("PRAGMA table_info(meeting_plans)")}
    assert {"meet_state", "meet_error", "meeting_id"} <= cols
    assert "kind" in {r[1] for r in c.execute("PRAGMA table_info(email_outbox)")}

    c.execute("INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('a@b.vn','h','A','An')")
    c.execute("INSERT INTO projects (name, owner_user_id) VALUES ('Proj', 1)")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO meeting_plans (title, starts_at, ends_at, status) VALUES ('X','2028-01-01T10:00','2028-01-01T11:00','bad')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO meeting_plans (title, starts_at, ends_at, meet_state) VALUES ('X','2028-01-01T10:00','2028-01-01T11:00','bad')")
    c.execute(
        "INSERT INTO meeting_plans (title, project_id, organizer_user_id, starts_at, ends_at) "
        "VALUES ('Họp tuần', 1, 1, '2028-01-01T10:00', '2028-01-01T11:00')"
    )
    assert c.execute("SELECT meet_state, meet_error, meeting_id FROM meeting_plans WHERE plan_id = 1").fetchone() == ("none", None, None)
    c.execute("INSERT INTO meetings (meeting_id, meeting_date, audio_path) VALUES ('mtg_1', '2028-01-01', 'a.wav')")
    c.execute("UPDATE meeting_plans SET meeting_id = 'mtg_1' WHERE plan_id = 1")
    c.execute("DELETE FROM meetings WHERE meeting_id = 'mtg_1'")
    assert c.execute("SELECT meeting_id FROM meeting_plans WHERE plan_id = 1").fetchone() == (None,)
    c.execute("INSERT INTO meeting_plan_attendees (plan_id, user_id) VALUES (1, 1)")
    c.execute(
        "INSERT INTO email_outbox (user_id, plan_id, kind, subject, body_text, body_html, created_at, next_try_at) "
        "VALUES (1, 1, 'invite', 'S', 'T', 'H', '2028-01-01T00:00:00.000Z', '2028-01-01T00:00:00.000Z')"
    )
    c.execute("DELETE FROM projects WHERE project_id = 1")
    assert c.execute("SELECT project_id FROM meeting_plans WHERE plan_id = 1").fetchone() == (None,)
    c.execute("DELETE FROM meeting_plans WHERE plan_id = 1")
    assert c.execute("SELECT count(*) FROM meeting_plan_attendees").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM email_outbox").fetchone()[0] == 0
    c.commit()
    c.close()

    command.downgrade(_cfg(url), "0007")
    t = _tables(db)
    assert not ({"meeting_plans", "meeting_plan_attendees", "email_outbox"} & t)
    c = sqlite3.connect(db)
    assert list(c.execute(idx)) == []
    c.close()

    command.upgrade(_cfg(url), "head")
    assert {"meeting_plans", "meeting_plan_attendees", "email_outbox"} <= _tables(db)
