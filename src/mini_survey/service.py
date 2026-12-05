"""Eligibility resolution and submission - the domain core.

Check order (documented in README and docs/api.md):

  1. event does not exist                      -> 404 EVENT_NOT_FOUND
  2. no check-in record for the member         -> state not_eligible / 409 NOT_ELIGIBLE
  3. no survey, or survey status = draft       -> state not_eligible / 409 NOT_ELIGIBLE
  4. a response already exists                 -> state submitted   / 409 ALREADY_SUBMITTED
  5. survey administratively closed            -> state closed      / 409 CLOSED
  6. now < open_at                             -> state not_open    / 409 NOT_OPEN
  7. now >= close_at                           -> state closed      / 409 CLOSED
  8. otherwise                                 -> state available   / accept + 422 on answers
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .clock import utc
from .errors import ApiError, ErrorCode
from .events import (
    EVENT_SURVEY_SUBMITTED,
    TOPIC_SURVEY,
    EventBus,
    build_survey_submitted_payload,
)
from .models import (
    CHECKIN_VALID,
    SURVEY_CLOSED,
    SURVEY_PUBLISHED,
    Event,
    EventCheckin,
    Survey,
    SurveyQuestion,
    SurveyResponse,
)
from .schemas import QuestionOptionOut, QuestionOut, SubmitResponseOut, SurveyViewOut
from .validation import validate_answers

STATE_AVAILABLE = "available"
STATE_NOT_ELIGIBLE = "not_eligible"
STATE_NOT_OPEN = "not_open"
STATE_CLOSED = "closed"
STATE_SUBMITTED = "submitted"


@dataclass
class Resolution:
    """Everything the two endpoints need to know about one member/event pair."""

    state: str
    event: Event
    survey: Survey | None = None
    response: SurveyResponse | None = None
    questions: list[SurveyQuestion] = field(default_factory=list)


def get_event(session: Session, event_id: uuid.UUID) -> Event:
    event = session.get(Event, event_id)
    if event is None or event.deleted_at is not None:
        raise ApiError(404, ErrorCode.EVENT_NOT_FOUND, "活动不存在或已下线")
    return event


def active_checkin(
    session: Session, event_id: uuid.UUID, member_id: uuid.UUID
) -> EventCheckin | None:
    statement = (
        select(EventCheckin)
        .where(
            EventCheckin.event_id == event_id,
            EventCheckin.member_id == member_id,
            EventCheckin.deleted_at.is_(None),
            EventCheckin.status == CHECKIN_VALID,
        )
        .limit(1)
    )
    return session.scalars(statement).first()


def latest_survey(session: Session, event_id: uuid.UUID) -> Survey | None:
    """Highest version survey of the event (any status)."""
    statement = (
        select(Survey)
        .where(Survey.event_id == event_id, Survey.deleted_at.is_(None))
        .order_by(Survey.version.desc(), Survey.created_at.desc())
        .limit(1)
    )
    return session.scalars(statement).first()


def load_questions(session: Session, survey_id: uuid.UUID) -> list[SurveyQuestion]:
    statement = (
        select(SurveyQuestion)
        .where(
            SurveyQuestion.survey_id == survey_id,
            SurveyQuestion.deleted_at.is_(None),
        )
        .order_by(SurveyQuestion.seq, SurveyQuestion.code)
    )
    return list(session.scalars(statement))


def existing_response(
    session: Session, survey_id: uuid.UUID, member_id: uuid.UUID
) -> SurveyResponse | None:
    statement = (
        select(SurveyResponse)
        .where(
            SurveyResponse.survey_id == survey_id,
            SurveyResponse.member_id == member_id,
            SurveyResponse.deleted_at.is_(None),
        )
        .limit(1)
    )
    return session.scalars(statement).first()


def resolve(
    session: Session,
    event_id: uuid.UUID,
    member_id: uuid.UUID,
    now: datetime,
) -> Resolution:
    """Compute the state of the survey for one member (single source of truth)."""
    event = get_event(session, event_id)
    moment = utc(now)

    if active_checkin(session, event_id, member_id) is None:
        return Resolution(state=STATE_NOT_ELIGIBLE, event=event)

    survey = latest_survey(session, event_id)
    if survey is None or survey.status != SURVEY_PUBLISHED:
        # Draft questionnaires are not visible to members at all.
        if survey is not None and survey.status == SURVEY_CLOSED:
            return Resolution(state=STATE_CLOSED, event=event, survey=survey)
        return Resolution(state=STATE_NOT_ELIGIBLE, event=event, survey=survey)

    response = existing_response(session, survey.id, member_id)
    if response is not None:
        return Resolution(
            state=STATE_SUBMITTED, event=event, survey=survey, response=response
        )

    if moment < utc(survey.open_at):
        return Resolution(state=STATE_NOT_OPEN, event=event, survey=survey)

    if moment >= utc(survey.close_at):
        return Resolution(state=STATE_CLOSED, event=event, survey=survey)

    questions = load_questions(session, survey.id)
    return Resolution(
        state=STATE_AVAILABLE,
        event=event,
        survey=survey,
        questions=questions,
    )


def question_view(question: SurveyQuestion) -> QuestionOut:
    options = None
    if question.options:
        options = [
            QuestionOptionOut(
                value=str(option.get("value", "")),
                label=str(option.get("label", option.get("value", ""))),
            )
            for option in question.options
        ]
    return QuestionOut(
        question_id=str(question.id),
        code=question.code,
        seq=question.seq,
        type=question.qtype,
        title=question.title,
        required=question.required,
        options=options,
        min_selections=question.min_selections,
        max_selections=question.max_selections,
        min_value=question.min_value,
        max_value=question.max_value,
        max_length=question.max_length,
        help_text=question.help_text,
    )


def survey_view(resolution: Resolution) -> SurveyViewOut:
    """Map the resolution to the GET body; questions only when available."""
    survey = resolution.survey
    base = SurveyViewOut(
        state=resolution.state,
        event_id=str(resolution.event.id),
    )
    if resolution.state == STATE_NOT_ELIGIBLE:
        return base

    if resolution.state == STATE_NOT_OPEN:
        return base.model_copy(
            update={
                "survey_id": str(survey.id) if survey else None,
                "open_at": utc(survey.open_at) if survey else None,
                "close_at": utc(survey.close_at) if survey else None,
            }
        )

    if resolution.state == STATE_CLOSED:
        return base.model_copy(
            update={
                "survey_id": str(survey.id) if survey else None,
                "close_at": utc(survey.close_at) if survey else None,
            }
        )

    if resolution.state == STATE_SUBMITTED:
        return base.model_copy(
            update={
                "survey_id": str(survey.id) if survey else None,
                "submitted_at": (
                    utc(resolution.response.submitted_at) if resolution.response else None
                ),
            }
        )

    return base.model_copy(
        update={
            "survey_id": str(survey.id),
            "title": survey.title,
            "intro": survey.intro,
            "anonymous": bool(survey.anonymous),
            "open_at": utc(survey.open_at),
            "close_at": utc(survey.close_at),
            "questions": [question_view(item) for item in resolution.questions],
        }
    )


def submit_answers(
    session: Session,
    *,
    event_id: uuid.UUID,
    member_id: uuid.UUID,
    answers: Mapping[str, Any] | None,
    now: datetime,
    bus: EventBus,
    source: str = "mini_app",
) -> SubmitResponseOut:
    """Validate and persist one answer sheet, then publish survey.submitted."""
    moment = utc(now)
    resolution = resolve(session, event_id, member_id, moment)
    survey = resolution.survey

    if resolution.state == STATE_NOT_ELIGIBLE:
        raise ApiError(
            409,
            ErrorCode.NOT_ELIGIBLE,
            "当前用户不满足填写资格（需现场签到且问卷已发布）",
            {"event_id": str(event_id), "state": resolution.state},
        )

    if resolution.state == STATE_SUBMITTED:
        submitted_at = (
            utc(resolution.response.submitted_at) if resolution.response else None
        )
        raise ApiError(
            409,
            ErrorCode.ALREADY_SUBMITTED,
            "该问卷已提交，不能重复填写",
            {
                "event_id": str(event_id),
                "survey_id": str(survey.id) if survey else None,
                "submitted_at": submitted_at.isoformat() if submitted_at else None,
            },
        )

    if resolution.state == STATE_NOT_OPEN:
        raise ApiError(
            409,
            ErrorCode.NOT_OPEN,
            "问卷尚未开放",
            {
                "event_id": str(event_id),
                "survey_id": str(survey.id) if survey else None,
                "open_at": utc(survey.open_at).isoformat() if survey else None,
            },
        )

    if resolution.state == STATE_CLOSED:
        raise ApiError(
            409,
            ErrorCode.CLOSED,
            "问卷已截止",
            {
                "event_id": str(event_id),
                "survey_id": str(survey.id) if survey else None,
                "close_at": utc(survey.close_at).isoformat() if survey else None,
            },
        )

    assert survey is not None  # for type checkers; available implies a survey
    questions = resolution.questions
    result = validate_answers(questions, answers)
    if not result.ok:
        raise ApiError(
            422,
            ErrorCode.VALIDATION_ERROR,
            "答案校验未通过，请按错误列表逐题修正",
            {
                "event_id": str(event_id),
                "survey_id": str(survey.id),
                "errors": result.error_body(),
            },
        )

    response = SurveyResponse(
        org_id=survey.org_id,
        site_id=survey.site_id,
        created_by=member_id,
        survey_id=survey.id,
        event_id=event_id,
        member_id=member_id,
        anonymous=bool(survey.anonymous),
        submitted_at=moment,
        answers=result.answers,
        source=source,
    )
    session.add(response)
    try:
        session.flush()
    except IntegrityError:
        # Two taps in the same second: the partial unique index wins, and the
        # caller gets the same 409 the sequential path returns.
        session.rollback()
        raise ApiError(
            409,
            ErrorCode.ALREADY_SUBMITTED,
            "该问卷已提交，不能重复填写",
            {"event_id": str(event_id), "survey_id": str(survey.id)},
        ) from None

    payload = build_survey_submitted_payload(survey, response, questions)
    bus.publish(
        session,
        event_type=EVENT_SURVEY_SUBMITTED,
        topic=TOPIC_SURVEY,
        dedupe_key="survey.submitted:" + str(response.id),
        payload=payload,
        now=moment,
    )
    session.commit()

    return SubmitResponseOut(
        response_id=str(response.id),
        survey_id=str(survey.id),
        event_id=str(event_id),
        submitted_at=utc(response.submitted_at),
        anonymous=bool(response.anonymous),
        answers_count=len(result.answers),
    )


def export_rows(session: Session, survey_id: uuid.UUID) -> list[dict[str, Any]]:
    """Statistics export used by the workbench (stubbed consumer).

    Anonymous surveys never expose the member identity here, although the row
    itself keeps member_id for dedup and audit.
    """
    statement = (
        select(SurveyResponse)
        .where(
            SurveyResponse.survey_id == survey_id,
            SurveyResponse.deleted_at.is_(None),
        )
        .order_by(SurveyResponse.submitted_at)
    )
    rows: list[dict[str, Any]] = []
    for response in session.scalars(statement):
        rows.append(
            {
                "response_id": str(response.id),
                "survey_id": str(response.survey_id),
                "event_id": str(response.event_id),
                "submitted_at": utc(response.submitted_at).isoformat(),
                "anonymous": bool(response.anonymous),
                "member_id": None if response.anonymous else str(response.member_id),
                "answers": dict(response.answers),
            }
        )
    return rows
