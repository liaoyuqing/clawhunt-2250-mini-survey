"""Request size and free-text ceilings."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from mini_survey.api import create_app
from mini_survey.config import Settings
from mini_survey.fixtures import Q_COMMENT, valid_answers
from mini_survey.models import SurveyQuestion


def responses_path(event_id: str) -> str:
    return f"/api/mini/events/{event_id}/survey/responses"


def make_client(database, clock, **overrides) -> TestClient:
    settings = Settings(database_url="sqlite://", allow_header_auth=True, **overrides)
    return TestClient(create_app(settings, database=database, clock=clock))


def test_body_over_limit_is_rejected_with_413(database, clock, data, headers):
    client = make_client(database, clock, max_body_bytes=1024)
    answers = valid_answers()
    answers[str(Q_COMMENT)] = "长" * 2000
    response = client.post(
        responses_path(data["event_id"]),
        headers=headers,
        json={"answers": answers},
    )
    assert response.status_code == 413
    body = response.json()
    assert body["code"] == "PAYLOAD_TOO_LARGE"
    assert body["max_body_bytes"] == 1024


def test_default_limit_allows_a_normal_answer_sheet(seeded, data, headers):
    response = seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": valid_answers()}
    )
    assert response.status_code == 201


def test_text_question_without_max_length_falls_back_to_2000(seeded, data, headers, database):
    with database.session() as session:
        question = session.get(SurveyQuestion, uuid.UUID(str(Q_COMMENT)))
        question.max_length = None
        session.commit()

    answers = valid_answers()
    answers[str(Q_COMMENT)] = "长" * 2001
    rejected = seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": answers}
    )
    assert rejected.status_code == 422
    error = rejected.json()["errors"][0]
    assert error["question_id"] == str(Q_COMMENT)
    assert error["code"] == "TOO_LONG"
    assert "2000" in error["message"]


def test_text_question_accepts_exactly_2000_when_max_length_is_unset(
    seeded, data, headers, database
):
    with database.session() as session:
        question = session.get(SurveyQuestion, uuid.UUID(str(Q_COMMENT)))
        question.max_length = None
        session.commit()

    answers = valid_answers()
    answers[str(Q_COMMENT)] = "长" * 2000
    created = seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": answers}
    )
    assert created.status_code == 201
    assert created.json()["answers_count"] == 4
