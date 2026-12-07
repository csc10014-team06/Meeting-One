"""Full-text search index over transcript segments (SQLite FTS5, diacritics removed).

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

UP = """
CREATE VIRTUAL TABLE segments_fts USING fts5(
    meeting_id UNINDEXED,
    segment_id UNINDEXED,
    text,
    tokenize = 'unicode61 remove_diacritics 2'
);

INSERT INTO segments_fts (meeting_id, segment_id, text)
SELECT meeting_id, segment_id, text FROM segments;

CREATE TRIGGER segments_fts_ai AFTER INSERT ON segments FOR EACH ROW
BEGIN
    INSERT INTO segments_fts (meeting_id, segment_id, text)
    VALUES (NEW.meeting_id, NEW.segment_id, NEW.text);
END;

CREATE TRIGGER segments_fts_au AFTER UPDATE OF text ON segments FOR EACH ROW WHEN NEW.text <> OLD.text
BEGIN
    DELETE FROM segments_fts
     WHERE meeting_id = OLD.meeting_id AND segment_id = OLD.segment_id;
    INSERT INTO segments_fts (meeting_id, segment_id, text)
    VALUES (NEW.meeting_id, NEW.segment_id, NEW.text);
END;

CREATE TRIGGER segments_fts_ad AFTER DELETE ON segments FOR EACH ROW
BEGIN
    DELETE FROM segments_fts
     WHERE meeting_id = OLD.meeting_id AND segment_id = OLD.segment_id;
END;
"""

DOWN = """
DROP TRIGGER IF EXISTS segments_fts_ad;
DROP TRIGGER IF EXISTS segments_fts_au;
DROP TRIGGER IF EXISTS segments_fts_ai;
DROP TABLE IF EXISTS segments_fts;
"""


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, DOWN)
