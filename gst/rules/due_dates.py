"""Due dates, due-date overrides, reminder timing and filing status. Pure functions."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, List, Optional, Sequence

from gst.rules.config import RuleRef, RulesConfig
from gst.rules.period import Period, add_years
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

    No automatic weekend/holiday shift (DECISIONS.md D16, TODO-VERIFY in gst_rules.yaml). If several overrides match, the latest
    date wins, since extensions only ever move a date later.
    """
    if rules.value("due_date_weekend_holiday_shift", period):
        raise NotImplementedError(
            "gst_rules.yaml says due dates shift for weekends/holidays; that is not implemented. "
            "Enter the shifted dates as due-date overrides instead."
        )
    version = rules.version(DUE_DAY_KEY[return_type], period)
    statutory = period.next().day(int(version.value))
    matching = [o for o in overrides if o.return_type == return_type and o.period == period]
    if matching:
        chosen = max(matching, key=lambda o: o.due_date)
        return DueDate(return_type, period, chosen.due_date, statutory, chosen.source_url, RuleRef.of(version))
    return DueDate(return_type, period, statutory, statutory, None, RuleRef.of(version))


@dataclass(frozen=True)
class ReminderSlot:
    """One reminder, identified by its distance from the due date.

    days_from_due is negative before the due date (T-5 = -5), 0 on it, positive after (T+1 = 1).
    Store days_from_due to remember which reminders were sent.
    """

    days_from_due: int
    send_on: date

    @property
    def overdue(self) -> bool:
        return self.days_from_due > 0


def _fixed_slots(rules: RulesConfig) -> List[int]:
    before = {-int(o) for o in rules.product["reminder_offsets_days"]}
    after = {int(o) for o in rules.product["overdue_reminder_days"]}
    return sorted(before | after)


def _latest_slot_reached(rules: RulesConfig, days_from_due: int) -> Optional[int]:
    """Largest reminder slot <= days_from_due, including the weekly repeats after the last fixed one."""
    fixed = _fixed_slots(rules)
    reached = [s for s in fixed if s <= days_from_due]
    if not reached:
        return None
    last_fixed = fixed[-1]
    every = int(rules.product["overdue_repeat_every_days"])
    if days_from_due > last_fixed and every > 0:
        repeats = (days_from_due - last_fixed) // every
        if repeats:
            return last_fixed + repeats * every
    return reached[-1]


def reminder_schedule(rules: RulesConfig, due: DueDate, through: date) -> List[ReminderSlot]:
    """Every reminder slot from the first one up to and including `through`, earliest first.

    Default: T-5, T-2, T-0, then overdue T+1, T+3, T+7, then every 7 days until filed.
    """
    slots: List[ReminderSlot] = []
    fixed = _fixed_slots(rules)
    for s in fixed:
        send_on = due.date + timedelta(days=s)
        if send_on <= through:
            slots.append(ReminderSlot(s, send_on))
    every = int(rules.product["overdue_repeat_every_days"])
    if every > 0:
        s = fixed[-1] + every
        while due.date + timedelta(days=s) <= through:
            slots.append(ReminderSlot(s, due.date + timedelta(days=s)))
            s += every
    return slots


def pending_reminder(
    rules: RulesConfig,
    due: DueDate,
    as_of: date,
    sent_slots: Sequence[int] = (),
    filed: bool = False,
) -> Optional[ReminderSlot]:
    """The single reminder to send today, or None.

    - Nothing once the return is marked filed.
    - Overdue reminders continue weekly until it is filed, and stop once the 3-year time bar has
      passed (the return can no longer be filed; the time-bar warning takes over).
    - If the daily job missed days, only the most recent unsent slot is sent (never a burst).
    """
    if filed:
        return None
    bar = rules.version("return_time_bar", due.period).value
    if as_of > add_years(due.date, int(bar["years"])):
        return None
    latest = _latest_slot_reached(rules, (as_of - due.date).days)
    if latest is None or latest in {int(x) for x in sent_slots}:
        return None
    return ReminderSlot(latest, due.date + timedelta(days=latest))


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
