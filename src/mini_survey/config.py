"""Runtime configuration.

Every value is read from environment variables (the platform-wide rule for this
project).  Nothing is hard-coded and no secret ever lives in the repository.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone


def _env(name: str, default: str | None = None) -> str | None:
    raw = os.environ.get(name)
    if raw is None:
        return default
    raw = raw.strip()
    return raw if raw else default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = _env(name)
    if raw is None:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def _env_datetime(name: str) -> datetime | None:
    raw = _env(name)
    if raw is None:
        return None
    value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Settings:
    """Immutable settings snapshot for one process."""

    database_url: str
    sql_echo: bool = False
    event_sink: str = "outbox"
    auto_create_schema: bool = False
    clock_override: datetime | None = None
    service_name: str = "mini-survey"

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


def load_settings() -> Settings:
    """Build settings from the environment.

    MINI_SURVEY_DATABASE_URL   SQLAlchemy URL (default: local sqlite file)
    MINI_SURVEY_SQL_ECHO       "true" logs SQL
    MINI_SURVEY_EVENT_SINK     outbox | log | none  (default outbox)
    MINI_SURVEY_AUTO_CREATE_SCHEMA  dev-only create_all on startup
    MINI_SURVEY_CLOCK          ISO-8601 instant used instead of wall clock
    """
    settings = Settings(
        database_url=_env("MINI_SURVEY_DATABASE_URL", "sqlite:///./mini_survey.db"),
        sql_echo=_env_bool("MINI_SURVEY_SQL_ECHO", False),
        event_sink=(_env("MINI_SURVEY_EVENT_SINK", "outbox") or "outbox").lower(),
        auto_create_schema=_env_bool("MINI_SURVEY_AUTO_CREATE_SCHEMA", False),
        clock_override=_env_datetime("MINI_SURVEY_CLOCK"),
        service_name=_env("MINI_SURVEY_SERVICE_NAME", "mini-survey") or "mini-survey",
    )
    if settings.event_sink not in {"outbox", "log", "none"}:
        raise ValueError(
            "MINI_SURVEY_EVENT_SINK must be one of outbox/log/none, got "
            + settings.event_sink
        )
    return settings

