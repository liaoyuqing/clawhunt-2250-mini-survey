"""survey.submitted event: outbox, payload shape, anonymous handling."""

from __future__ import annotations

import uuid

import sqlalchemy as sa

from mini_survey.events import (
    EVENT_SURVEY_SUBMITTED,
    OUTBOX_PENDING,
    mark_published,
    pending_events,
)
from mini_survey.models import Survey, SurveyEventOutbox, SurveyResponse
from mini_survey.seed import (
    MEMBER_CHECKED_IN,
    NOW_ANCHOR,
    Q_OVERALL,
    valid_answers,
)
from mini_survey.service import export_rows

NOW = NOW_ANCHOR


def responses_path(event_id: str) -> str:
    return f"/api/mini/events/{event_id}/survey/responses"


def test_event_is_written_once_with_expected_shape(seeded, data, headers, database):
    seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": valid_answers()}
    )

    with database.session() as session:
        rows = pending_events(session)
        assert len(rows) == 1
        row = rows[0]
        assert row.event_type == EVENT_SURVEY_SUBMITTED
        assert row.topic == "survey"
        assert row.status == OUTBOX_PENDING
        assert row.dedupe_key.startswith("survey.submitted:")
        payload = row.payload
        assert payload["event"] == "survey.submitted"
        assert payload["survey_id"] == data["survey_id"]
        assert payload["event_id"] == data["event_id"]
        assert payload["answer_count"] == 4
        assert [item["question_code"] for item in payload["answers"]] == [
            "overall",
            "core_value",
            "next_topics",
            "comment",
        ]
        assert payload["member_id"] == data["member_checked_in"]


def test_anonymous_event_has_no_member_identity(seeded, data, headers, database):
    with database.session() as session:
        survey = session.get(Survey, uuid.UUID(data["survey_id"]))
        survey.anonymous = True
        session.commit()

    created = seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": valid_answers()}
    )
    assert created.status_code == 201
    assert created.json()["anonymous"] is True

    with database.session() as session:
        response = session.scalars(sa.select(SurveyResponse)).one()
        # The row keeps member_id for dedup ...
        assert str(response.member_id) == str(MEMBER_CHECKED_IN)

        # ... the event that feeds statistics does not.
        payload = pending_events(session)[0].payload
        assert payload["anonymous"] is True
        assert "member_id" not in payload

        # ... and the export projection hides it as well.
        rows = export_rows(session, response.survey_id)
        assert rows and rows[0]["member_id"] is None
        assert rows[0]["anonymous"] is True


def test_non_anonymous_export_keeps_member_id(seeded, data, headers, database):
    seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": valid_answers()}
    )

    with database.session() as session:
        response = session.scalars(sa.select(SurveyResponse)).one()
        rows = export_rows(session, response.survey_id)
        assert rows[0]["member_id"] == data["member_checked_in"]


def test_event_payload_carries_no_contact_fields(seeded, data, headers, database):
    seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": valid_answers()}
    )

    with database.session() as session:
        payload = pending_events(session)[0].payload
    assert {"phone", "mobile", "email", "wechat", "openid", "unionid"}.isdisjoint(payload.keys())


def test_no_event_is_written_when_submission_fails(seeded, data, headers, database):
    seeded.post(
        responses_path(data["event_id"]),
        headers=headers,
        json={"answers": {str(Q_OVERALL): "bad"}},
    )

    with database.session() as session:
        assert session.scalar(sa.select(sa.func.count()).select_from(SurveyEventOutbox)) == 0


def test_outbox_can_be_drained(seeded, data, headers, database):
    seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": valid_answers()}
    )

    with database.session() as session:
        rows = pending_events(session)
        assert mark_published(session, rows, NOW) == 1
        session.commit()

    with database.session() as session:
        assert pending_events(session) == []
