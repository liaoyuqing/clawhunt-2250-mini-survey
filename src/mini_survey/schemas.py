"""Request/response models."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class QuestionOptionOut(BaseModel):
    value: str
    label: str


class QuestionOut(BaseModel):
    question_id: str
    code: str
    seq: int
    type: str
    title: str
    required: bool
    options: list[QuestionOptionOut] | None = None
    min_selections: int | None = None
    max_selections: int | None = None
    min_value: int | None = None
    max_value: int | None = None
    max_length: int | None = None
    help_text: str | None = None


class SurveyViewOut(BaseModel):
    """GET /api/mini/events/{id}/survey response.

    Rendered with exclude_none so a non-available state really has no questions
    key at all (not null, not an empty list).
    """

    state: str
    event_id: str
    survey_id: str | None = None
    title: str | None = None
    intro: str | None = None
    questions: list[QuestionOut] | None = None
    open_at: datetime | None = None
    close_at: datetime | None = None
    anonymous: bool | None = None
    submitted_at: datetime | None = None


class SubmitRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    answers: dict[str, Any] = Field(default_factory=dict)


class SubmitResponseOut(BaseModel):
    response_id: str
    survey_id: str
    event_id: str
    submitted_at: datetime
    anonymous: bool
    answers_count: int


class HealthOut(BaseModel):
    status: str
    service: str
    database: str
