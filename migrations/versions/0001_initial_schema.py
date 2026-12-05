"""initial schema for the post-event survey feature

Revision ID: 0001
Revises:
Create Date: 2026-03-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
UUID_TYPE = sa.Uuid(as_uuid=True)


def audit_columns() -> list[sa.Column]:
    return [
        sa.Column("id", UUID_TYPE, primary_key=True),
        sa.Column("org_id", UUID_TYPE, nullable=False),
        sa.Column("site_id", UUID_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", UUID_TYPE, nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "events",
        *audit_columns(),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_events_org_id", "events", ["org_id"])
    op.create_index("ix_events_site_id", "events", ["site_id"])

    op.create_table(
        "event_checkins",
        *audit_columns(),
        sa.Column(
            "event_id",
            UUID_TYPE,
            sa.ForeignKey("events.id", name="fk_checkins_event"),
            nullable=False,
        ),
        sa.Column("member_id", UUID_TYPE, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
    )
    op.create_index("ix_event_checkins_org_id", "event_checkins", ["org_id"])
    op.create_index("ix_event_checkins_site_id", "event_checkins", ["site_id"])
    op.create_index("ix_event_checkins_event_id", "event_checkins", ["event_id"])
    op.create_index("ix_event_checkins_member_id", "event_checkins", ["member_id"])
    op.create_index(
        "uq_event_checkins_active",
        "event_checkins",
        ["event_id", "member_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "surveys",
        *audit_columns(),
        sa.Column(
            "event_id",
            UUID_TYPE,
            sa.ForeignKey("events.id", name="fk_surveys_event"),
            nullable=False,
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("intro", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("anonymous", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("open_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("close_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_surveys_org_id", "surveys", ["org_id"])
    op.create_index("ix_surveys_site_id", "surveys", ["site_id"])
    op.create_index("ix_surveys_event_id", "surveys", ["event_id"])

    op.create_table(
        "survey_questions",
        *audit_columns(),
        sa.Column(
            "survey_id",
            UUID_TYPE,
            sa.ForeignKey("surveys.id", name="fk_questions_survey"),
            nullable=False,
        ),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("qtype", sa.String(32), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("help_text", sa.String(500), nullable=True),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("options", JSON_TYPE, nullable=True),
        sa.Column("min_selections", sa.Integer(), nullable=True),
        sa.Column("max_selections", sa.Integer(), nullable=True),
        sa.Column("min_value", sa.Integer(), nullable=True),
        sa.Column("max_value", sa.Integer(), nullable=True),
        sa.Column("max_length", sa.Integer(), nullable=True),
        sa.UniqueConstraint("survey_id", "code", name="uq_survey_questions_code"),
    )
    op.create_index("ix_survey_questions_org_id", "survey_questions", ["org_id"])
    op.create_index("ix_survey_questions_site_id", "survey_questions", ["site_id"])
    op.create_index("ix_survey_questions_survey_id", "survey_questions", ["survey_id"])

    op.create_table(
        "survey_responses",
        *audit_columns(),
        sa.Column(
            "survey_id",
            UUID_TYPE,
            sa.ForeignKey("surveys.id", name="fk_responses_survey"),
            nullable=False,
        ),
        sa.Column("event_id", UUID_TYPE, nullable=False),
        sa.Column("member_id", UUID_TYPE, nullable=False),
        sa.Column("anonymous", sa.Boolean(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answers", JSON_TYPE, nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
    )
    op.create_index("ix_survey_responses_org_id", "survey_responses", ["org_id"])
    op.create_index("ix_survey_responses_site_id", "survey_responses", ["site_id"])
    op.create_index("ix_survey_responses_survey_id", "survey_responses", ["survey_id"])
    op.create_index("ix_survey_responses_event_id", "survey_responses", ["event_id"])
    op.create_index("ix_survey_responses_member_id", "survey_responses", ["member_id"])
    op.create_index(
        "uq_survey_responses_active",
        "survey_responses",
        ["survey_id", "member_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
        sqlite_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "survey_event_outbox",
        *audit_columns(),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("topic", sa.String(128), nullable=False),
        sa.Column("dedupe_key", sa.String(160), nullable=False),
        sa.Column("payload", JSON_TYPE, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("dedupe_key", name="uq_survey_outbox_dedupe"),
    )
    op.create_index("ix_survey_event_outbox_org_id", "survey_event_outbox", ["org_id"])
    op.create_index("ix_survey_event_outbox_site_id", "survey_event_outbox", ["site_id"])
    op.create_index("ix_survey_event_outbox_event_type", "survey_event_outbox", ["event_type"])


def downgrade() -> None:
    for table in (
        "survey_event_outbox",
        "survey_responses",
        "survey_questions",
        "surveys",
        "event_checkins",
        "events",
    ):
        op.drop_table(table)
