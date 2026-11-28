"""Time source. India has no daylight saving, so IST is a fixed UTC+05:30 offset (no tz database needed)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), "IST")


class Clock:
    def now_utc(self) -> datetime:
        """Naive UTC, as stored in the database."""
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def today_ist(self) -> date:
        return datetime.now(IST).date()


class FixedClock(Clock):
    """For tests and screenshots: a settable 'now'."""

    def __init__(self, now_utc: datetime):
        self.now = now_utc

    def now_utc(self) -> datetime:
        return self.now

    def today_ist(self) -> date:
        return (self.now.replace(tzinfo=timezone.utc).astimezone(IST)).date()

    def advance(self, **kwargs) -> None:
        self.now = self.now + timedelta(**kwargs)
