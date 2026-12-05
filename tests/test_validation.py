"""validate_answers -> 422 body (acceptance criterion 4)."""

from __future__ import annotations

import sqlalchemy as sa

from mini_survey.models import SurveyResponse
from mini_survey.seed import Q_COMMENT, Q_OVERALL, Q_TOPICS, Q_VALUE, valid_answers


def responses_path(event_id: str) -> str:
    return f"/api/mini/events/{event_id}/survey/responses"


def submit(client, data, headers, answers):
    return client.post(
        responses_path(data["event_id"]), headers=headers, json={"answers": answers}
    )


def test_missing_required_questions_returns_422_with_each_question_id(
    seeded, data, headers, database
):
    """AC4: 必填题缺失返回 422，错误体逐题列出 question_id。"""
    answers = {str(Q_TOPICS): ["policy"]}  # overall and core_value are missing

    response = submit(seeded, data, headers, answers)

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["survey_id"] == data["survey_id"]
    assert [item["question_id"] for item in body["errors"]] == [str(Q_OVERALL), str(Q_VALUE)]
    assert [item["code"] for item in body["errors"]] == ["REQUIRED", "REQUIRED"]
    assert [item["question_code"] for item in body["errors"]] == ["overall", "core_value"]

    with database.session() as session:
        assert session.scalar(sa.select(sa.func.count()).select_from(SurveyResponse)) == 0


def test_all_required_missing_lists_three_questions(seeded, data, headers):
    response = submit(seeded, data, headers, {})

    assert response.status_code == 422
    ids = [item["question_id"] for item in response.json()["errors"]]
    # comment is optional, so exactly the three required questions are reported
    assert ids == [str(Q_OVERALL), str(Q_VALUE), str(Q_TOPICS)]


def test_invalid_option_reports_question_id(seeded, data, headers):
    answers = valid_answers()
    answers[str(Q_VALUE)] = "not-an-option"

    response = submit(seeded, data, headers, answers)

    assert response.status_code == 422
    errors = response.json()["errors"]
    assert [item["question_id"] for item in errors] == [str(Q_VALUE)]
    assert errors[0]["code"] == "INVALID_OPTION"


def test_wrong_type_for_multi_choice(seeded, data, headers):
    answers = valid_answers()
    answers[str(Q_TOPICS)] = "policy"

    response = submit(seeded, data, headers, answers)

    assert response.status_code == 422
    error = response.json()["errors"][0]
    assert error["question_id"] == str(Q_TOPICS)
    assert error["code"] == "INVALID_TYPE"


def test_rating_out_of_range(seeded, data, headers):
    answers = valid_answers()
    answers[str(Q_OVERALL)] = 9

    response = submit(seeded, data, headers, answers)

    assert response.status_code == 422
    error = response.json()["errors"][0]
    assert error["question_id"] == str(Q_OVERALL)
    assert error["code"] == "OUT_OF_RANGE"


def test_text_too_long(seeded, data, headers):
    answers = valid_answers()
    answers[str(Q_COMMENT)] = "长" * 201

    response = submit(seeded, data, headers, answers)

    assert response.status_code == 422
    error = response.json()["errors"][0]
    assert error["question_id"] == str(Q_COMMENT)
    assert error["code"] == "TOO_LONG"


def test_unknown_question_id_is_rejected(seeded, data, headers):
    answers = valid_answers()
    answers["11111111-2222-3333-4444-555555555555"] = "x"

    response = submit(seeded, data, headers, answers)

    assert response.status_code == 422
    unknown = [item for item in response.json()["errors"] if item["code"] == "UNKNOWN_QUESTION"]
    assert unknown and unknown[0]["question_id"] == "11111111-2222-3333-4444-555555555555"


def test_optional_question_may_be_blank(seeded, data, headers):
    answers = valid_answers()
    answers[str(Q_COMMENT)] = "   "

    response = submit(seeded, data, headers, answers)

    assert response.status_code == 201
    assert response.json()["answers_count"] == 3


def test_multiple_errors_are_all_reported(seeded, data, headers):
    answers = {
        str(Q_OVERALL): "five",          # INVALID_TYPE
        str(Q_VALUE): "nope",            # INVALID_OPTION
        str(Q_TOPICS): ["policy", "x"],  # INVALID_OPTION
    }

    response = submit(seeded, data, headers, answers)

    assert response.status_code == 422
    assert len(response.json()["errors"]) == 3
