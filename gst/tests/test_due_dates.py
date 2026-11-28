"""Due dates, overrides, reminders and filing status."""
from datetime import date

import pytest

from gst.rules import (
    DueDateOverride,
    Light,
    Period,
    ReturnType,
    RuleNotAvailable,
    due_date,
    filing_status,
    pending_reminder,
    reminder_dates,
)
from gst.rules.period import add_years

R1, R3B = ReturnType.GSTR1, ReturnType.GSTR3B
OCT_2026 = Period(2026, 10)
# Placeholder: the real notification URL is TODO-VERIFY (Chirag supplying).
MARCH_2026_SOURCE = "https://example.invalid/TODO-VERIFY-march-2026-3b-extension"


# --- Period -----------------------------------------------------------------

def test_period_parse_and_str_round_trip():
    assert str(Period.parse("2026-03")) == "2026-03"
    assert Period.parse(" 2026-10 ") == OCT_2026


@pytest.mark.parametrize("bad", ["2026-13", "2026-00", "2026-1", "26-01", "2026/01", "", None])
def test_period_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        Period.parse(bad)


def test_period_next_rolls_over_the_year():
    assert Period(2026, 12).next() == Period(2027, 1)
    assert Period(2026, 1).next() == Period(2026, 2)


def test_period_ordering_and_of():
    assert Period(2025, 12) < Period(2026, 1)
    assert Period.of(date(2026, 11, 28)) == Period(2026, 11)


def test_add_years_handles_leap_day():
    assert add_years(date(2024, 2, 29), 3) == date(2027, 2, 28)
    assert add_years(date(2023, 11, 20), 3) == date(2026, 11, 20)


# --- Due dates --------------------------------------------------------------

def test_monthly_due_dates(rules):
    assert due_date(rules, R1, OCT_2026).date == date(2026, 11, 11)
    assert due_date(rules, R3B, OCT_2026).date == date(2026, 11, 20)


def test_december_period_is_due_in_january(rules):
    assert due_date(rules, R1, Period(2026, 12)).date == date(2027, 1, 11)
    assert due_date(rules, R3B, Period(2026, 12)).date == date(2027, 1, 20)


def test_due_date_does_not_shift_for_weekends(rules):
    # 20 Dec 2026 is a Sunday; GST due dates move only by notification (D16).
    assert date(2026, 12, 20).weekday() == 6
    assert due_date(rules, R3B, Period(2026, 11)).date == date(2026, 12, 20)


def test_override_applies_and_keeps_statutory_date(rules):
    ov = DueDateOverride(R3B, Period(2026, 3), date(2026, 4, 21), MARCH_2026_SOURCE)
    d = due_date(rules, R3B, Period(2026, 3), [ov])
    assert d.date == date(2026, 4, 21)
    assert d.statutory_date == date(2026, 4, 20)
    assert d.overridden and d.override_source_url == MARCH_2026_SOURCE


def test_override_only_affects_its_own_return_and_period(rules):
    ov = DueDateOverride(R3B, Period(2026, 3), date(2026, 4, 21), MARCH_2026_SOURCE)
    assert due_date(rules, R1, Period(2026, 3), [ov]).date == date(2026, 4, 11)
    assert due_date(rules, R3B, Period(2026, 4), [ov]).date == date(2026, 5, 20)
    assert not due_date(rules, R1, Period(2026, 3), [ov]).overridden


def test_latest_of_several_overrides_wins(rules):
    p = Period(2026, 3)
    ovs = [
        DueDateOverride(R3B, p, date(2026, 4, 25), "https://example.invalid/b"),
        DueDateOverride(R3B, p, date(2026, 4, 21), "https://example.invalid/a"),
    ]
    d = due_date(rules, R3B, p, ovs)
    assert d.date == date(2026, 4, 25)
    assert d.override_source_url == "https://example.invalid/b"


@pytest.mark.parametrize("url", ["", "   ", None])
def test_override_requires_a_source_url(url):
    with pytest.raises(ValueError, match="source URL"):
        DueDateOverride(R3B, Period(2026, 3), date(2026, 4, 21), url)


def test_gstr1_before_supported_period_asks_ca(rules):
    with pytest.raises(RuleNotAvailable):
        due_date(rules, R1, Period(2020, 12))


def test_due_date_carries_rule_reference(rules):
    ref = due_date(rules, R3B, OCT_2026).rule
    assert ref.key == "gstr3b_due_day"
    assert ref.verified is False


# --- Reminders --------------------------------------------------------------

def test_reminder_dates_are_t5_t2_t0(rules):
    d = due_date(rules, R3B, OCT_2026)
    assert reminder_dates(rules, d) == [
        (5, date(2026, 11, 15)),
        (2, date(2026, 11, 18)),
        (0, date(2026, 11, 20)),
    ]


@pytest.mark.parametrize(
    "as_of, sent, filed, expected",
    [
        (date(2026, 11, 14), [], False, None),     # before T-5
        (date(2026, 11, 15), [], False, 5),        # T-5
        (date(2026, 11, 15), [5], False, None),    # already sent
        (date(2026, 11, 17), [5], False, None),    # between reminders
        (date(2026, 11, 18), [5], False, 2),       # T-2
        (date(2026, 11, 20), [5, 2], False, 0),    # T-0
        (date(2026, 11, 20), [5, 2, 0], False, None),
        (date(2026, 11, 19), [], False, 2),        # cron missed T-5: only the latest is sent
        (date(2026, 11, 18), [], True, None),      # filed: no reminders
        (date(2026, 11, 21), [], False, None),     # past due: no reminder (overdue status instead)
    ],
)
def test_pending_reminder(rules, as_of, sent, filed, expected):
    d = due_date(rules, R3B, OCT_2026)
    assert pending_reminder(rules, d, as_of, sent, filed) == expected


# --- Filing status ----------------------------------------------------------

@pytest.mark.parametrize(
    "filed_on, as_of, light, state, days_late, days_left",
    [
        (None, date(2026, 11, 1), Light.GREEN, "UPCOMING", 0, 19),
        (None, date(2026, 11, 14), Light.GREEN, "UPCOMING", 0, 6),
        (None, date(2026, 11, 15), Light.YELLOW, "DUE_SOON", 0, 5),
        (None, date(2026, 11, 20), Light.YELLOW, "DUE_SOON", 0, 0),
        (None, date(2026, 11, 21), Light.RED, "OVERDUE", 1, None),
        (date(2026, 11, 20), date(2026, 11, 28), Light.GREEN, "FILED", 0, None),
        (date(2026, 11, 10), date(2026, 11, 28), Light.GREEN, "FILED", 0, None),
        (date(2026, 11, 23), date(2026, 11, 28), Light.GREEN, "FILED_LATE", 3, None),
    ],
)
def test_filing_status(rules, filed_on, as_of, light, state, days_late, days_left):
    d = due_date(rules, R3B, OCT_2026)
    s = filing_status(rules, d, filed_on, as_of)
    assert (s.light, s.state, s.days_late, s.days_left) == (light, state, days_late, days_left)


def test_filing_status_uses_overridden_date(rules):
    ov = DueDateOverride(R3B, Period(2026, 3), date(2026, 4, 21), MARCH_2026_SOURCE)
    d = due_date(rules, R3B, Period(2026, 3), [ov])
    assert filing_status(rules, d, None, date(2026, 4, 21)).state == "DUE_SOON"
    assert filing_status(rules, d, date(2026, 4, 21), date(2026, 5, 1)).state == "FILED"
