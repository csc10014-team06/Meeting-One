"""SQLAlchemy 2 models of the tables created by the Alembic migrations (the migrations are the source of truth:
CHECKs and triggers live there). Row times are ISO 8601 UTC text, meeting times integer milliseconds."""
from __future__ import annotations

import datetime as dt

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String)
    password_hash: Mapped[str] = mapped_column(String)
    full_name: Mapped[str] = mapped_column(String)
    display_name: Mapped[str] = mapped_column(String)
    avatar_file: Mapped[str | None] = mapped_column(String)  # file name in <DATA_DIR>/avatars, None = initials
    trello_username: Mapped[str | None] = mapped_column(String)   # linked in the profile (D20); both set or both None
    trello_member_id: Mapped[str | None] = mapped_column(String)  # Trello's id for it: card and board members
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, onupdate=now_iso)

    nicknames: Mapped[list["Nickname"]] = relationship(cascade="all, delete-orphan", order_by="Nickname.nickname",
                                                       lazy="selectin")
    voice_samples: Mapped[list["VoiceSample"]] = relationship(cascade="all, delete-orphan", lazy="selectin")

    @property
    def active_sample(self) -> "VoiceSample | None":
        return next((v for v in self.voice_samples if v.is_active), None)


class Nickname(Base):
    __tablename__ = "user_nicknames"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    nickname: Mapped[str] = mapped_column(String, primary_key=True)


class SessionRow(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    expires_at: Mapped[str] = mapped_column(String)
    last_seen_at: Mapped[str] = mapped_column(String, default=now_iso)

    user: Mapped[User] = relationship(lazy="joined")


class VoiceSample(Base):
    __tablename__ = "voice_samples"
    sample_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    file_path: Mapped[str] = mapped_column(String)
    duration_ms: Mapped[int] = mapped_column(Integer)
    consent_at: Mapped[str] = mapped_column(String)
    is_active: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[str] = mapped_column(String, default=now_iso)


class Meeting(Base):
    __tablename__ = "meetings"
    meeting_id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str | None] = mapped_column(String)
    meeting_date: Mapped[str] = mapped_column(String)
    timezone: Mapped[str] = mapped_column(String, default="Asia/Ho_Chi_Minh")
    audio_path: Mapped[str] = mapped_column(String)
    audio_file_name: Mapped[str | None] = mapped_column(String)
    audio_duration_ms: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[str] = mapped_column(String, default="vi-VN")
    status: Mapped[str] = mapped_column(String, default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    stage_progress: Mapped[int | None] = mapped_column(Integer)
    status_message: Mapped[str | None] = mapped_column(String)
    error_code: Mapped[str | None] = mapped_column(String)
    error_message: Mapped[str | None] = mapped_column(String)
    error_details: Mapped[str | None] = mapped_column(Text)
    failed_stage: Mapped[str | None] = mapped_column(String)
    summary: Mapped[str | None] = mapped_column(Text)
    host_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id"))
    playback_path: Mapped[str | None] = mapped_column(String)
    review_state: Mapped[str | None] = mapped_column(String)
    confirmed_at: Mapped[str | None] = mapped_column(String)
    is_demo: Mapped[int] = mapped_column(Integer, default=0)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.project_id", ondelete="SET NULL"))
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, onupdate=now_iso)
    started_at: Mapped[str | None] = mapped_column(String)
    finished_at: Mapped[str | None] = mapped_column(String)

    host: Mapped[User | None] = relationship(lazy="joined")
    project: Mapped["Project | None"] = relationship(lazy="joined")
    participants: Mapped[list["Participant"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                             passive_deletes=True)
    speakers: Mapped[list["Speaker"]] = relationship(cascade="all, delete-orphan", order_by="Speaker.speaker_id",
                                                     passive_deletes=True)
    segments: Mapped[list["Segment"]] = relationship(cascade="all, delete-orphan",
                                                     order_by="(Segment.start_ms, Segment.segment_id)",
                                                     passive_deletes=True)
    tasks: Mapped[list["Task"]] = relationship(cascade="all, delete-orphan", order_by="Task.task_id",
                                               passive_deletes=True)
    guests: Mapped[list["Guest"]] = relationship(cascade="all, delete-orphan", order_by="Guest.guest_id",
                                                 lazy="selectin", passive_deletes=True)
    trello_export: Mapped["TrelloExport | None"] = relationship(lazy="selectin", viewonly=True)  # D20, read only


class Participant(Base):
    __tablename__ = "meeting_participants"
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String, default="member")

    user: Mapped[User] = relationship(lazy="joined")


class Guest(Base):
    """Someone without an account who took part (D16): a name only, never access or notifications."""
    __tablename__ = "meeting_guests"
    guest_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="CASCADE"))
    display_name: Mapped[str] = mapped_column(String)
    added_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[str] = mapped_column(String, default=now_iso)


class Speaker(Base):
    __tablename__ = "speakers"
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="CASCADE"), primary_key=True)
    speaker_id: Mapped[str] = mapped_column(String, primary_key=True)
    display_name: Mapped[str | None] = mapped_column(String)
    named_by: Mapped[str | None] = mapped_column(String)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    guest_id: Mapped[int | None] = mapped_column(ForeignKey("meeting_guests.guest_id", ondelete="SET NULL"))
    match_score: Mapped[float | None] = mapped_column()
    updated_at: Mapped[str] = mapped_column(String, default=now_iso)


class Segment(Base):
    __tablename__ = "segments"
    __table_args__ = (ForeignKeyConstraint(["meeting_id", "speaker_id"], ["speakers.meeting_id", "speakers.speaker_id"]),)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="CASCADE"), primary_key=True)
    segment_id: Mapped[str] = mapped_column(String, primary_key=True)
    speaker_id: Mapped[str] = mapped_column(String)
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    original_text: Mapped[str | None] = mapped_column(Text)
    edited_at: Mapped[str | None] = mapped_column(String)


class Task(Base):
    __tablename__ = "tasks"
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="CASCADE"), primary_key=True)
    task_id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    deadline: Mapped[str | None] = mapped_column(String)
    deadline_text: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column()
    source: Mapped[str] = mapped_column(String, default="ai")
    review_status: Mapped[str] = mapped_column(String, default="draft")
    reviewed_by: Mapped[str | None] = mapped_column(String)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    reviewed_at: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, onupdate=now_iso)

    evidence: Mapped[list["Evidence"]] = relationship(cascade="all, delete-orphan", order_by="Evidence.position",
                                                      lazy="selectin", passive_deletes=True)
    assignees: Mapped[list["TaskAssignee"]] = relationship(cascade="all, delete-orphan",
                                                           order_by="TaskAssignee.position", lazy="selectin",
                                                           passive_deletes=True)
    trello_card: Mapped["TrelloCard | None"] = relationship(lazy="selectin", viewonly=True)  # D20, read only


class TaskAssignee(Base):
    """One person on a task (D17): an account or a guest of the meeting.
    Neither user_id nor guest_id = an AI name nobody resolved yet (blocks confirm). No assignee = no rows (P02).
    The table still has work_status / work_updated_at / progress_note / progress_note_at from migration 0005; they
    are not mapped since D20 (work is tracked in Trello), and no code reads or writes them."""
    __tablename__ = "task_assignees"
    __table_args__ = (ForeignKeyConstraint(["meeting_id", "task_id"], ["tasks.meeting_id", "tasks.task_id"],
                                           ondelete="CASCADE"),
                      ForeignKeyConstraint(["meeting_id", "speaker_id"], ["speakers.meeting_id", "speakers.speaker_id"]))
    meeting_id: Mapped[str] = mapped_column(String, primary_key=True)
    task_id: Mapped[str] = mapped_column(String, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    guest_id: Mapped[int | None] = mapped_column(ForeignKey("meeting_guests.guest_id", ondelete="SET NULL"))
    speaker_id: Mapped[str | None] = mapped_column(String)
    display_name: Mapped[str | None] = mapped_column(String)
    user: Mapped[User | None] = relationship(lazy="selectin", viewonly=True)

    @property
    def resolved(self) -> bool:
        return self.user_id is not None or self.guest_id is not None


class Evidence(Base):
    __tablename__ = "task_evidence"
    __table_args__ = (ForeignKeyConstraint(["meeting_id", "task_id"], ["tasks.meeting_id", "tasks.task_id"],
                                           ondelete="CASCADE"),
                      ForeignKeyConstraint(["meeting_id", "segment_id"], ["segments.meeting_id", "segments.segment_id"]))
    meeting_id: Mapped[str] = mapped_column(String, primary_key=True)
    task_id: Mapped[str] = mapped_column(String, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    segment_id: Mapped[str] = mapped_column(String)
    quote: Mapped[str] = mapped_column(Text)


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"
    run_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="CASCADE"))
    step: Mapped[str] = mapped_column(String)
    model: Mapped[str | None] = mapped_column(String)
    started_at: Mapped[str] = mapped_column(String)
    finished_at: Mapped[str | None] = mapped_column(String)
    ok: Mapped[int] = mapped_column(Integer)
    info: Mapped[str | None] = mapped_column(Text)


class Project(Base):
    __tablename__ = "projects"
    project_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[str | None] = mapped_column(String)
    end_date: Mapped[str | None] = mapped_column(String)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    archived: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, onupdate=now_iso)

    owner: Mapped[User | None] = relationship(lazy="joined")
    members: Mapped[list["ProjectMember"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                          passive_deletes=True)


class ProjectMember(Base):
    __tablename__ = "project_members"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.project_id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String, default="member")
    added_at: Mapped[str] = mapped_column(String, default=now_iso)

    user: Mapped[User] = relationship(lazy="joined")


class TaskFlag(Base):
    __tablename__ = "task_flags"
    __table_args__ = (ForeignKeyConstraint(["meeting_id", "task_id"], ["tasks.meeting_id", "tasks.task_id"],
                                           ondelete="CASCADE"),)
    flag_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meeting_id: Mapped[str] = mapped_column(String)
    task_id: Mapped[str] = mapped_column(String)
    by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(String)
    note: Mapped[str | None] = mapped_column(Text)
    suggested_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    resolved_at: Mapped[str | None] = mapped_column(String)
    resolved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    resolution: Mapped[str | None] = mapped_column(String)
    reply: Mapped[str | None] = mapped_column(Text)

    by: Mapped[User | None] = relationship(foreign_keys=[by_user_id], lazy="joined")
    suggested: Mapped[User | None] = relationship(foreign_keys=[suggested_user_id], lazy="joined")


class Notification(Base):
    __tablename__ = "notifications"
    notification_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String)
    params: Mapped[str] = mapped_column(Text, default="{}")
    href: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    read_at: Mapped[str | None] = mapped_column(String)


class TrelloExport(Base):
    """The export of one confirmed meeting. No row = never queued (not confirmed, or confirmed with TRELLO_MODE=off).

    pending  queued or running        done     every approved task has a Trello card
    partial  some tasks failed        failed   no task could be exported (see `error`)
    fake     written by the fake client, nothing was sent (D07: must be labelled)
    skipped  the meeting is in no project, or the host is not in TRELLO_EXPORT_EMAILS (see `error`)"""
    __tablename__ = "trello_exports"
    meeting_id: Mapped[str] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[str] = mapped_column(String, default="pending")
    error: Mapped[str | None] = mapped_column(Text)  # short text for the host, never a key or token
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, onupdate=now_iso)


class TrelloCard(Base):
    """The Trello card of one task: card_id + url once exported, else `error` says why the last try failed."""
    __tablename__ = "trello_cards"
    __table_args__ = (ForeignKeyConstraint(["meeting_id", "task_id"], ["tasks.meeting_id", "tasks.task_id"],
                                           ondelete="CASCADE"),)
    meeting_id: Mapped[str] = mapped_column(String, primary_key=True)
    task_id: Mapped[str] = mapped_column(String, primary_key=True)
    card_id: Mapped[str | None] = mapped_column(String)
    url: Mapped[str | None] = mapped_column(String)
    exported_at: Mapped[str | None] = mapped_column(String)
    error: Mapped[str | None] = mapped_column(Text)


class TrelloCardMember(Base):
    """A member the app put on a card. Each person is added to a card once: someone who took themselves off stays off."""
    __tablename__ = "trello_card_members"
    __table_args__ = (ForeignKeyConstraint(["meeting_id", "task_id"], ["trello_cards.meeting_id", "trello_cards.task_id"],
                                           ondelete="CASCADE"),)
    meeting_id: Mapped[str] = mapped_column(String, primary_key=True)
    task_id: Mapped[str] = mapped_column(String, primary_key=True)
    member_id: Mapped[str] = mapped_column(String, primary_key=True)


class TrelloBoard(Base):
    """The board of one project (private: only its members see it) and the list new cards go to."""
    __tablename__ = "trello_boards"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.project_id", ondelete="CASCADE"), primary_key=True)
    board_id: Mapped[str] = mapped_column(String)
    url: Mapped[str | None] = mapped_column(String)
    todo_list_id: Mapped[str] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, default=now_iso)


class TrelloInstall(Base):
    """One random id per database: part of each board's ID line, so servers sharing a token keep their own boards."""
    __tablename__ = "trello_install"
    install_id: Mapped[str] = mapped_column(String, primary_key=True)


class TrelloBoardMember(Base):
    """A Trello member the app added to a project's board. The app removes only these, never people added by hand."""
    __tablename__ = "trello_board_members"
    project_id: Mapped[int] = mapped_column(ForeignKey("trello_boards.project_id", ondelete="CASCADE"),
                                            primary_key=True)
    member_id: Mapped[str] = mapped_column(String, primary_key=True)


class MeetingPlan(Base):
    __tablename__ = "meeting_plans"
    plan_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text)
    agenda: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.project_id", ondelete="SET NULL"))
    organizer_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    starts_at: Mapped[str] = mapped_column(String)
    ends_at: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="planned")
    meet_url: Mapped[str | None] = mapped_column(String)
    meet_state: Mapped[str] = mapped_column(String, default="none")
    meet_error: Mapped[str | None] = mapped_column(Text)
    meeting_id: Mapped[str | None] = mapped_column(ForeignKey("meetings.meeting_id", ondelete="SET NULL"))
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    updated_at: Mapped[str] = mapped_column(String, default=now_iso, onupdate=now_iso)

    project: Mapped["Project | None"] = relationship(lazy="joined")
    organizer: Mapped[User | None] = relationship(foreign_keys=[organizer_user_id], lazy="joined")
    attendees: Mapped[list["MeetingPlanAttendee"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", passive_deletes=True
    )


class MeetingPlanAttendee(Base):
    __tablename__ = "meeting_plan_attendees"
    plan_id: Mapped[int] = mapped_column(ForeignKey("meeting_plans.plan_id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)

    user: Mapped[User] = relationship(lazy="joined")


class EmailOutbox(Base):
    __tablename__ = "email_outbox"
    email_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("meeting_plans.plan_id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String)
    subject: Mapped[str] = mapped_column(Text)
    body_text: Mapped[str] = mapped_column(Text)
    body_html: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=now_iso)
    next_try_at: Mapped[str] = mapped_column(String)
    expires_at: Mapped[str | None] = mapped_column(String)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[str | None] = mapped_column(String)
    last_error: Mapped[str | None] = mapped_column(Text)
