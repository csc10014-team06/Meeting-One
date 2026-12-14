"""Trello export (D20 plan 2, Trello instead of Notion): one board per project, one card per approved task, and each
person's linked Trello account.

- trello_exports: the export of one confirmed meeting (state + error).
- trello_cards: the card of one approved task (card_id + url once exported, else `error`).
- trello_boards: the board of one project, with the list new cards go to ("Cần làm").
- trello_board_members: the members the app itself added to a board, so it removes only those (never someone the team
  added by hand).
- trello_card_members: the members the app put on a card (at the export, or later when they linked their account), so
  it adds each person to a card once and never again after someone took them off by hand.
- users.trello_username / trello_member_id: the account a person linked in their profile; one app account per Trello
  account.
- trello_install: one random id for this server's database. Boards are found again by "<install id>/<project id>", so
  two servers that share a token (a laptop and the shared host) never take each other's boards.
Separate tables, so `tasks`, `meetings` and `projects` stay as they are; deleting a meeting, task or project removes
its rows. Plan 1 (planned meetings) owns revision 0008. Whoever merges second points down_revision at the other one.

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
CREATE TABLE trello_exports (
    meeting_id TEXT PRIMARY KEY REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    state      TEXT NOT NULL CHECK (state IN ('pending', 'done', 'partial', 'failed', 'fake', 'skipped')),
    error      TEXT,
    created_at TEXT NOT NULL DEFAULT {NOW},
    updated_at TEXT NOT NULL DEFAULT {NOW}
);
CREATE INDEX trello_exports_state ON trello_exports (state);

CREATE TABLE trello_cards (
    meeting_id  TEXT NOT NULL,
    task_id     TEXT NOT NULL,
    card_id     TEXT,
    url         TEXT,
    exported_at TEXT,
    error       TEXT,
    PRIMARY KEY (meeting_id, task_id),
    FOREIGN KEY (meeting_id, task_id) REFERENCES tasks (meeting_id, task_id) ON DELETE CASCADE,
    CHECK ((card_id IS NULL) = (exported_at IS NULL))
);

CREATE TABLE trello_boards (
    project_id   INTEGER PRIMARY KEY REFERENCES projects (project_id) ON DELETE CASCADE,
    board_id     TEXT NOT NULL,
    url          TEXT,
    todo_list_id TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT {NOW}
);

CREATE TABLE trello_card_members (
    meeting_id TEXT NOT NULL,
    task_id    TEXT NOT NULL,
    member_id  TEXT NOT NULL,
    PRIMARY KEY (meeting_id, task_id, member_id),
    FOREIGN KEY (meeting_id, task_id) REFERENCES trello_cards (meeting_id, task_id) ON DELETE CASCADE
);

CREATE TABLE trello_install (
    install_id TEXT PRIMARY KEY CHECK (length(install_id) = 16)
);
INSERT INTO trello_install (install_id) VALUES (lower(hex(randomblob(8))));

CREATE TABLE trello_board_members (
    project_id INTEGER NOT NULL REFERENCES trello_boards (project_id) ON DELETE CASCADE,
    member_id  TEXT NOT NULL,
    PRIMARY KEY (project_id, member_id)
);

ALTER TABLE users ADD COLUMN trello_username TEXT CHECK (trello_username IS NULL OR length(trello_username) <= 100);
ALTER TABLE users ADD COLUMN trello_member_id TEXT;
CREATE UNIQUE INDEX users_trello_member ON users (trello_member_id) WHERE trello_member_id IS NOT NULL;
"""

DOWN = """
DROP INDEX IF EXISTS users_trello_member;
ALTER TABLE users DROP COLUMN trello_member_id;
ALTER TABLE users DROP COLUMN trello_username;
DROP TABLE IF EXISTS trello_board_members;
DROP TABLE IF EXISTS trello_install;
DROP TABLE IF EXISTS trello_card_members;
DROP TABLE IF EXISTS trello_boards;
DROP TABLE IF EXISTS trello_cards;
DROP TABLE IF EXISTS trello_exports;
"""


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, DOWN)
