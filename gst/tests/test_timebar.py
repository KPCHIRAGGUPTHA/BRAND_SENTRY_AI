"""3-year time-bar warnings."""
from datetime import date

import pytest

from gst.rules import DueDateOverride, Light, Period, ReturnType, due_date, time_bar_status

R3B = ReturnType.GSTR3B
TODAY = date(2026, 11, 28)


def status(rules, period, as_of=TODAY, filed_on=None, overrides=()):
    return time_bar_status(rules, due_date(rules, R3B, period, overrides), filed_on, as_of)


def test_filed_return_has_no_time_bar_warning(rules):
    assert status(rules, Period(2023, 10), filed_on=date(2024, 1, 5)) is None


def test_expired_return_is_red_and_blocked_on_portal(rules):
    # Oct 2023 3B due 20 Nov 2023 -> last day 20 Nov 2026, which has passed.
    s = status(rules, Period(2023, 10))
    assert s.last_day_to_file == date(2026, 11, 20)
    assert s.days_left == -8
    assert s.expired and s.portal_blocking
    assert s.light == Light.RED


def test_last_day_itself_is_not_expired(rules):
    s = status(rules, Period(2023, 10), as_of=date(2026, 11, 20))
    assert s.days_left == 0 and not s.expired and s.light == Light.RED


@pytest.mark.parametrize(
    "period, days_left, light",
    [
        (Period(2023, 12), 53, Light.RED),      # last day 20 Jan 2027
        (Period(2024, 1), 84, Light.RED),       # last day 20 Feb 2027
        (Period(2024, 2), 112, Light.YELLOW),   # last day 20 Mar 2027
        (Period(2024, 4), 173, Light.YELLOW),   # last day 20 May 2027
        (Period(2024, 5), 204, None),           # last day 20 Jun 2027: no warning yet
        (Period(2026, 10), 1088, None),
    ],
)
def test_warning_windows(rules, period, days_left, light):
    s = status(rules, period)
    assert s.days_left == days_left
    assert s.light == light
    assert not s.expired


def test_window_boundaries_are_inclusive(rules):
    # Dec 2023 3B: last day 20 Jan 2027.
    last = date(2027, 1, 20)
    assert status(rules, Period(2023, 12), as_of=date.fromordinal(last.toordinal() - 90)).light == Light.RED
    assert status(rules, Period(2023, 12), as_of=date.fromordinal(last.toordinal() - 91)).light == Light.YELLOW
    assert status(rules, Period(2023, 12), as_of=date.fromordinal(last.toordinal() - 180)).light == Light.YELLOW
    assert status(rules, Period(2023, 12), as_of=date.fromordinal(last.toordinal() - 181)).light is None


def test_expired_before_portal_enforcement_is_not_blocking(rules):
    # May 2022 3B: due 20 Jun 2022, last day 20 Jun 2025, before the assumed enforcement date 1 Aug 2025.
    s = status(rules, Period(2022, 5), as_of=date(2025, 7, 25))
    assert s.expired and not s.portal_blocking and s.light == Light.RED
    s_after = status(rules, Period(2022, 5), as_of=date(2025, 8, 1))
    assert s_after.portal_blocking


def test_time_bar_counts_from_extended_due_date(rules):
    p = Period(2026, 3)
    ov = DueDateOverride(R3B, p, date(2026, 4, 21), "https://example.invalid/TODO-VERIFY")
    s = status(rules, p, overrides=[ov])
    assert s.last_day_to_file == date(2029, 4, 21)


def test_time_bar_reports_unverified_rule(rules):
    s = status(rules, Period(2023, 10))
    assert s.rule.key == "return_time_bar" and s.rule.verified is False
