"""Run the four acceptance criteria end to end and print a machine-readable table.

This script is the reproduction entry point quoted in the README and in the
delivery note: it boots the real FastAPI application through an in-process ASGI
client (no TCP listener), seeds the fictional demo dataset and exercises exactly
the four acceptance criteria of the work package with a frozen clock.

Usage:
    python scripts/ac_scenarios.py            # SQLite in memory
    MINI_SURVEY_DATABASE_URL=... python scripts/ac_scenarios.py   # PostgreSQL 16

Exit code 0 = all four criteria pass, 1 = at least one failed.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mini_survey.api import create_app  # noqa: E402
from mini_survey.clock import FrozenClock  # noqa: E402
from mini_survey.config import Settings  # noqa: E402
from mini_survey.db import Base, Database, build_engine  # noqa: E402
from mini_survey.seed import NOW_ANCHOR, seed, valid_answers  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def fresh(database_url: str = "sqlite://"):
    """A clean database + app + demo dataset for one scenario."""
    engine = build_engine(database_url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    database = Database(engine)
    clock = FrozenClock(NOW_ANCHOR)
    # allow_header_auth is the explicit local-demo opt-in; production
    # resolves identity in the login gateway instead (see mini_survey.api).
    settings = Settings(
        database_url=database_url, event_sink="outbox", allow_header_auth=True
    )
    app = create_app(settings, database=database, clock=clock)
    client = TestClient(app)
    with database.session() as session:
        data = seed(session, NOW_ANCHOR)
    return client, database, clock, data


def record(ac: str, passed: bool, detail: str) -> None:
    RESULTS.append((ac, passed, detail))
    print(f"[{'PASS' if passed else 'FAIL'}] {ac}: {detail}")


def ac1() -> None:
    client, database, _clock, data = fresh()
    headers = {"X-Mini-Member-Id": data["member_not_checked_in"]}
    response = client.get(f"/api/mini/events/{data['event_id']}/survey", headers=headers)
    body = response.json()
    passed = (
        response.status_code == 200
        and body.get("state") == "not_eligible"
        and "questions" not in body
    )
    record(
        "AC1 not_eligible without questions",
        passed,
        f"status={response.status_code} state={body.get('state')!r} "
        f"keys={sorted(body)} body={json.dumps(body, ensure_ascii=False)}",
    )
    database.dispose()


def ac2() -> None:
    client, database, clock, data = fresh()
    clock.set(NOW_ANCHOR + timedelta(minutes=61))
    headers = {"X-Mini-Member-Id": data["member_checked_in"]}
    response = client.post(
        f"/api/mini/events/{data['event_id']}/survey/responses",
        headers=headers,
        json={"answers": valid_answers()},
    )
    body = response.json()
    passed = response.status_code == 409 and body.get("code") == "CLOSED"
    record(
        "AC2 submission after close_at",
        passed,
        f"clock={clock.now().isoformat()} status={response.status_code} "
        f"code={body.get('code')!r}",
    )
    database.dispose()


def ac3() -> None:
    client, database, _clock, data = fresh()
    headers = {"X-Mini-Member-Id": data["member_checked_in"]}
    url = f"/api/mini/events/{data['event_id']}/survey/responses"
    first = client.post(url, headers=headers, json={"answers": valid_answers()})
    second = client.post(url, headers=headers, json={"answers": valid_answers()})
    body = second.json()
    passed = (
        first.status_code == 201
        and second.status_code == 409
        and body.get("code") == "ALREADY_SUBMITTED"
    )
    record(
        "AC3 duplicate submission",
        passed,
        f"first_status={first.status_code} second_status={second.status_code} "
        f"code={body.get('code')!r} submitted_at={body.get('submitted_at')}",
    )
    database.dispose()


def ac4() -> None:
    client, database, _clock, data = fresh()
    headers = {"X-Mini-Member-Id": data["member_checked_in"]}
    response = client.post(
        f"/api/mini/events/{data['event_id']}/survey/responses",
        headers=headers,
        json={"answers": {}},
    )
    body = response.json()
    errors = body.get("errors") or []
    listed = [item.get("question_id") for item in errors]
    passed = (
        response.status_code == 422
        and body.get("code") == "VALIDATION_ERROR"
        and len(listed) == 3
        and all(listed)
    )
    record(
        "AC4 missing required answers",
        passed,
        f"status={response.status_code} code={body.get('code')!r} "
        f"question_ids={listed} error_codes={[item.get('code') for item in errors]}",
    )
    database.dispose()


def main() -> int:
    database_url = os.environ.get("MINI_SURVEY_DATABASE_URL", "sqlite://")
    print(f"database: {'postgresql' if database_url.startswith('postgresql') else 'sqlite'}")
    print(f"clock frozen at {NOW_ANCHOR.isoformat()}")
    print("-" * 78)
    for scenario in (ac1, ac2, ac3, ac4):
        scenario()
    print("-" * 78)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"RESULT: {passed}/{len(RESULTS)} acceptance criteria passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
