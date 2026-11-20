"""Accounts (D11): users, nicknames, sessions, voice samples, meeting participants; links from speakers and tasks to
users; meetings gain host, playback file, the two review checkpoints and status 'awaiting_speakers'.

Revision ID: 0002
Revises: 0001
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

NOW = "(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))"

UP = f"""
CREATE TABLE users (
    user_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    email          TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (email LIKE '%_@_%'),
    password_hash  TEXT NOT NULL,
    full_name      TEXT NOT NULL CHECK (length(full_name) > 0),
    display_name   TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (length(display_name) > 0),
    created_at     TEXT NOT NULL DEFAULT {NOW},
    updated_at     TEXT NOT NULL DEFAULT {NOW}
);

-- How teammates call this person; sent to the LLM as aliases.
CREATE TABLE user_nicknames (
    user_id   INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    nickname  TEXT NOT NULL CHECK (length(nickname) > 0),
    PRIMARY KEY (user_id, nickname)
);

-- Signed-in browsers. Only the SHA-256 of the cookie token is stored.
CREATE TABLE sessions (
    token_hash    TEXT PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    created_at    TEXT NOT NULL DEFAULT {NOW},
    expires_at    TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL DEFAULT {NOW}
);
CREATE INDEX sessions_user ON sessions (user_id);

-- Voice samples are biometric data: explicit consent, owner-only playback, deleted with the file.
CREATE TABLE voice_samples (
    sample_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    file_path    TEXT NOT NULL,
    duration_ms  INTEGER NOT NULL CHECK (duration_ms > 0),
    consent_at   TEXT NOT NULL,
    is_active    INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at   TEXT NOT NULL DEFAULT {NOW}
);
CREATE UNIQUE INDEX voice_samples_active ON voice_samples (user_id) WHERE is_active = 1;

-- meetings: rebuilt (SQLite cannot change a CHECK in place) with the new columns and status value.
CREATE TABLE meetings_new (
    meeting_id       TEXT PRIMARY KEY CHECK (meeting_id GLOB '[A-Za-z0-9_.-]*' AND meeting_id NOT GLOB '*[^A-Za-z0-9_.-]*'),
    title            TEXT,
    meeting_date     TEXT NOT NULL CHECK (meeting_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
    timezone         TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
    audio_path       TEXT NOT NULL,
    audio_file_name  TEXT,
    audio_duration_ms INTEGER CHECK (audio_duration_ms >= 0),
    language         TEXT NOT NULL DEFAULT 'vi-VN',
    status           TEXT NOT NULL DEFAULT 'queued'
                     CHECK (status IN ('queued', 'diarizing', 'transcribing', 'awaiting_speakers', 'summarizing',
                                       'done', 'failed')),
    progress         INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    stage_progress   INTEGER CHECK (stage_progress BETWEEN 0 AND 100),
    status_message   TEXT,
    error_code       TEXT,
    error_message    TEXT,
    error_details    TEXT CHECK (error_details IS NULL OR json_valid(error_details)),
    failed_stage     TEXT CHECK (failed_stage IN ('speech', 'llm')),
    summary          TEXT,
    host_user_id     INTEGER REFERENCES users (user_id),
    playback_path    TEXT,
    review_state     TEXT CHECK (review_state IN ('naming_speakers', 'in_review', 'confirmed')),
    confirmed_at     TEXT,
    is_demo          INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    created_at       TEXT NOT NULL DEFAULT {NOW},
    updated_at       TEXT NOT NULL DEFAULT {NOW},
    started_at       TEXT,
    finished_at      TEXT,
    CHECK ((status = 'failed') = (error_code IS NOT NULL)),
    CHECK (status <> 'done' OR progress = 100),
    CHECK ((review_state = 'confirmed') = (confirmed_at IS NOT NULL))
);
INSERT INTO meetings_new (meeting_id, title, meeting_date, timezone, audio_path, audio_file_name, audio_duration_ms,
                          language, status, progress, stage_progress, status_message, error_code, error_message,
                          error_details, summary, created_at, updated_at, started_at, finished_at, review_state)
SELECT meeting_id, title, meeting_date, timezone, audio_path, audio_file_name, audio_duration_ms, language, status,
       progress, stage_progress, status_message, error_code, error_message, error_details, summary, created_at,
       updated_at, started_at, finished_at, CASE WHEN status = 'done' THEN 'in_review' END
  FROM meetings;
DROP TABLE meetings;
ALTER TABLE meetings_new RENAME TO meetings;
CREATE INDEX meetings_list ON meetings (created_at DESC);
CREATE INDEX meetings_status ON meetings (status);
CREATE INDEX meetings_host ON meetings (host_user_id);
CREATE TRIGGER meetings_touch AFTER UPDATE ON meetings FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN UPDATE meetings SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE meeting_id = NEW.meeting_id; END;

-- Who took part: decides who can see the meeting and who can be assigned.
CREATE TABLE meeting_participants (
    meeting_id  TEXT NOT NULL REFERENCES meetings (meeting_id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    role        TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('host', 'member')),
    PRIMARY KEY (meeting_id, user_id)
);
CREATE INDEX participants_user ON meeting_participants (user_id);

-- A diarized speaker may point to one account; the cosine score is display only (rule 2).
ALTER TABLE speakers ADD COLUMN user_id INTEGER REFERENCES users (user_id) ON DELETE SET NULL;
ALTER TABLE speakers ADD COLUMN match_score REAL;

-- Tasks: assignee account, work status after confirm, reviewer account.
ALTER TABLE tasks ADD COLUMN assignee_user_id INTEGER REFERENCES users (user_id) ON DELETE SET NULL;
ALTER TABLE tasks ADD COLUMN work_status TEXT CHECK (work_status IS NULL OR
                                                     (work_status IN ('todo', 'in_progress', 'done')
                                                      AND review_status = 'approved'));
ALTER TABLE tasks ADD COLUMN work_updated_at TEXT;
ALTER TABLE tasks ADD COLUMN reviewed_by_user_id INTEGER REFERENCES users (user_id) ON DELETE SET NULL;
CREATE INDEX tasks_my ON tasks (assignee_user_id, work_status);

-- Naming a speaker (display_name and/or account) renames the tasks assigned to that speaker_id too.
DROP TRIGGER speakers_rename;
CREATE TRIGGER speakers_rename AFTER UPDATE OF display_name, user_id ON speakers FOR EACH ROW
BEGIN
    UPDATE tasks SET assignee_display_name = NEW.display_name, assignee_user_id = NEW.user_id
     WHERE meeting_id = NEW.meeting_id AND assignee_speaker_id = NEW.speaker_id;
    UPDATE speakers SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
     WHERE meeting_id = NEW.meeting_id AND speaker_id = NEW.speaker_id AND updated_at = OLD.updated_at;
END;
"""


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    raise NotImplementedError("0002 is not reversible (table rebuild); restore a backup of the .db file instead")
