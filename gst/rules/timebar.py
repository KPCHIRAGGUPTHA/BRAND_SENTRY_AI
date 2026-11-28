"""3-year time bar on filing returns. Pure functions."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from gst.rules.due_dates import DueDate
from gst.rules.config import RuleRef, RulesConfig
from gst.rules.period import add_years
from gst.rules.enums import Light


@dataclass(frozen=True)
class TimeBarStatus:
    last_day_to_file: date
    days_left: int            # negative once the last day has passed
    expired: bool             # past the last day in law
    portal_blocking: bool     # expired AND the portal enforcement date has arrived
    light: Optional[Light]    # None = nothing to warn about
    rule: RuleRef


def time_bar_status(
    rules: RulesConfig, due: DueDate, filed_on: Optional[date], as_of: date
) -> Optional[TimeBarStatus]:
    """Time-bar warning for an unfiled return; None if it is already filed.

    Red when expired or within the red window, yellow within the yellow window, otherwise no warning.
    The bar counts from the actual due date (including any extension).
    """
    if filed_on is not None:
        return None
    version = rules.version("return_time_bar", due.period)
    spec = version.value
    last_day = add_years(due.date, int(spec["years"]))
    enforced_from = date.fromisoformat(str(spec["portal_enforced_from"]))
    days_left = (last_day - as_of).days
    expired = days_left < 0

    if expired or days_left <= int(rules.product["time_bar_red_within_days"]):
        light: Optional[Light] = Light.RED
    elif days_left <= int(rules.product["time_bar_yellow_within_days"]):
        light = Light.YELLOW
    else:
        light = None

    return TimeBarStatus(
        last_day_to_file=last_day,
        days_left=days_left,
        expired=expired,
        portal_blocking=expired and as_of >= enforced_from,
        light=light,
        rule=RuleRef.of(version),
    )
