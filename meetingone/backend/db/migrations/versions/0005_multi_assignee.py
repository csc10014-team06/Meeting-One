"""Multi-assignee tasks (D17): a task can have several assignees (accounts and/or guests), each with their own work
status and progress note. The task is done only when every assignee is done. Flags are per (task, flagging user).

task_assignees holds one row per person, in display order (position). A row with neither user_id nor guest_id is an AI
name nobody resolved yet (it blocks confirm); no assignee at all is zero rows (P02). The existing assignee, work status
and progress note of each task move into its row 1; tasks is rebuilt without those columns.

Revision ID: 0005
Revises: 0004
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

NOW = "(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))"
DEADLINE = "GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]'"

TOUCH = """
CREATE TRIGGER tasks_touch AFTER UPDATE ON tasks FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN UPDATE tasks SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
      WHERE meeting_id = NEW.meeting_id AND task_id = NEW.task_id; END;
"""

UP = f"""
CREATE TABLE task_assignees (
    meeting_id        TEXT NOT NULL,
    task_id           TEXT NOT NULL,
    position          INTEGER NOT NULL CHECK (position >= 1),
    user_id           INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    guest_id          INTEGER REFERENCES meeting_guests (guest_id) ON DELETE SET NULL,
    speaker_id        TEXT,
    display_name      TEXT,
    work_status       TEXT CHECK (work_status IS NULL OR work_status IN ('todo', 'in_progress', 'done')),
    work_updated_at   TEXT,
    progress_note     TEXT CHECK (progress_note IS NULL OR length(progress_note) <= 500),
    progress_note_at  TEXT,
    PRIMARY KEY (meeting_id, task_id, position),
    FOREIGN KEY (meeting_id, task_id) REFERENCES tasks (meeting_id, task_id) ON DELETE CASCADE,
    FOREIGN KEY (meeting_id, speaker_id) REFERENCES speakers (meeting_id, speaker_id),
    CHECK (user_id IS NULL OR guest_id IS NULL)
);
CREATE UNIQUE INDEX task_assignees_user_once ON task_assignees (meeting_id, task_id, user_id) WHERE user_id IS NOT NULL;
CREATE UNIQUE INDEX task_assignees_guest_once ON task_assignees (meeting_id, task_id, guest_id) WHERE guest_id IS NOT NULL;
CREATE INDEX task_assignees_my ON task_assignees (user_id, work_status);
CREATE INDEX task_assignees_guest ON task_assignees (guest_id);
CREATE INDEX task_assignees_speaker ON task_assignees (meeting_id, speaker_id);

-- The current assignee (if any) becomes row 1 with the task's work status and note. A guest never wins over an account.
INSERT INTO task_assignees (meeting_id, task_id, position, user_id, guest_id, speaker_id, display_name, work_status,
                            work_updated_at, progress_note, progress_note_at)
SELECT meeting_id, task_id, 1, assignee_user_id, CASE WHEN assignee_user_id IS NULL THEN assignee_guest_id END,
       assignee_speaker_id, assignee_display_name, work_status, work_updated_at, progress_note, progress_note_at
  FROM tasks
 WHERE assignee_user_id IS NOT NULL OR assignee_guest_id IS NOT NULL OR assignee_speaker_id IS NOT NULL
       OR assignee_display_name IS NOT NULL;

-- The old trigger names tasks columns that are about to go: drop it before the rebuild.
DROP TRIGGER speakers_rename;

CREATE TABLE tasks_new (
    meeting_id          TEXT NOT NULL REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    task_id             TEXT NOT NULL,
    title               TEXT NOT NULL CHECK (length(title) > 0),
    deadline            TEXT CHECK (deadline IS NULL OR deadline {DEADLINE}),
    deadline_text       TEXT,
    confidence          REAL CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
    source              TEXT NOT NULL DEFAULT 'ai' CHECK (source IN ('ai', 'manual')),
    review_status       TEXT NOT NULL DEFAULT 'draft' CHECK (review_status IN ('draft', 'approved', 'rejected')),
    reviewed_by         TEXT,
    reviewed_by_user_id INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    reviewed_at         TEXT,
    created_at          TEXT NOT NULL DEFAULT {NOW},
    updated_at          TEXT NOT NULL DEFAULT {NOW},
    PRIMARY KEY (meeting_id, task_id),
    CHECK (review_status = 'draft' OR reviewed_at IS NOT NULL)
);
INSERT INTO tasks_new (meeting_id, task_id, title, deadline, deadline_text, confidence, source, review_status,
                       reviewed_by, reviewed_by_user_id, reviewed_at, created_at, updated_at)
SELECT meeting_id, task_id, title, deadline, deadline_text, confidence, source, review_status, reviewed_by,
       reviewed_by_user_id, reviewed_at, created_at, updated_at
  FROM tasks;
DROP TABLE tasks;
ALTER TABLE tasks_new RENAME TO tasks;
CREATE INDEX tasks_review ON tasks (meeting_id, review_status);
{TOUCH}

-- Several assignees can each flag the same task: one open flag per (task, person).
DROP INDEX task_flags_open;
CREATE UNIQUE INDEX task_flags_open ON task_flags (meeting_id, task_id, by_user_id) WHERE resolved_at IS NULL;

-- Naming a speaker (display_name, account or guest) renames the assignee rows of that speaker_id. A row that would
-- become a person the task already has is dropped first (one row per person and task).
CREATE TRIGGER speakers_rename AFTER UPDATE OF display_name, user_id, guest_id ON speakers FOR EACH ROW
BEGIN
    DELETE FROM task_assignees
     WHERE meeting_id = NEW.meeting_id AND speaker_id = NEW.speaker_id
       AND ((NEW.user_id IS NOT NULL AND EXISTS (
                SELECT 1 FROM task_assignees o
                 WHERE o.meeting_id = task_assignees.meeting_id AND o.task_id = task_assignees.task_id
                   AND o.position <> task_assignees.position AND o.user_id = NEW.user_id))
         OR (NEW.guest_id IS NOT NULL AND EXISTS (
                SELECT 1 FROM task_assignees o
                 WHERE o.meeting_id = task_assignees.meeting_id AND o.task_id = task_assignees.task_id
                   AND o.position <> task_assignees.position AND o.guest_id = NEW.guest_id)));
    UPDATE task_assignees SET display_name = NEW.display_name, user_id = NEW.user_id, guest_id = NEW.guest_id
     WHERE meeting_id = NEW.meeting_id AND speaker_id = NEW.speaker_id;
    UPDATE speakers SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE meeting_id = NEW.meeting_id AND speaker_id = NEW.speaker_id AND updated_at = OLD.updated_at;
END;
"""

# Downgrading keeps only each task's first assignee (lowest position) and, per task, only the oldest open flag (the
# others are closed as 'withdrawn', since 0004 allows one open flag per task).
DOWN = f"""
DROP TRIGGER speakers_rename;

CREATE TABLE tasks_old (
    meeting_id     TEXT NOT NULL REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    task_id        TEXT NOT NULL,
    title          TEXT NOT NULL CHECK (length(title) > 0),
    assignee_speaker_id   TEXT,
    assignee_display_name TEXT,
    deadline       TEXT CHECK (deadline IS NULL OR deadline {DEADLINE}),
    deadline_text  TEXT,
    confidence     REAL CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
    source         TEXT NOT NULL DEFAULT 'ai' CHECK (source IN ('ai', 'manual')),
    review_status  TEXT NOT NULL DEFAULT 'draft' CHECK (review_status IN ('draft', 'approved', 'rejected')),
    reviewed_by    TEXT,
    reviewed_at    TEXT,
    created_at     TEXT NOT NULL DEFAULT {NOW},
    updated_at     TEXT NOT NULL DEFAULT {NOW},
    assignee_user_id INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    work_status    TEXT CHECK (work_status IS NULL OR
                               (work_status IN ('todo', 'in_progress', 'done') AND review_status = 'approved')),
    work_updated_at TEXT,
    reviewed_by_user_id INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    progress_note  TEXT CHECK (progress_note IS NULL OR length(progress_note) <= 500),
    progress_note_at TEXT,
    assignee_guest_id INTEGER REFERENCES meeting_guests (guest_id) ON DELETE SET NULL,
    PRIMARY KEY (meeting_id, task_id),
    FOREIGN KEY (meeting_id, assignee_speaker_id) REFERENCES speakers (meeting_id, speaker_id),
    CHECK (review_status = 'draft' OR reviewed_at IS NOT NULL)
);
INSERT INTO tasks_old (meeting_id, task_id, title, assignee_speaker_id, assignee_display_name, deadline, deadline_text,
                       confidence, source, review_status, reviewed_by, reviewed_at, created_at, updated_at,
                       assignee_user_id, work_status, work_updated_at, reviewed_by_user_id, progress_note,
                       progress_note_at, assignee_guest_id)
SELECT t.meeting_id, t.task_id, t.title, a.speaker_id, a.display_name, t.deadline, t.deadline_text, t.confidence,
       t.source, t.review_status, t.reviewed_by, t.reviewed_at, t.created_at, t.updated_at, a.user_id,
       CASE WHEN t.review_status = 'approved' THEN a.work_status END, a.work_updated_at, t.reviewed_by_user_id,
       a.progress_note, a.progress_note_at, a.guest_id
  FROM tasks t
  LEFT JOIN task_assignees a
    ON a.meeting_id = t.meeting_id AND a.task_id = t.task_id
   AND a.position = (SELECT MIN(position) FROM task_assignees b
                      WHERE b.meeting_id = t.meeting_id AND b.task_id = t.task_id);
DROP TABLE task_assignees;
DROP TABLE tasks;
ALTER TABLE tasks_old RENAME TO tasks;
CREATE INDEX tasks_assignee ON tasks (assignee_display_name, review_status);
CREATE INDEX tasks_review ON tasks (meeting_id, review_status);
CREATE INDEX tasks_my ON tasks (assignee_user_id, work_status);
CREATE INDEX tasks_assignee_guest ON tasks (assignee_guest_id);
{TOUCH}

UPDATE task_flags SET resolved_at = {NOW}, resolution = 'withdrawn'
 WHERE resolved_at IS NULL AND flag_id NOT IN (SELECT MIN(flag_id) FROM task_flags WHERE resolved_at IS NULL
                                                GROUP BY meeting_id, task_id);
DROP INDEX task_flags_open;
CREATE UNIQUE INDEX task_flags_open ON task_flags (meeting_id, task_id) WHERE resolved_at IS NULL;

CREATE TRIGGER speakers_rename AFTER UPDATE OF display_name, user_id, guest_id ON speakers FOR EACH ROW
BEGIN
    UPDATE tasks SET assignee_display_name = NEW.display_name, assignee_user_id = NEW.user_id,
                     assignee_guest_id = NEW.guest_id
     WHERE meeting_id = NEW.meeting_id AND assignee_speaker_id = NEW.speaker_id;
    UPDATE speakers SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE meeting_id = NEW.meeting_id AND speaker_id = NEW.speaker_id AND updated_at = OLD.updated_at;
END;
"""


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, DOWN)
