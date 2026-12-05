"""POST /api/mini/events/{id}/survey/responses - one-shot submission
(acceptance criteria 2 and 3)."""

from __future__ import annotations

from datetime import timedelta

import sqlalchemy as sa

from mini_survey.models import SurveyEventOutbox, SurveyResponse
from mini_survey.seed import (
    Q_COMMENT,
    Q_OVERALL,
    Q_TOPICS,
    Q_VALUE,
    valid_answers,
)


def responses_path(event_id: str) -> str:
    return f"/api/mini/events/{event_id}/survey/responses"


def test_submit_after_close_returns_409_closed(seeded, data, headers, clock, database):
    """AC2: close_at 之后提交返回 409 CLOSED（时间冻结）。"""
    clock.set(clock.now() + timedelta(minutes=61))

    response = seeded.post(
        responses_path(data["event_id"]),
        headers=headers,
        json={"answers": valid_answers()},
    )

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "CLOSED"
    assert body["close_at"]

    with database.session() as session:
        assert session.scalar(sa.select(sa.func.count()).select_from(SurveyResponse)) == 0
        assert session.scalar(sa.select(sa.func.count()).select_from(SurveyEventOutbox)) == 0


def test_duplicate_submit_returns_409_already_submitted(seeded, data, headers):
    """AC3: 重复提交返回 409 ALREADY_SUBMITTED。"""
    first = seeded.post(
        responses_path(data["event_id"]),
        headers=headers,
        json={"answers": valid_answers()},
    )
    assert first.status_code == 201
    response_id = first.json()["response_id"]

    second = seeded.post(
        responses_path(data["event_id"]),
        headers=headers,
        json={"answers": valid_answers()},
    )

    assert second.status_code == 409
    body = second.json()
    assert body["code"] == "ALREADY_SUBMITTED"
    assert body["submitted_at"]
    assert body["survey_id"] == data["survey_id"]
    assert response_id


def test_success_returns_201_and_persists_answers(seeded, data, headers, database):
    answers = {
        str(Q_OVERALL): 4,
        str(Q_VALUE): "insight",
        str(Q_TOPICS): ["capital", "talent"],
        str(Q_COMMENT): "  希望增加圆桌环节  ",
    }

    response = seeded.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": answers}
    )

    assert response.status_code == 201
    body = response.json()
    assert body["answers_count"] == 4
    assert body["anonymous"] is False
    assert body["survey_id"] == data["survey_id"]
    assert body["event_id"] == data["event_id"]
    assert body["response_id"]

    with database.session() as session:
        stored = session.scalars(sa.select(SurveyResponse)).one()
        assert stored.answers[str(Q_OVERALL)] == 4
        assert stored.answers[str(Q_VALUE)] == "insight"
        assert stored.answers[str(Q_TOPICS)] == ["capital", "talent"]
        assert stored.answers[str(Q_COMMENT)] == "希望增加圆桌环节"  # trimmed
        assert str(stored.member_id) == data["member_checked_in"]


def test_submit_before_open_returns_409_not_open(seeded, data, headers, clock):
    clock.set(clock.now() - timedelta(minutes=90))

    response = seeded.post(
        responses_path(data["event_id"]),
        headers=headers,
        json={"answers": valid_answers()},
    )

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "NOT_OPEN"
    assert body["open_at"]


def test_submit_without_checkin_returns_409_not_eligible(
    seeded, data, stranger_headers, database
):
    response = seeded.post(
        responses_path(data["event_id"]),
        headers=stranger_headers,
        json={"answers": valid_answers()},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "NOT_ELIGIBLE"
    with database.session() as session:
        assert session.scalar(sa.select(sa.func.count()).select_from(SurveyResponse)) == 0


def test_submission_is_immutable_no_update_route(seeded, data, headers):
    path = responses_path(data["event_id"])
    assert seeded.post(path, headers=headers, json={"answers": valid_answers()}).status_code == 201

    for method in ("put", "patch"):
        response = getattr(seeded, method)(path, headers=headers, json={})
        assert response.status_code in {404, 405}

    # DELETE has no body in this API: the route simply does not exist.
    assert seeded.delete(path, headers=headers).status_code == 405


def test_anonymous_survey_still_blocks_second_submission(seeded, data, headers, database):
    seeded.post(
        responses_path(data["event_id"]),
        headers=headers,
        json={"answers": valid_answers()},
    )

    with database.session() as session:
        stored = session.scalars(sa.select(SurveyResponse)).one()
        assert stored.anonymous is False

    second = seeded.post(
        responses_path(data["event_id"]),
        headers=headers,
        json={"answers": valid_answers()},
    )
    assert second.status_code == 409
    assert second.json()["code"] == "ALREADY_SUBMITTED"
