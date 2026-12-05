"""Identity handling: header identity is opt-in, production expects a gateway."""

from __future__ import annotations

from fastapi.testclient import TestClient

from mini_survey.api import create_app
from mini_survey.config import Settings


def survey_path(event_id: str) -> str:
    return f"/api/mini/events/{event_id}/survey"


def make_client(database, clock, **overrides) -> TestClient:
    settings = Settings(database_url="sqlite://", **overrides)
    return TestClient(create_app(settings, database=database, clock=clock))


def test_header_identity_is_disabled_by_default(database, clock, data, headers):
    """With the default settings the header is rejected, even when present."""

    strict = make_client(database, clock)
    response = strict.get(survey_path(data["event_id"]), headers=headers)
    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "IDENTITY_REQUIRES_GATEWAY"
    assert body["header_auth_enabled"] is False
    assert "登录网关" in body["message"]


def test_header_identity_rejected_without_header_too(database, clock, data):
    strict = make_client(database, clock)
    response = strict.get(survey_path(data["event_id"]))
    assert response.status_code == 401
    assert response.json()["code"] == "IDENTITY_REQUIRES_GATEWAY"


def test_header_identity_works_when_explicitly_enabled(database, clock, data, headers):
    client = make_client(database, clock, allow_header_auth=True)
    response = client.get(survey_path(data["event_id"]), headers=headers)
    assert response.status_code == 200
    assert response.json()["state"] == "available"


def test_missing_header_is_401_when_header_auth_is_enabled(database, clock, data):
    client = make_client(database, clock, allow_header_auth=True)
    response = client.get(survey_path(data["event_id"]))
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"


def test_malformed_header_is_401_when_header_auth_is_enabled(database, clock, data):
    client = make_client(database, clock, allow_header_auth=True)
    response = client.get(
        survey_path(data["event_id"]), headers={"X-Mini-Member-Id": "not-a-uuid"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHENTICATED"
