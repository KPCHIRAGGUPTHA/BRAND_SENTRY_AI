"""Due dates, due-date overrides, reminder timing and filing status. Pure functions."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, List, Optional, Sequence, Tuple

from gst.rules.config import RuleRef, RulesConfig
from gst.rules.period import Period
from gst.rules.enums import DUE_DAY_KEY, Light, ReturnType


@dataclass(frozen=True)
class DueDateOverride:
    """A government extension of one return's due date, entered by an admin."""

    return_type: ReturnType
    period: Period
    due_date: date
    source_url: str

    def __post_init__(self) -> None:
        if not (self.source_url or "").strip():
            raise ValueError("A due-date override needs the source URL of the notification")


@dataclass(frozen=True)
class DueDate:
    return_type: ReturnType
    period: Period
    date: date
    statutory_date: date               # date before any override
    override_source_url: Optional[str]  # set when an override applied
    rule: RuleRef

    @property
    def overridden(self) -> bool:
        return self.override_source_url is not None


def due_date(
    rules: RulesConfig,
    return_type: ReturnType,
    period: Period,
    overrides: Iterable[DueDateOverride] = (),
) -> DueDate:
    """Due date of a monthly return: a fixed day of the following month, unless overridden.

    No automatic weekend/holiday shift (DECISIONS.md D16). If several overrides match, the latest
    date wins, since extensions only ever move a date later.
    """
    version = rules.version(DUE_DAY_KEY[return_type], period)
    statutory = period.next().day(int(version.value))
    matching = [o for o in overrides if o.return_type == return_type and o.period == period]
    if matching:
        chosen = max(matching, key=lambda o: o.due_date)
        return DueDate(return_type, period, chosen.due_date, statutory, chosen.source_url, RuleRef.of(version))
    return DueDate(return_type, period, statutory, statutory, None, RuleRef.of(version))


def reminder_dates(rules: RulesConfig, due: DueDate) -> List[Tuple[int, date]]:
    """(offset_days, send_date) pairs, earliest first, e.g. T-5, T-2, T-0."""
    offsets = sorted({int(o) for o in rules.product["reminder_offsets_days"]}, reverse=True)
    return [(o, due.date - timedelta(days=o)) for o in offsets]


def pending_reminder(
    rules: RulesConfig,
    due: DueDate,
    as_of: date,
    sent_offsets: Sequence[int] = (),
    filed: bool = False,
) -> Optional[int]:
    """The single reminder offset to send today, or None.

    If the daily job missed a day, only the most recent unsent reminder is sent (never a burst).
    Nothing is sent once the return is filed or the due date has passed.
    """
    if filed or as_of > due.date:
        return None
    reached = [o for o, send_on in reminder_dates(rules, due) if send_on <= as_of]
    if not reached:
        return None
    latest = min(reached)  # smallest offset = closest to the due date
    sent = {int(o) for o in sent_offsets}
    if latest in sent:
        return None
    return latest


@dataclass(frozen=True)
class FilingStatus:
    light: Light
    state: str                # FILED | FILED_LATE | UPCOMING | DUE_SOON | OVERDUE
    days_late: int            # > 0 only for FILED_LATE / OVERDUE
    days_left: Optional[int]  # set for UPCOMING / DUE_SOON


def filing_status(
    rules: RulesConfig, due: DueDate, filed_on: Optional[date], as_of: date
) -> FilingStatus:
    """Traffic light for one return.

    A late-filed return is green here (it is filed); its late fee is reported separately.
    """
    if filed_on is not None:
        late = max((filed_on - due.date).days, 0)
        return FilingStatus(Light.GREEN, "FILED_LATE" if late else "FILED", late, None)
    if as_of > due.date:
        return FilingStatus(Light.RED, "OVERDUE", (as_of - due.date).days, None)
    days_left = (due.date - as_of).days
    if days_left <= int(rules.product["due_soon_days"]):
        return FilingStatus(Light.YELLOW, "DUE_SOON", 0, days_left)
    return FilingStatus(Light.GREEN, "UPCOMING", 0, days_left)
