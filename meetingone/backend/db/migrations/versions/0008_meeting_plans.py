"""Planned meetings (D20) and generic e-mail outbox queue.

Revision ID: 0008
Revises: 0007
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

NOW = "(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))"

UP = f"""
CREATE TABLE meeting_plans (
    plan_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title              TEXT NOT NULL,
    agenda             TEXT,
    project_id         INTEGER REFERENCES projects (project_id) ON DELETE SET NULL,
    organizer_user_id  INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    starts_at          TEXT NOT NULL,
    ends_at            TEXT NOT NULL,
    status             TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'cancelled')),
    meet_url           TEXT,
    meet_state         TEXT NOT NULL DEFAULT 'none' CHECK (meet_state IN ('none', 'created', 'manual', 'failed')),
    meet_error         TEXT,
    meeting_id         TEXT REFERENCES meetings (meeting_id) ON DELETE SET NULL,
    created_at         TEXT NOT NULL DEFAULT {NOW},
    updated_at         TEXT NOT NULL DEFAULT {NOW}
);
CREATE INDEX meeting_plans_starts ON meeting_plans (starts_at);

CREATE TABLE meeting_plan_attendees (
    plan_id  INTEGER NOT NULL REFERENCES meeting_plans (plan_id) ON DELETE CASCADE,
    user_id  INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    PRIMARY KEY (plan_id, user_id)
);
CREATE INDEX meeting_plan_attendees_user ON meeting_plan_attendees (user_id);

CREATE TABLE email_outbox (
    email_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    plan_id      INTEGER REFERENCES meeting_plans (plan_id) ON DELETE CASCADE,
    kind         TEXT NOT NULL,
    subject      TEXT NOT NULL,
    body_text    TEXT NOT NULL,
    body_html    TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT {NOW},
    next_try_at  TEXT NOT NULL,
    expires_at   TEXT,
    attempts     INTEGER NOT NULL DEFAULT 0,
    sent_at      TEXT,
    last_error   TEXT
);
CREATE INDEX email_outbox_plan ON email_outbox (plan_id);
"""

DOWN = """
DROP INDEX IF EXISTS email_outbox_plan;
DROP TABLE IF EXISTS email_outbox;
DROP INDEX IF EXISTS meeting_plan_attendees_user;
DROP TABLE IF EXISTS meeting_plan_attendees;
DROP INDEX IF EXISTS meeting_plans_starts;
DROP TABLE IF EXISTS meeting_plans;
"""


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, DOWN)
