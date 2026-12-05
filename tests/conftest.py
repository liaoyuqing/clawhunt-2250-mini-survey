"""Shared fixtures.

The suite runs on SQLite by default (fast, no services) and on a real
PostgreSQL 16 instance when MINI_SURVEY_TEST_DATABASE_URL is set - the same test
code, no dialect-specific branches:

    set MINI_SURVEY_TEST_DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:<port>/<db>
    python -m pytest -q
"""

from __future__ import annotations

import os

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool

from mini_survey.api import create_app
from mini_survey.clock import FrozenClock
from mini_survey.config import Settings
from mini_survey.db import Base, Database, build_engine
from mini_survey.fixtures import NOW_ANCHOR
from mini_survey.seed import seed

# 2026-03-18 10:00:00 UTC - one fixed instant for every test (frozen clock).
NOW = NOW_ANCHOR


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("MINI_SURVEY_TEST_DATABASE_URL")
    if url:
        eng = build_engine(url)
    else:
        eng = sa.create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            future=True,
        )
        Base.metadata.create_all(eng)
        yield eng
        eng.dispose()
        return

    # Real database: start from a clean slate, then create the schema.
    Base.metadata.drop_all(eng, checkfirst=True)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng, checkfirst=True)
    eng.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(engine):
    yield
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


@pytest.fixture()
def database(engine) -> Database:
    return Database(engine)


@pytest.fixture()
def clock() -> FrozenClock:
    return FrozenClock(NOW)


@pytest.fixture()
def app(database, clock):
    # The suite drives the app through the header identity, which is an
    # explicit opt-in (off by default in production, see test_auth.py).
    settings = Settings(database_url="sqlite://", allow_header_auth=True)
    return create_app(settings, database=database, clock=clock)


@pytest.fixture()
def client(app):
    # No context manager: the app lifespan would dispose the shared engine.
    return TestClient(app)


@pytest.fixture()
def data(database):
    with database.session() as session:
        return seed(session, NOW)


@pytest.fixture()
def seeded(client, data):
    """Client with the demo dataset already inserted."""
    return client


@pytest.fixture()
def headers(data):
    return {"X-Mini-Member-Id": data["member_checked_in"]}


@pytest.fixture()
def stranger_headers(data):
    return {"X-Mini-Member-Id": data["member_not_checked_in"]}
