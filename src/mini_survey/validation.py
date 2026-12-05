"""Answer validation (``validate_answers``).

The function is deliberately pure: it receives the survey questions and the raw
``{question_id: value}`` payload and returns a normalised answer map plus a list
of per-question errors.  The API layer turns the errors into the 422 body.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from .models import SurveyQuestion

Q_SINGLE = "single_choice"
Q_MULTI = "multi_choice"
Q_TEXT = "text"
Q_RATING = "rating"

SUPPORTED_TYPES = (Q_SINGLE, Q_MULTI, Q_TEXT, Q_RATING)

# Free-text answers always have a ceiling: a question without an explicit
# max_length still falls back to this many characters, so no answer sheet can
# push unbounded text into the table.
DEFAULT_MAX_TEXT_LENGTH = 2000

E_REQUIRED = "REQUIRED"
E_UNKNOWN_QUESTION = "UNKNOWN_QUESTION"
E_INVALID_TYPE = "INVALID_TYPE"
E_INVALID_OPTION = "INVALID_OPTION"
E_OUT_OF_RANGE = "OUT_OF_RANGE"
E_TOO_LONG = "TOO_LONG"
E_TOO_FEW_SELECTIONS = "TOO_FEW_SELECTIONS"
E_TOO_MANY_SELECTIONS = "TOO_MANY_SELECTIONS"


@dataclass(frozen=True)
class AnswerError:
    """One validation failure, tied to exactly one question."""

    question_id: str
    question_code: str
    code: str
    message: str
    seq: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "question_id": self.question_id,
            "question_code": self.question_code,
            "code": self.code,
            "message": self.message,
        }


@dataclass
class ValidationResult:
    """Normalised answers plus every error found (never stops at the first one)."""

    answers: dict[str, Any] = field(default_factory=dict)
    errors: list[AnswerError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def error_body(self) -> list[dict[str, Any]]:
        return [error.to_dict() for error in self.errors]


def is_blank(value: Any) -> bool:
    """A value the client did not really answer."""
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, (list, tuple, dict)) and len(value) == 0:
        return True
    return False


def _option_values(question: SurveyQuestion) -> list[str]:
    values: list[str] = []
    for option in question.options or []:
        if isinstance(option, dict) and "value" in option:
            values.append(str(option["value"]))
        else:
            values.append(str(option))
    return values


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text.lstrip("-").isdigit():
            return int(text)
    return None


def _check_question(
    question: SurveyQuestion, value: Any
) -> tuple[Any | None, AnswerError | None]:
    """Validate a single answer; returns ``(normalised_value, error)``."""

    if is_blank(value):
        if question.required:
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_REQUIRED,
                message=f"必填题未作答：{question.title}",
                seq=question.seq,
            )
        return None, None

    qtype = question.qtype

    if qtype == Q_TEXT:
        if not isinstance(value, str):
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_INVALID_TYPE,
                message="该题需要文本答案",
                seq=question.seq,
            )
        text = value.strip()
        limit = (
            question.max_length
            if question.max_length is not None
            else DEFAULT_MAX_TEXT_LENGTH
        )
        if len(text) > limit:
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_TOO_LONG,
                message=f"答案超过 {limit} 字上限",
                seq=question.seq,
            )
        return text, None

    if qtype == Q_SINGLE:
        if not isinstance(value, str):
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_INVALID_TYPE,
                message="单选题需要单个选项值",
                seq=question.seq,
            )
        allowed = _option_values(question)
        if value not in allowed:
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_INVALID_OPTION,
                message="选项不在该题允许范围内",
                seq=question.seq,
            )
        return value, None

    if qtype == Q_MULTI:
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_INVALID_TYPE,
                message="多选题需要字符串数组",
                seq=question.seq,
            )
        allowed = _option_values(question)
        picked = list(dict.fromkeys(value))
        if any(item not in allowed for item in picked):
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_INVALID_OPTION,
                message="选项不在该题允许范围内",
                seq=question.seq,
            )
        if question.min_selections is not None and len(picked) < question.min_selections:
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_TOO_FEW_SELECTIONS,
                message=f"至少选择 {question.min_selections} 项",
                seq=question.seq,
            )
        if question.max_selections is not None and len(picked) > question.max_selections:
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_TOO_MANY_SELECTIONS,
                message=f"最多选择 {question.max_selections} 项",
                seq=question.seq,
            )
        return picked, None

    if qtype == Q_RATING:
        number = _as_int(value)
        low = question.min_value if question.min_value is not None else 1
        high = question.max_value if question.max_value is not None else 5
        if number is None:
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_INVALID_TYPE,
                message="评分题需要整数",
                seq=question.seq,
            )
        if number < low or number > high:
            return None, AnswerError(
                question_id=str(question.id),
                question_code=question.code,
                code=E_OUT_OF_RANGE,
                message=f"评分需在 {low}-{high} 之间",
                seq=question.seq,
            )
        return number, None

    return None, AnswerError(
        question_id=str(question.id),
        question_code=question.code,
        code=E_INVALID_TYPE,
        message=f"题目类型 {qtype} 暂不支持提交",
        seq=question.seq,
    )


def validate_answers(
    questions: Sequence[SurveyQuestion],
    answers: Mapping[str, Any] | None,
) -> ValidationResult:
    """Validate a ``{question_id: value}`` payload against the survey questions.

    All questions are checked, so the 422 body lists every failing question_id
    instead of stopping at the first one.  Unknown question ids are reported too.
    """
    result = ValidationResult()
    payload: Mapping[str, Any] = answers or {}

    known: dict[str, SurveyQuestion] = {str(question.id): question for question in questions}

    for key, value in payload.items():
        if key not in known:
            result.errors.append(
                AnswerError(
                    question_id=str(key),
                    question_code="",
                    code=E_UNKNOWN_QUESTION,
                    message="question_id 不属于本问卷",
                    seq=10**6,
                )
            )

    for question in sorted(questions, key=lambda item: (item.seq, item.code)):
        qid = str(question.id)
        value = payload.get(qid)
        normalised, error = _check_question(question, value)
        if error is not None:
            result.errors.append(error)
            continue
        if normalised is not None:
            result.answers[qid] = normalised

    result.errors.sort(key=lambda item: (item.seq, item.question_code))
    return result


def required_question_ids(questions: Iterable[SurveyQuestion]) -> list[str]:
    return [str(question.id) for question in questions if question.required]

