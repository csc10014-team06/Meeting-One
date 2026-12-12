"""Notion export state (D20, plan 2): one row per confirmed meeting, one row per approved task.

Separate tables on purpose: `tasks` and `meetings` stay as they are, and deleting a meeting or a task removes its rows.
Plan 1 (planned meetings) owns revision 0008. Whoever merges second points down_revision at the other one.

Revision ID: 0009
Revises: 0007
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0009"
down_revision = "0007"
branch_labels = None
depends_on = None

NOW = "(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))"

UP = f"""
CREATE TABLE notion_exports (
    meeting_id TEXT PRIMARY KEY REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    state      TEXT NOT NULL CHECK (state IN ('pending', 'done', 'partial', 'failed', 'fake', 'skipped')),
    error      TEXT,
    created_at TEXT NOT NULL DEFAULT {NOW},
    updated_at TEXT NOT NULL DEFAULT {NOW}
);
CREATE INDEX notion_exports_state ON notion_exports (state);

CREATE TABLE notion_task_pages (
    meeting_id  TEXT NOT NULL,
    task_id     TEXT NOT NULL,
    page_id     TEXT,
    url         TEXT,
    exported_at TEXT,
    error       TEXT,
    PRIMARY KEY (meeting_id, task_id),
    FOREIGN KEY (meeting_id, task_id) REFERENCES tasks (meeting_id, task_id) ON DELETE CASCADE,
    CHECK ((page_id IS NULL) = (exported_at IS NULL))
);
"""

DOWN = """
DROP TABLE IF EXISTS notion_task_pages;
DROP TABLE IF EXISTS notion_exports;
"""


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, DOWN)
