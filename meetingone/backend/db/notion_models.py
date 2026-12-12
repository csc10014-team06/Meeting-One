"""Models of the Notion export tables (migration 0009, D20 plan 2). The migration is the source of truth."""
from __future__ import annotations

from sqlalchemy import ForeignKey, ForeignKeyConstraint, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, now_iso


class NotionExport(Base):
    """The export of one confirmed meeting. No row = never queued (not confirmed, or confirmed with NOTION_MODE=off).

    pending  queued or running        done     every approved task has a Notion page
    partial  some tasks failed        failed   no task could be exported (see `error`)
    fake     written by the fake client, nothing was sent (D07: must be labelled)
    skipped  the host is not in NOTION_EXPORT_EMAILS"""
    __tablename__ = "notion_exports"
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[str] = mapped_column(String, default="pending")
    error: Mapped[str | None] = mapped_column(Text)  # short text for the host, never a token
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, onupdate=now_iso)


class NotionTaskPage(Base):
    """The Notion page of one task: page_id + url once exported, else `error` says why the last try failed."""
    __tablename__ = "notion_task_pages"
    __table_args__ = (ForeignKeyConstraint(["meeting_id", "task_id"], ["tasks.meeting_id", "tasks.task_id"],
                                           ondelete="CASCADE"),)
    meeting_id: Mapped[str] = mapped_column(String, primary_key=True)
    task_id: Mapped[str] = mapped_column(String, primary_key=True)
    page_id: Mapped[str | None] = mapped_column(String)
    url: Mapped[str | None] = mapped_column(String)
    exported_at: Mapped[str | None] = mapped_column(String)
    error: Mapped[str | None] = mapped_column(Text)
