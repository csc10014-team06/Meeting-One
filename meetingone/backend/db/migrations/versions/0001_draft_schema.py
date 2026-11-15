"""Draft schema of long/ai-pipeline (backend/db/schema.sql), run as raw SQL so its CHECKs and triggers survive.

Revision ID: 0001
Revises:
"""
import sys
from pathlib import Path

from alembic import op

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sqlutil  # noqa: E402

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[2] / "schema.sql"


def upgrade() -> None:
    sqlutil.run(op, SCHEMA.read_text(encoding="utf-8"))


def downgrade() -> None:
    for t in ("pipeline_runs", "task_evidence", "tasks", "segments", "speakers", "meetings"):
        op.execute(f"DROP TABLE IF EXISTS {t}")
