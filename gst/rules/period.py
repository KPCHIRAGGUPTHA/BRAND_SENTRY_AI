"""Tax periods (one calendar month) and small date helpers. Pure, no I/O."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_PERIOD_RE = re.compile(r"^(\d{4})-(\d{2})$")
_MONTHS_IN_YEAR = 12


@dataclass(frozen=True, order=True)
class Period:
    """A monthly tax period, e.g. Period(2026, 10) for October 2026."""

    year: int
    month: int

    def __post_init__(self) -> None:
        if not 1 <= self.month <= _MONTHS_IN_YEAR:
            raise ValueError(f"Invalid month in period: {self.year}-{self.month}")

    @classmethod
    def parse(cls, text: str) -> "Period":
        match = _PERIOD_RE.match(text.strip()) if isinstance(text, str) else None
        if not match:
            raise ValueError(f"Period must look like YYYY-MM, got {text!r}")
        return cls(int(match.group(1)), int(match.group(2)))

    @classmethod
    def of(cls, day: date) -> "Period":
        return cls(day.year, day.month)

    def next(self) -> "Period":
        if self.month == _MONTHS_IN_YEAR:
            return Period(self.year + 1, 1)
        return Period(self.year, self.month + 1)

    def day(self, day_of_month: int) -> date:
        """The given day of this period's month."""
        return date(self.year, self.month, day_of_month)

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


def add_years(day: date, years: int) -> date:
    """Same calendar day `years` later; 29 Feb becomes 28 Feb in a non-leap year."""
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        return day.replace(year=day.year + years, day=day.day - 1)
