"""Late fee and interest estimates."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from gst.rules import (
    Period,
    ReturnType,
    RuleNotAvailable,
    TurnoverBand,
    due_date,
    interest_if_excess_itc_utilised,
    interest_on_late_payment,
    late_fee,
)

R1, R3B = ReturnType.GSTR1, ReturnType.GSTR3B
SMALL, MID, LARGE = TurnoverBand.UPTO_1_5CR, TurnoverBand.FROM_1_5CR_TO_5CR, TurnoverBand.ABOVE_5CR
DUE = date(2026, 11, 20)  # GSTR-3B for October 2026


@pytest.fixture
def due(rules):
    return due_date(rules, R3B, Period(2026, 10))


def days_after(n):
    return DUE + timedelta(days=n)


# --- Late fee ---------------------------------------------------------------

def test_filed_on_or_before_due_date_has_no_fee(rules, due):
    for filed in (DUE, DUE - timedelta(days=3)):
        fee = late_fee(rules, due, filed, date(2026, 12, 31), is_nil=False, turnover_band=SMALL)
        assert fee.total_paise == 0 and fee.days_late == 0 and not fee.capped


def test_one_day_late_is_rs_50_split_25_25(rules, due):
    fee = late_fee(rules, due, days_after(1), days_after(1), is_nil=False, turnover_band=SMALL)
    assert fee.days_late == 1
    assert fee.total_paise == 5000
    assert fee.by_head_paise == {"CGST": 2500, "SGST": 2500}


def test_nil_return_is_rs_20_per_day(rules, due):
    fee = late_fee(rules, due, days_after(3), days_after(3), is_nil=True, turnover_band=LARGE)
    assert fee.total_paise == 6000
    assert fee.by_head_paise == {"CGST": 3000, "SGST": 3000}


@pytest.mark.parametrize(
    "band, is_nil, days_just_below_cap, cap_paise",
    [
        (SMALL, False, 39, 200000),    # Rs 50 x 40 = Rs 2,000
        (MID, False, 99, 500000),      # Rs 50 x 100 = Rs 5,000
        (LARGE, False, 199, 1000000),  # Rs 50 x 200 = Rs 10,000
        (LARGE, True, 24, 50000),      # nil: Rs 20 x 25 = Rs 500 whatever the turnover
        (SMALL, True, 24, 50000),
    ],
)
def test_caps_by_turnover_band(rules, due, band, is_nil, days_just_below_cap, cap_paise):
    below = late_fee(rules, due, days_after(days_just_below_cap), DUE, is_nil, band)
    at = late_fee(rules, due, days_after(days_just_below_cap + 1), DUE, is_nil, band)
    way_over = late_fee(rules, due, days_after(1000), DUE, is_nil, band)
    assert below.total_paise < cap_paise and not below.capped
    assert at.total_paise == cap_paise and not at.capped
    assert way_over.total_paise == cap_paise and way_over.capped
    assert sum(way_over.by_head_paise.values()) == cap_paise


def test_unfiled_return_accrues_to_as_of(rules, due):
    fee = late_fee(rules, due, None, days_after(8), is_nil=False, turnover_band=SMALL)
    assert fee.days_late == 8 and fee.total_paise == 40000 and fee.still_accruing


def test_unfiled_but_capped_is_no_longer_accruing(rules, due):
    fee = late_fee(rules, due, None, days_after(60), is_nil=False, turnover_band=SMALL)
    assert fee.total_paise == 200000 and not fee.still_accruing


def test_unfiled_before_due_date_is_not_accruing(rules, due):
    fee = late_fee(rules, due, None, DUE - timedelta(days=2), is_nil=False, turnover_band=SMALL)
    assert fee.total_paise == 0 and not fee.still_accruing


def test_late_fee_counts_from_extended_due_date(rules):
    from gst.rules import DueDateOverride

    p = Period(2026, 3)
    ov = DueDateOverride(R3B, p, date(2026, 4, 21), "https://example.invalid/TODO-VERIFY")
    d = due_date(rules, R3B, p, [ov])
    assert late_fee(rules, d, date(2026, 4, 21), date(2026, 5, 1), False, SMALL).total_paise == 0
    assert late_fee(rules, d, date(2026, 4, 22), date(2026, 5, 1), False, SMALL).total_paise == 5000


def test_gstr1_late_fee_uses_its_own_rule(rules):
    d = due_date(rules, R1, Period(2026, 10))
    fee = late_fee(rules, d, date(2026, 11, 13), date(2026, 11, 13), False, SMALL)
    assert fee.days_late == 2 and fee.total_paise == 10000
    assert fee.rule.key == "gstr1_late_fee"
    assert fee.rule.verified is False


def test_turnover_band_accepts_string_value(rules, due):
    fee = late_fee(rules, due, days_after(500), DUE, False, "1_5cr_to_5cr")
    assert fee.cap_paise == 500000


def test_period_before_june_2021_regime_asks_ca(rules):
    d = due_date(rules, R3B, Period(2021, 5))
    with pytest.raises(RuleNotAvailable):
        late_fee(rules, d, date(2021, 7, 1), date(2021, 7, 1), False, SMALL)


# --- Interest: s.50(1) late payment -------------------------------------------

def test_interest_on_late_cash_payment(rules, due):
    # Rs 1,00,000 cash paid 30 days late at 18%: 100000 x 0.18 x 30/365 = Rs 1,479.452...
    est = interest_on_late_payment(rules, due, 10_000_000, days_after(30), date(2026, 12, 31))
    assert est.days == 30
    assert est.rate_pct == Decimal("18")
    assert est.day_count_basis == 365
    assert est.amount_paise == 147945
    assert est.conditional is None
    assert {r.key for r in est.rules} == {"interest_late_payment_rate_pct", "interest_day_count_basis"}


def test_interest_rounds_half_up_to_whole_paise(rules, due):
    # 1825 paise x 18% x 5/365 = exactly 4.5 paise -> 5 (half-up, not banker's 4).
    assert interest_on_late_payment(rules, due, 1825, days_after(5), DUE).amount_paise == 5


def test_no_interest_when_paid_on_time(rules, due):
    assert interest_on_late_payment(rules, due, 10_000_000, DUE, DUE).amount_paise == 0


def test_unpaid_tax_interest_accrues_to_as_of(rules, due):
    est = interest_on_late_payment(rules, due, 10_000_000, None, days_after(10))
    assert est.days == 10 and est.amount_paise == 49315  # 1,00,000 x 18% x 10/365 = Rs 493.15


def test_zero_cash_tax_means_zero_interest(rules, due):
    assert interest_on_late_payment(rules, due, 0, None, days_after(100)).amount_paise == 0


@pytest.mark.parametrize("bad, err", [(-1, ValueError), (100.5, TypeError), (Decimal("10"), TypeError), (True, TypeError)])
def test_interest_rejects_negative_or_non_paise_amounts(rules, due, bad, err):
    with pytest.raises(err):
        interest_on_late_payment(rules, due, bad, None, days_after(1))


# --- Interest: s.50(3) excess ITC, only if utilised ---------------------------

def test_excess_itc_interest_is_18pct_and_conditional(rules, due):
    # Rs 50,000 excess ITC utilised on filing day, 73 days ago: 50000 x 0.18 x 73/365 = Rs 1,800
    est = interest_if_excess_itc_utilised(rules, due, 5_000_000, DUE, days_after(73))
    assert est.rate_pct == Decimal("18")
    assert est.amount_paise == 180000
    assert est.conditional == "only_if_utilised"
    assert est.rules[0].key == "interest_excess_itc_utilised_rate_pct"


def test_excess_itc_interest_is_zero_before_utilisation(rules, due):
    est = interest_if_excess_itc_utilised(rules, due, 5_000_000, days_after(10), days_after(5))
    assert est.days == 0 and est.amount_paise == 0


def test_excess_itc_interest_rejects_negative(rules, due):
    with pytest.raises(ValueError):
        interest_if_excess_itc_utilised(rules, due, -100, DUE, DUE)
