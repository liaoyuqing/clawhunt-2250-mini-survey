"""Fictional fixtures - not real entities.

Every constant in this module is synthetic test/demo data: made-up org, site,
event, survey, questions and two demo members.  No real person, company, phone
number or member id is involved.  Production code never imports this module;
only ``mini_survey.seed`` (explicit ``--demo`` runs) and the test-suite do.

Why fixed UUIDs instead of random ones: they are derived from a fixed namespace
so every run prints the same ids, which lets the README, the acceptance script
output and the evidence logs be compared line by line.  They carry no meaning
and are not usable as credentials.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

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


def valid_answers() -> dict[str, object]:
    """A complete, valid answer sheet for the demo questions (fiction)."""
    return {
        str(Q_OVERALL): 5,
        str(Q_VALUE): "resources",
        str(Q_TOPICS): ["policy", "overseas"],
        str(Q_COMMENT): "场地动线可以再顺一些。",
    }
