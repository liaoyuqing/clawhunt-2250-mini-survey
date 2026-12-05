"""ORM models for the post-event survey feature.

Conventions shared by every business table in this platform:
  * primary key ``id`` is a UUID,
  * ``org_id`` / ``site_id`` are always present (multi-tenant isolation),
  * ``created_at`` / ``created_by`` / ``updated_at`` / ``deleted_at`` audit columns
    (soft delete through ``deleted_at``),
  * money would be stored as integer cents - this feature stores no money.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def uuid_type() -> sa.types.TypeEngine[uuid.UUID]:
    return sa.Uuid(as_uuid=True)


def json_type() -> sa.types.TypeEngine[object]:
    """JSON on SQLite, JSONB on PostgreSQL 16."""
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


SURVEY_DRAFT = "draft"
SURVEY_PUBLISHED = "published"
SURVEY_CLOSED = "closed"

CHECKIN_VALID = "checked_in"

OUTBOX_PENDING = "pending"
OUTBOX_PUBLISHED = "published"


class AuditMixin:
    """Columns required on every business table."""

    id: Mapped[uuid.UUID] = mapped_column(uuid_type(), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(uuid_type(), nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(uuid_type(), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(uuid_type(), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )


class Event(AuditMixin, Base):
    """A member-space event (only the fields this feature needs)."""

    __tablename__ = "events"

    title: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="published")
    starts_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))

    checkins: Mapped[list["EventCheckin"]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )


class EventCheckin(AuditMixin, Base):
    """Check-in record - the gate for survey eligibility.

    Written by the on-site check-in flow (another work package); this feature
    only reads it.  One active row per (event, member).
    """

    __tablename__ = "event_checkins"
    __table_args__ = (
        sa.Index(
            "uq_event_checkins_active",
            "event_id",
            "member_id",
            unique=True,
            postgresql_where=sa.text("deleted_at IS NULL"),
            sqlite_where=sa.text("deleted_at IS NULL"),
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        uuid_type(), sa.ForeignKey("events.id", name="fk_checkins_event"), nullable=False, index=True
    )
    member_id: Mapped[uuid.UUID] = mapped_column(uuid_type(), nullable=False, index=True)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, default=CHECKIN_VALID)
    checked_in_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )
    channel: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="onsite_qr")

    event: Mapped[Event] = relationship(back_populates="checkins")


class Survey(AuditMixin, Base):
    """Questionnaire attached to one event (versioned per event)."""

    __tablename__ = "surveys"

    event_id: Mapped[uuid.UUID] = mapped_column(
        uuid_type(), sa.ForeignKey("events.id", name="fk_surveys_event"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    intro: Mapped[str | None] = mapped_column(sa.Text(), nullable=True)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, default=SURVEY_DRAFT)
    anonymous: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    version: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=1)
    open_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    close_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))

    questions: Mapped[list["SurveyQuestion"]] = relationship(
        back_populates="survey",
        cascade="all, delete-orphan",
        order_by="SurveyQuestion.seq",
    )


class SurveyQuestion(AuditMixin, Base):
    """One question of a survey.

    ``qtype`` drives validation: single_choice / multi_choice / text / rating
    (rating covers 1-5 star scales and 0-10 NPS).
    """

    __tablename__ = "survey_questions"
    __table_args__ = (
        sa.UniqueConstraint("survey_id", "code", name="uq_survey_questions_code"),
    )

    survey_id: Mapped[uuid.UUID] = mapped_column(
        uuid_type(), sa.ForeignKey("surveys.id", name="fk_questions_survey"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    seq: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=0)
    qtype: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    title: Mapped[str] = mapped_column(sa.String(300), nullable=False)
    help_text: Mapped[str | None] = mapped_column(sa.String(500), nullable=True)
    required: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=True)
    options: Mapped[list[dict[str, str]] | None] = mapped_column(json_type(), nullable=True)
    min_selections: Mapped[int | None] = mapped_column(sa.Integer(), nullable=True)
    max_selections: Mapped[int | None] = mapped_column(sa.Integer(), nullable=True)
    min_value: Mapped[int | None] = mapped_column(sa.Integer(), nullable=True)
    max_value: Mapped[int | None] = mapped_column(sa.Integer(), nullable=True)
    max_length: Mapped[int | None] = mapped_column(sa.Integer(), nullable=True)

    survey: Mapped[Survey] = relationship(back_populates="questions")


class SurveyResponse(AuditMixin, Base):
    """A submitted answer sheet.  Immutable once written.

    ``member_id`` is always stored (dedup gate) even for anonymous surveys;
    the statistics export drops it when ``anonymous`` is true.
    """

    __tablename__ = "survey_responses"
    __table_args__ = (
        sa.Index(
            "uq_survey_responses_active",
            "survey_id",
            "member_id",
            unique=True,
            postgresql_where=sa.text("deleted_at IS NULL"),
            sqlite_where=sa.text("deleted_at IS NULL"),
        ),
    )

    survey_id: Mapped[uuid.UUID] = mapped_column(
        uuid_type(), sa.ForeignKey("surveys.id", name="fk_responses_survey"), nullable=False, index=True
    )
    event_id: Mapped[uuid.UUID] = mapped_column(uuid_type(), nullable=False, index=True)
    member_id: Mapped[uuid.UUID] = mapped_column(uuid_type(), nullable=False, index=True)
    anonymous: Mapped[bool] = mapped_column(sa.Boolean(), nullable=False, default=False)
    submitted_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, default=utcnow
    )
    answers: Mapped[dict[str, object]] = mapped_column(json_type(), nullable=False)
    source: Mapped[str] = mapped_column(sa.String(32), nullable=False, default="mini_app")


class SurveyEventOutbox(AuditMixin, Base):
    """Transactional outbox for ``survey.submitted``.

    The domain write and the event land in the same transaction, so the event is
    never lost when the downstream bus is unavailable.
    """

    __tablename__ = "survey_event_outbox"
    __table_args__ = (
        sa.UniqueConstraint("dedupe_key", name="uq_survey_outbox_dedupe"),
    )

    event_type: Mapped[str] = mapped_column(sa.String(64), nullable=False, index=True)
    topic: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(sa.String(160), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(json_type(), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, default=OUTBOX_PENDING)
    attempts: Mapped[int] = mapped_column(sa.Integer(), nullable=False, default=0)
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))

