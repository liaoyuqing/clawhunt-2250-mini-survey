"""Demo dataset loader (explicit ``--demo`` only).

The rows are fictional fixtures (see ``mini_survey.fixtures``); production
never imports this module and the CLI refuses to run without ``--demo``.

Run:

    python -m mini_survey.seed --demo

It creates the schema if needed, seeds one event with two members (one checked
in, one not) and a published survey with four questions, then prints the ids.
"""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from .config import load_settings
from .db import Base, Database, build_engine
from .fixtures import (
    CREATOR_ID,
    EVENT_ID,
    MEMBER_CHECKED_IN,
    MEMBER_NOT_CHECKED_IN,
    NOW_ANCHOR,
    NS,
    ORG_ID,
    Q_COMMENT,
    Q_OVERALL,
    Q_TOPICS,
    Q_VALUE,
    QUESTIONS,
    SITE_ID,
    SURVEY_ID,
    valid_answers,
)
from .models import (
    CHECKIN_VALID,
    SURVEY_PUBLISHED,
    Event,
    EventCheckin,
    Survey,
    SurveyQuestion,
)

# Re-exported for callers that imported the ids from this module historically.
__all__ = [
    "NS",
    "NOW_ANCHOR",
    "ORG_ID",
    "SITE_ID",
    "CREATOR_ID",
    "EVENT_ID",
    "SURVEY_ID",
    "MEMBER_CHECKED_IN",
    "MEMBER_NOT_CHECKED_IN",
    "Q_OVERALL",
    "Q_VALUE",
    "Q_TOPICS",
    "Q_COMMENT",
    "QUESTIONS",
    "seed",
    "valid_answers",
    "main",
]


def seed(
    session: Session,
    now: datetime | None = None,
    *,
    anonymous: bool = False,
    open_offset_minutes: int = -60,
    close_offset_minutes: int = 60,
) -> dict[str, object]:
    """Insert the demo rows; idempotent because the fixture ids are fixed."""
    moment = now or datetime.now(timezone.utc)

    event = Event(
        id=EVENT_ID,
        org_id=ORG_ID,
        site_id=SITE_ID,
        created_by=CREATOR_ID,
        title="年终会员交流日（虚构示例）",
        status="published",
        starts_at=moment - timedelta(hours=4),
        ends_at=moment - timedelta(minutes=30),
        created_at=moment - timedelta(days=7),
        updated_at=moment - timedelta(days=7),
    )
    session.merge(event)

    session.merge(
        EventCheckin(
            id=uuid.uuid5(NS, "checkin:demo-a"),
            org_id=ORG_ID,
            site_id=SITE_ID,
            created_by=CREATOR_ID,
            event_id=EVENT_ID,
            member_id=MEMBER_CHECKED_IN,
            status=CHECKIN_VALID,
            checked_in_at=moment - timedelta(hours=3),
            channel="onsite_qr",
        )
    )

    survey = Survey(
        id=SURVEY_ID,
        org_id=ORG_ID,
        site_id=SITE_ID,
        created_by=CREATOR_ID,
        event_id=EVENT_ID,
        title="会后问卷（虚构示例）",
        intro="两分钟反馈，帮助我们打磨下一场活动。",
        status=SURVEY_PUBLISHED,
        anonymous=anonymous,
        version=1,
        open_at=moment + timedelta(minutes=open_offset_minutes),
        close_at=moment + timedelta(minutes=close_offset_minutes),
        published_at=moment - timedelta(minutes=120),
    )
    session.merge(survey)

    for item in QUESTIONS:
        session.merge(
            SurveyQuestion(
                id=item["id"],
                org_id=ORG_ID,
                site_id=SITE_ID,
                created_by=CREATOR_ID,
                survey_id=SURVEY_ID,
                code=item["code"],
                seq=item["seq"],
                qtype=item["qtype"],
                title=item["title"],
                required=item["required"],
                options=item.get("options"),
                min_selections=item.get("min_selections"),
                max_selections=item.get("max_selections"),
                min_value=item.get("min_value"),
                max_value=item.get("max_value"),
                max_length=item.get("max_length"),
            )
        )
    session.commit()

    return {
        "org_id": str(ORG_ID),
        "site_id": str(SITE_ID),
        "event_id": str(EVENT_ID),
        "survey_id": str(SURVEY_ID),
        "member_checked_in": str(MEMBER_CHECKED_IN),
        "member_not_checked_in": str(MEMBER_NOT_CHECKED_IN),
        "questions": {item["code"]: str(item["id"]) for item in QUESTIONS},
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m mini_survey.seed",
        description="Load the fictional demo dataset into MINI_SURVEY_DATABASE_URL.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="required: load the fictional demo rows (no production data is touched)",
    )
    args = parser.parse_args(argv)
    if not args.demo:
        parser.error(
            "refusing to seed without --demo; this importer exists only for local demos"
        )

    settings = load_settings()
    database = Database(build_engine(settings.database_url, echo=settings.sql_echo))
    Base.metadata.create_all(bind=database.engine)
    with database.session() as session:
        ids = seed(session)
    print(json.dumps(ids, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
