"""Flags resolved in Trello (D20 plan 2): a new flag resolution `resolved`. The host fixes the task in Trello and only
answers the flag here. The old keep/edit/reassign/remove results stay as history. SQLite cannot change a CHECK, so the
table is rebuilt with the same columns, data and indexes.

Revision ID: 0010
Revises: 0009
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

NOW = "(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))"
COLUMNS = ("flag_id, meeting_id, task_id, by_user_id, reason, note, suggested_user_id, created_at, resolved_at, "
           "resolved_by_user_id, resolution, reply")


def rebuild(resolutions: str) -> str:
    return f"""
CREATE TABLE task_flags_new (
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
    resolution          TEXT CHECK (resolution IN ({resolutions})),
    reply               TEXT CHECK (reply IS NULL OR length(reply) <= 500),
    FOREIGN KEY (meeting_id, task_id) REFERENCES tasks (meeting_id, task_id) ON DELETE CASCADE,
    CHECK ((resolved_at IS NULL) = (resolution IS NULL))
);
INSERT INTO task_flags_new ({COLUMNS}) SELECT {COLUMNS} FROM task_flags;
DROP TABLE task_flags;
ALTER TABLE task_flags_new RENAME TO task_flags;
CREATE UNIQUE INDEX task_flags_open ON task_flags (meeting_id, task_id, by_user_id) WHERE resolved_at IS NULL;
CREATE INDEX task_flags_meeting ON task_flags (meeting_id, resolved_at);
"""


OLD = "'kept', 'edited', 'reassigned', 'removed', 'withdrawn'"
UP = rebuild(OLD + ", 'resolved'")
DOWN = "UPDATE task_flags SET resolution = 'kept' WHERE resolution = 'resolved';\n" + rebuild(OLD)


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, DOWN)
