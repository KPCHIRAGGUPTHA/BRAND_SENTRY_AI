"""Reminder message composition: running late fee, CA copy, formatting."""
from datetime import date

import pytest

from gst.branding import DISCLAIMER
from gst.notify.reminders import compose_reminder
from gst.rules import Period, ReturnType, TurnoverBand, due_date, pending_reminder
from gst.text.format import format_inr, period_label
from gst.text.i18n import t

OWNER, CA = "owner@example.test", "ca@example.test"


@pytest.fixture
def due(rules):
    return due_date(rules, ReturnType.GSTR3B, Period(2026, 10))  # due 20-11-2026


def message(rules, due, as_of, sent=(), ca=CA, band=TurnoverBand.UPTO_1_5CR, is_nil=False):
    slot = pending_reminder(rules, due, as_of, sent)
    assert slot is not None
    return compose_reminder(
        rules, due=due, slot=slot, as_of=as_of, business_name="Sri Ganesh Stores",
        owner_email=OWNER, turnover_band=band, is_nil=is_nil, ca_email=ca,
    )


def test_before_due_goes_to_owner_only(rules, due):
    m = message(rules, due, date(2026, 11, 15))
    assert m.to == (OWNER,) and m.cc == ()
    assert m.subject == "GSTR-3B for October 2026 is due on 20-11-2026"
    assert "5 day(s) left" in m.body and "₹50 a day" in m.body
    assert m.late_fee is None


def test_due_today_message(rules, due):
    m = message(rules, due, date(2026, 11, 20), sent=[-5, -2])
    assert m.subject == "GSTR-3B for October 2026 is due today"
    assert m.cc == ()


def test_overdue_t_plus_1_copies_ca_and_shows_fee(rules, due):
    m = message(rules, due, date(2026, 11, 21), sent=[-5, -2, 0])
    assert m.days_from_due == 1
    assert m.cc == (CA,)
    assert m.subject == "GSTR-3B for October 2026 is overdue by 1 day(s)"
    assert "Estimated late fee so far: ₹50." in m.body
    assert "It grows by ₹50 a day, up to ₹2,000." in m.body
    assert m.late_fee.total_paise == 5000


def test_overdue_weekly_shows_running_fee(rules, due):
    m = message(rules, due, date(2026, 12, 4), sent=[1, 3, 7])  # T+14
    assert m.days_from_due == 14
    assert "Estimated late fee so far: ₹700." in m.body


def test_overdue_capped_fee_message(rules, due):
    m = message(rules, due, date(2027, 1, 1), sent=[])  # T+42, 42 x 50 = 2,100 > cap 2,000
    assert "Estimated late fee so far: ₹2,000." in m.body
    assert "It has reached the maximum of ₹2,000." in m.body


def test_overdue_without_linked_ca_has_no_cc(rules, due):
    assert message(rules, due, date(2026, 11, 21), sent=[0], ca=None).cc == ()


def test_nil_return_overdue_uses_nil_rate(rules, due):
    m = message(rules, due, date(2026, 11, 23), sent=[1], is_nil=True)  # T+3
    assert "Estimated late fee so far: ₹60." in m.body
    assert "up to ₹500" in m.body


def test_messages_carry_disclaimer_and_mark_filed_hint(rules, due):
    m = message(rules, due, date(2026, 11, 21), sent=[0])
    assert DISCLAIMER in m.body
    assert "mark it as filed" in m.body


@pytest.mark.parametrize(
    "paise, text",
    [(0, "₹0"), (5000, "₹50"), (45004, "₹450.04"), (200000, "₹2,000"), (12345678, "₹1,23,456.78"),
     (1000000000, "₹1,00,00,000"), (-72000, "-₹720"), (5, "₹0.05")],
)
def test_format_inr_uses_indian_grouping(paise, text):
    assert format_inr(paise) == text


def test_period_label():
    assert period_label(Period(2026, 3)) == "March 2026"


def test_untranslated_locale_falls_back_to_english():
    assert t("return.GSTR1", "kn") == "GSTR-1"
    assert t("return.GSTR1", "xx") == "GSTR-1"
