"""Fictional demo dataset (no real person or company data).

Run:  python -m mini_survey.seed
It creates the schema if needed, seeds one event with two members (one checked
in, one not) and a published survey with four questions, then prints the ids.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from .config import load_settings
from .db import Base, Database, build_engine
from .models import (
    CHECKIN_VALID,
    SURVEY_PUBLISHED,
    Event,
    EventCheckin,
    Survey,
    SurveyQuestion,
)

# Fixed namespace so demo ids are stable between runs.
NS = uuid.UUID("0f0c4d9a-5b1e-4c47-9a1e-2c3b4d5e6f70")

# Anchor used by tests and the acceptance script (equals the frozen clock).
NOW_ANCHOR = datetime(2026, 3, 18, 10, 0, tzinfo=timezone.utc)

ORG_ID = uuid.uuid5(NS, "org:demo-space")
SITE_ID = uuid.uuid5(NS, "site:demo-space")
CREATOR_ID = uuid.uuid5(NS, "member:demo-staff")

EVENT_ID = uuid.uuid5(NS, "event:annual-meetup")
SURVEY_ID = uuid.uuid5(NS, "survey:annual-meetup:v1")

MEMBER_CHECKED_IN = uuid.uuid5(NS, "member:demo-a")
MEMBER_NOT_CHECKED_IN = uuid.uuid5(NS, "member:demo-b")

Q_OVERALL = uuid.uuid5(NS, "question:overall")
Q_VALUE = uuid.uuid5(NS, "question:value")
Q_TOPICS = uuid.uuid5(NS, "question:topics")
Q_COMMENT = uuid.uuid5(NS, "question:comment")

QUESTIONS = [
    {
        "id": Q_OVERALL,
        "code": "overall",
        "seq": 1,
        "qtype": "rating",
        "title": "整体满意度",
        "required": True,
        "min_value": 1,
        "max_value": 5,
    },
    {
        "id": Q_VALUE,
        "code": "core_value",
        "seq": 2,
        "qtype": "single_choice",
        "title": "本次活动的核心价值",
        "required": True,
        "options": [
            {"value": "resources", "label": "资源对接"},
            {"value": "insight", "label": "行业洞察"},
            {"value": "network", "label": "同圈交流"},
            {"value": "followup", "label": "后续合作"},
        ],
    },
    {
        "id": Q_TOPICS,
        "code": "next_topics",
        "seq": 3,
        "qtype": "multi_choice",
        "title": "希望后续增加的主题（最多三项）",
        "required": True,
        "options": [
            {"value": "policy", "label": "政策解读"},
            {"value": "capital", "label": "资本与融资"},
            {"value": "overseas", "label": "出海合规"},
            {"value": "talent", "label": "人才组织"},
            {"value": "digital", "label": "数字化"},
        ],
        "min_selections": 1,
        "max_selections": 3,
    },
    {
        "id": Q_COMMENT,
        "code": "comment",
        "seq": 4,
        "qtype": "text",
        "title": "其他建议（选填）",
        "required": False,
        "max_length": 200,
    },
]


def seed(
    session: Session,
    now: datetime | None = None,
    *,
    anonymous: bool = False,
    open_offset_minutes: int = -60,
    close_offset_minutes: int = 60,
) -> dict[str, object]:
    """Insert the demo rows; idempotent because ids are fixed."""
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


def valid_answers() -> dict[str, object]:
    return {
        str(Q_OVERALL): 5,
        str(Q_VALUE): "resources",
        str(Q_TOPICS): ["policy", "overseas"],
        str(Q_COMMENT): "场地动线可以再顺一些。",
    }


def main() -> None:
    settings = load_settings()
    database = Database(build_engine(settings.database_url, echo=settings.sql_echo))
    Base.metadata.create_all(bind=database.engine)
    with database.session() as session:
        ids = seed(session)
    print(json.dumps(ids, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
