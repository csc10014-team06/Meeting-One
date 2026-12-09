"""Profile pictures: users.avatar_file is the file name of the person's picture in <DATA_DIR>/avatars (random, so the
URL changes on every new picture and can be cached for good). NULL = no picture, the UI shows initials.

Revision ID: 0006
Revises: 0005
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

UP = "ALTER TABLE users ADD COLUMN avatar_file TEXT CHECK (avatar_file IS NULL OR length(avatar_file) BETWEEN 1 AND 80);"
DOWN = "ALTER TABLE users DROP COLUMN avatar_file;"


def upgrade() -> None:
    sqlutil.run(op, UP)


def downgrade() -> None:
    sqlutil.run(op, DOWN)
