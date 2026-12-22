"""Injectable clock abstraction for deterministic order status simulation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Protocol


class Clock(Protocol):
    """Clock interface returning timezone-aware UTC datetimes."""

    def now(self) -> datetime: ...


class SystemClock:
    """Production clock using real UTC wall-clock time."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class ManualClock:
    """Deterministic controllable clock for automated tests."""

    def __init__(self, initial: datetime | None = None) -> None:
        self._now = initial or datetime.now(timezone.utc)

    def now(self) -> datetime:
        return self._now

    def advance(self, *, seconds: int = 0, minutes: int = 0) -> datetime:
        self._now = self._now + timedelta(seconds=seconds, minutes=minutes)
        return self._now
