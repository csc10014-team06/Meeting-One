"""Projects, task manager and notifications (D15, v2 screens 12-14, 17): projects + members, meetings.project_id,
a progress note on tasks, flags members raise on their tasks (resolved by the host), in-app notifications.

"Flagged" is not a work_status: a task is flagged while it has an open row in task_flags, so withdrawing or resolving
the flag gives the task back its own status. Existing meetings go into one project "General".

Revision ID: 0003
Revises: 0002
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

NOW = "(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))"
DATE = "GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'"

UP = f"""
CREATE TABLE projects (
    project_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    description    TEXT,
    start_date     TEXT CHECK (start_date IS NULL OR start_date {DATE}),
    end_date       TEXT CHECK (end_date IS NULL OR end_date {DATE}),
    owner_user_id  INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    archived       INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    created_at     TEXT NOT NULL DEFAULT {NOW},
    updated_at     TEXT NOT NULL DEFAULT {NOW},
    CHECK (start_date IS NULL OR end_date IS NULL OR start_date <= end_date)
);

CREATE TABLE project_members (
    project_id  INTEGER NOT NULL REFERENCES projects (project_id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    role        TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'member')),
    added_at    TEXT NOT NULL DEFAULT {NOW},
    PRIMARY KEY (project_id, user_id)
);
CREATE INDEX project_members_user ON project_members (user_id);

ALTER TABLE meetings ADD COLUMN project_id INTEGER REFERENCES projects (project_id) ON DELETE SET NULL;
CREATE INDEX meetings_project ON meetings (project_id);

-- A short progress note the assignee writes on the task card ("UI done, API next").
ALTER TABLE tasks ADD COLUMN progress_note TEXT CHECK (progress_note IS NULL OR length(progress_note) <= 500);
ALTER TABLE tasks ADD COLUMN progress_note_at TEXT;

-- A member tells the host a task is wrong. One open flag per task; resolving keeps the row as history.
CREATE TABLE task_flags (
    flag_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id          TEXT NOT NULL,
    task_id             TEXT NOT NULL,
    by_user_id          INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    reason              TEXT NOT NULL CHECK (reason IN ('not_my_task', 'wrong_description', 'wrong_deadline',
                                                         'not_a_task', 'blocked', 'other')),
    note                TEXT CHECK (note IS NULL OR length(note) <= 500),
    suggested_user_id   INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL DEFAULT {NOW},
    resolved_at         TEXT,
    resolved_by_user_id INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    resolution          TEXT CHECK (resolution IN ('kept', 'edited', 'reassigned', 'removed', 'withdrawn')),
    reply               TEXT CHECK (reply IS NULL OR length(reply) <= 500),
    FOREIGN KEY (meeting_id, task_id) REFERENCES tasks (meeting_id, task_id) ON DELETE CASCADE,
    CHECK ((resolved_at IS NULL) = (resolution IS NULL))
);
CREATE UNIQUE INDEX task_flags_open ON task_flags (meeting_id, task_id) WHERE resolved_at IS NULL;
CREATE INDEX task_flags_meeting ON task_flags (meeting_id, resolved_at);

-- In-app notifications (the bell). Text is a kind + JSON params so it shows in Vietnamese or English.
CREATE TABLE notifications (
    notification_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    kind             TEXT NOT NULL,
    params           TEXT NOT NULL DEFAULT '{{}}' CHECK (json_valid(params)),
    href             TEXT,
    created_at       TEXT NOT NULL DEFAULT {NOW},
    read_at          TEXT
);
CREATE INDEX notifications_user ON notifications (user_id, read_at, created_at DESC);

-- Meetings made before projects existed: one project "General" with everyone who took part.
INSERT INTO projects (name, description, owner_user_id)
SELECT 'General', 'Meetings from before projects existed',
       (SELECT host_user_id FROM meetings WHERE host_user_id IS NOT NULL ORDER BY created_at LIMIT 1)
 WHERE EXISTS (SELECT 1 FROM meetings);
INSERT INTO project_members (project_id, user_id, role)
SELECT DISTINCT p.project_id, mp.user_id, CASE WHEN mp.user_id = p.owner_user_id THEN 'owner' ELSE 'member' END
  FROM projects p, meeting_participants mp;
INSERT OR IGNORE INTO project_members (project_id, user_id, role)
SELECT project_id, owner_user_id, 'owner' FROM projects WHERE owner_user_id IS NOT NULL;
UPDATE meetings SET project_id = (SELECT MIN(project_id) FROM projects);
"""


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, """
DROP TABLE notifications;
DROP TABLE task_flags;
DROP INDEX meetings_project;
ALTER TABLE meetings DROP COLUMN project_id;
ALTER TABLE tasks DROP COLUMN progress_note;
ALTER TABLE tasks DROP COLUMN progress_note_at;
DROP TABLE project_members;
DROP TABLE projects;
""")
