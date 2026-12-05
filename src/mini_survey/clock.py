"""Clock abstraction so time-window behaviour can be frozen in tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol


def utc(value: datetime) -> datetime:
    """Return an aware UTC datetime.

    SQLite hands back naive datetimes even for timezone-aware columns, so every
    comparison in this service goes through this helper.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class Clock(Protocol):
    def now(self) -> datetime:  # pragma: no cover - protocol definition
        ...


class SystemClock:
    """Wall clock in UTC."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FrozenClock:
    """Fixed instant, optionally advanced manually (time-freeze tests)."""

    def __init__(self, at: datetime) -> None:
        self._at = utc(at)

    def now(self) -> datetime:
        return self._at

    def advance(self, **kwargs: float) -> datetime:
        self._at = self._at + timedelta(**kwargs)
        return self._at

    def set(self, at: datetime) -> datetime:
        self._at = utc(at)
        return self._at


def clock_from_override(at: datetime | None) -> Clock:
    if at is None:
        return SystemClock()
    return FrozenClock(at)

