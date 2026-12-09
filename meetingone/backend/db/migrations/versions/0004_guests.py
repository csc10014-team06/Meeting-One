"""Guests (D16): people without an account who took part in a meeting. Only a name: they can be a speaker's name and a
task's assignee, but never sign in, see the meeting or get notifications. A task has at most one assignee (an account
or a guest); no assignee keeps both NULL (P02).

Revision ID: 0004
Revises: 0003
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

NOW = "(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))"

UP = f"""
CREATE TABLE meeting_guests (
    guest_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id        TEXT NOT NULL REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    display_name      TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 60),
    added_by_user_id  INTEGER REFERENCES users (user_id) ON DELETE SET NULL,
    created_at        TEXT NOT NULL DEFAULT {NOW}
);
CREATE INDEX meeting_guests_meeting ON meeting_guests (meeting_id);

ALTER TABLE tasks ADD COLUMN assignee_guest_id INTEGER REFERENCES meeting_guests (guest_id) ON DELETE SET NULL;
ALTER TABLE speakers ADD COLUMN guest_id INTEGER REFERENCES meeting_guests (guest_id) ON DELETE SET NULL;
CREATE INDEX tasks_assignee_guest ON tasks (assignee_guest_id);
CREATE INDEX speakers_guest ON speakers (guest_id);

-- Naming a speaker (display_name, account or guest) renames the tasks assigned to that speaker_id too.
DROP TRIGGER speakers_rename;
CREATE TRIGGER speakers_rename AFTER UPDATE OF display_name, user_id, guest_id ON speakers FOR EACH ROW
BEGIN
    UPDATE tasks SET assignee_display_name = NEW.display_name, assignee_user_id = NEW.user_id,
                     assignee_guest_id = NEW.guest_id
     WHERE meeting_id = NEW.meeting_id AND assignee_speaker_id = NEW.speaker_id;
    UPDATE speakers SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE meeting_id = NEW.meeting_id AND speaker_id = NEW.speaker_id AND updated_at = OLD.updated_at;
END;
"""

# Downgrading drops every guest: tasks and speakers keep the guest's name as plain text (assignee_display_name /
# display_name) but lose the link, so those tasks look unassigned (P02).
DOWN = """
DROP TRIGGER speakers_rename;
CREATE TRIGGER speakers_rename AFTER UPDATE OF display_name, user_id ON speakers FOR EACH ROW
BEGIN
    UPDATE tasks SET assignee_display_name = NEW.display_name, assignee_user_id = NEW.user_id
     WHERE meeting_id = NEW.meeting_id AND assignee_speaker_id = NEW.speaker_id;
    UPDATE speakers SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE meeting_id = NEW.meeting_id AND speaker_id = NEW.speaker_id AND updated_at = OLD.updated_at;
END;
DROP INDEX speakers_guest;
DROP INDEX tasks_assignee_guest;
ALTER TABLE speakers DROP COLUMN guest_id;
ALTER TABLE tasks DROP COLUMN assignee_guest_id;
DROP INDEX meeting_guests_meeting;
DROP TABLE meeting_guests;
"""


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, DOWN)
