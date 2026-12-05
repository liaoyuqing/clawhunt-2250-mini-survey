"""`survey.submitted` event - transactional outbox plus a stubbed publisher.

The event bus of the platform is not available yet (this work package has no
dependency on it), so the default sink writes the event into the outbox table in
the same transaction as the response.  Swapping in the real Redis Streams bus
later only means draining the outbox with pending_events / mark_published - the
payload shape does not change.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime
from typing import Any, Protocol, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from .clock import utc
from .models import (
    OUTBOX_PENDING,
    OUTBOX_PUBLISHED,
    Survey,
    SurveyEventOutbox,
    SurveyQuestion,
    SurveyResponse,
)

logger = logging.getLogger("mini_survey.events")

EVENT_SURVEY_SUBMITTED = "survey.submitted"
TOPIC_SURVEY = "survey"


def build_survey_submitted_payload(
    survey: Survey,
    response: SurveyResponse,
    questions: Sequence[SurveyQuestion],
) -> dict[str, Any]:
    """Event body consumed by the workbench statistics service.

    member_id is omitted for anonymous surveys: the response row still keeps it
    (dedup + audit), but the event that feeds statistics must not link the answer
    sheet to a member identity.
    """
    answers: list[dict[str, Any]] = []
    for question in sorted(questions, key=lambda item: item.seq):
        qid = str(question.id)
        if qid not in response.answers:
            continue
        answers.append(
            {
                "question_id": qid,
                "question_code": question.code,
                "type": question.qtype,
                "value": response.answers[qid],
            }
        )

    payload: dict[str, Any] = {
        "event": EVENT_SURVEY_SUBMITTED,
        "event_id": str(response.event_id),
        "survey_id": str(response.survey_id),
        "response_id": str(response.id),
        "org_id": str(response.org_id),
        "site_id": str(response.site_id),
        "survey_version": survey.version,
        "anonymous": bool(response.anonymous),
        "submitted_at": utc(response.submitted_at).isoformat(),
        "answer_count": len(answers),
        "answers": answers,
    }
    if not response.anonymous:
        payload["member_id"] = str(response.member_id)
    return payload


def _as_uuid(value: Any) -> uuid.UUID | None:
    """The payload stays JSON-safe (strings); the row column wants a UUID."""
    if value is None or isinstance(value, uuid.UUID):
        return value
    return uuid.UUID(str(value))


class EventBus(Protocol):
    name: str

    def publish(
        self,
        session: Session,
        *,
        event_type: str,
        topic: str,
        dedupe_key: str,
        payload: dict[str, Any],
        now: datetime,
    ) -> None:  # pragma: no cover - protocol definition
        ...


class OutboxEventBus:
    """Default stub: persist the event in the outbox, same transaction as the write."""

    name = "outbox"

    def publish(self, session, *, event_type, topic, dedupe_key, payload, now) -> None:
        session.add(
            SurveyEventOutbox(
                org_id=_as_uuid(payload.get("org_id")),
                site_id=_as_uuid(payload.get("site_id")),
                event_type=event_type,
                topic=topic,
                dedupe_key=dedupe_key,
                payload=payload,
                status=OUTBOX_PENDING,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()


class LoggingEventBus(OutboxEventBus):
    """Outbox + one JSON log line (useful while the bus is still a stub)."""

    name = "log"

    def publish(self, session, *, event_type, topic, dedupe_key, payload, now) -> None:
        super().publish(
            session,
            event_type=event_type,
            topic=topic,
            dedupe_key=dedupe_key,
            payload=payload,
            now=now,
        )
        logger.info("event %s", json.dumps(payload, ensure_ascii=False, sort_keys=True))


class NullEventBus:
    """Explicitly drop events (never the default)."""

    name = "none"

    def publish(self, session, *, event_type, topic, dedupe_key, payload, now) -> None:
        return None


def build_event_bus(sink: str) -> EventBus:
    if sink == "outbox":
        return OutboxEventBus()
    if sink == "log":
        return LoggingEventBus()
    if sink == "none":
        return NullEventBus()
    raise ValueError("unknown event sink: " + sink)


def pending_events(session: Session, limit: int = 100) -> list[SurveyEventOutbox]:
    """Rows the real publisher has to drain (integration point)."""
    statement = (
        select(SurveyEventOutbox)
        .where(SurveyEventOutbox.status == OUTBOX_PENDING)
        .order_by(SurveyEventOutbox.created_at)
        .limit(limit)
    )
    return list(session.scalars(statement))


def mark_published(
    session: Session, rows: Sequence[SurveyEventOutbox], now: datetime
) -> int:
    for row in rows:
        row.status = OUTBOX_PUBLISHED
        row.published_at = now
        row.updated_at = now
        row.attempts = (row.attempts or 0) + 1
    session.flush()
    return len(rows)
