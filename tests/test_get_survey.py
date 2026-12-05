"""GET /api/mini/events/{id}/survey - the five states (acceptance criterion 1)."""

from __future__ import annotations

import uuid
from datetime import timedelta

from mini_survey.models import Survey
from mini_survey.seed import SURVEY_ID, valid_answers

CONTACT_KEYS = {"phone", "mobile", "email", "wechat", "wechat_id", "openid", "unionid", "contact"}


def survey_path(event_id: str) -> str:
    return f"/api/mini/events/{event_id}/survey"


def test_not_checked_in_member_gets_not_eligible_without_questions(
    seeded, data, stranger_headers
):
    """AC1: 未签到用户 GET 返回 state=not_eligible 且响应中没有 questions 字段。"""
    response = seeded.get(survey_path(data["event_id"]), headers=stranger_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "not_eligible"
    assert "questions" not in body
    assert set(body) == {"state", "event_id"}


def test_checked_in_member_gets_available_survey_with_questions(seeded, data, headers):
    response = seeded.get(survey_path(data["event_id"]), headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == "available"
    assert body["survey_id"] == data["survey_id"]
    assert body["title"]
    assert body["intro"]
    assert body["anonymous"] is False
    assert body["close_at"]

    questions = body["questions"]
    assert [item["code"] for item in questions] == [
        "overall",
        "core_value",
        "next_topics",
        "comment",
    ]
    overall = questions[0]
    assert overall["type"] == "rating"
    assert overall["required"] is True
    assert overall["min_value"] == 1 and overall["max_value"] == 5
    single = questions[1]
    assert [option["value"] for option in single["options"]] == [
        "resources",
        "insight",
        "network",
        "followup",
    ]
    multi = questions[2]
    assert multi["min_selections"] == 1 and multi["max_selections"] == 3
    assert questions[3]["required"] is False


def test_before_open_returns_not_open_with_open_at(seeded, data, headers, clock):
    clock.set(clock.now() - timedelta(minutes=90))

    body = seeded.get(survey_path(data["event_id"]), headers=headers).json()

    assert body["state"] == "not_open"
    assert body["open_at"]
    assert "questions" not in body
    assert "title" not in body


def test_after_close_returns_closed(seeded, data, headers, clock):
    clock.advance(minutes=61)

    body = seeded.get(survey_path(data["event_id"]), headers=headers).json()

    assert body["state"] == "closed"
    assert body["close_at"]
    assert "questions" not in body


def test_submitted_state_after_success(seeded, data, headers):
    created = seeded.post(
        survey_path(data["event_id"]) + "/responses",
        headers=headers,
        json={"answers": valid_answers()},
    )
    assert created.status_code == 201

    body = seeded.get(survey_path(data["event_id"]), headers=headers).json()

    assert body["state"] == "submitted"
    assert body["submitted_at"]
    assert "questions" not in body


def test_draft_survey_is_not_visible(seeded, data, headers, database):
    with database.session() as session:
        survey = session.get(Survey, SURVEY_ID)
        survey.status = "draft"
        session.commit()

    body = seeded.get(survey_path(data["event_id"]), headers=headers).json()

    assert body["state"] == "not_eligible"
    assert "questions" not in body


def test_unknown_event_returns_404(seeded, headers):
    response = seeded.get(survey_path(str(uuid.uuid4())), headers=headers)

    assert response.status_code == 404
    assert response.json()["code"] == "EVENT_NOT_FOUND"


def test_malformed_event_id_returns_404(seeded, headers):
    response = seeded.get(survey_path("not-a-uuid"), headers=headers)

    assert response.status_code == 404
    assert response.json()["code"] == "EVENT_NOT_FOUND"


def test_missing_member_identity_returns_401(seeded, data):
    response = seeded.get(survey_path(data["event_id"]))

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


def test_malformed_identity_header_returns_401(seeded, data):
    headers = {"X-Mini-Member-Id": "not-a-uuid"}

    response = seeded.get(survey_path(data["event_id"]), headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


def test_response_never_carries_contact_fields(seeded, data, headers):
    body = seeded.get(survey_path(data["event_id"]), headers=headers).json()

    assert CONTACT_KEYS.isdisjoint(body.keys())
    for question in body["questions"]:
        assert CONTACT_KEYS.isdisjoint(question.keys())
