"""Late fee and interest ESTIMATES. Pure functions; money in integer paise.

Every result carries the rule references used, so the UI can show
"estimate - your CA will confirm" and flag unverified values.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, Optional, Tuple

from gst.rules.due_dates import DueDate
from gst.rules.config import RuleRef, RulesConfig
from gst.rules.enums import LATE_FEE_KEY, TurnoverBand

_WHOLE_PAISE = Decimal("1")
_PERCENT = Decimal("100")


def _require_non_negative(name: str, amount_paise: int) -> None:
    if not isinstance(amount_paise, int) or isinstance(amount_paise, bool):
        raise TypeError(f"{name} must be integer paise")
    if amount_paise < 0:
        raise ValueError(f"{name} cannot be negative")


def _split_equally(total_paise: int, heads: Tuple[str, ...]) -> Dict[str, int]:
    """Split across heads; any leftover paise go to the first heads so the parts add up exactly."""
    share, leftover = divmod(total_paise, len(heads))
    return {h: share + (1 if i < leftover else 0) for i, h in enumerate(heads)}


@dataclass(frozen=True)
class LateFeeEstimate:
    days_late: int
    per_day_paise: int
    cap_paise: int
    total_paise: int
    by_head_paise: Dict[str, int]
    capped: bool
    still_accruing: bool  # True when the return is not yet filed
    rule: RuleRef


def late_fee(
    rules: RulesConfig,
    due: DueDate,
    filed_on: Optional[date],
    as_of: date,
    is_nil: bool,
    turnover_band: TurnoverBand,
) -> LateFeeEstimate:
    """Late fee for one return. Unfiled returns accrue up to `as_of`.

    Filing on the due date is on time; the day after is 1 day late.
    """
    version = rules.version(LATE_FEE_KEY[due.return_type], due.period)
    spec = version.value
    heads = tuple(spec["heads"])
    kind = "nil" if is_nil else "normal"
    per_day = int(spec["per_day_paise"][kind])
    cap = int(spec["cap_paise"]["nil" if is_nil else TurnoverBand(turnover_band).value])

    end = filed_on if filed_on is not None else as_of
    days_late = max((end - due.date).days, 0)
    uncapped = days_late * per_day
    total = min(uncapped, cap)
    return LateFeeEstimate(
        days_late=days_late,
        per_day_paise=per_day,
        cap_paise=cap,
        total_paise=total,
        by_head_paise=_split_equally(total, heads),
        capped=uncapped > cap,
        still_accruing=filed_on is None and days_late > 0 and total < cap,
        rule=RuleRef.of(version),
    )


@dataclass(frozen=True)
class InterestEstimate:
    principal_paise: int
    rate_pct: Decimal
    days: int
    day_count_basis: int
    amount_paise: int
    conditional: Optional[str]  # e.g. "only_if_utilised"
    rules: Tuple[RuleRef, ...]


def _simple_interest(principal_paise: int, rate_pct: Decimal, days: int, basis: int) -> int:
    amount = Decimal(principal_paise) * rate_pct / _PERCENT * Decimal(days) / Decimal(basis)
    return int(amount.quantize(_WHOLE_PAISE, rounding=ROUND_HALF_UP))


def interest_on_late_payment(
    rules: RulesConfig,
    due: DueDate,
    cash_tax_paise: int,
    paid_on: Optional[date],
    as_of: date,
) -> InterestEstimate:
    """s.50(1) interest on tax paid late, on the cash portion only. Unpaid tax accrues to `as_of`."""
    _require_non_negative("cash_tax_paise", cash_tax_paise)
    rate_v = rules.version("interest_late_payment_rate_pct", due.period)
    basis_v = rules.version("interest_day_count_basis", due.period)
    rate, basis = Decimal(str(rate_v.value)), int(basis_v.value)
    end = paid_on if paid_on is not None else as_of
    days = max((end - due.date).days, 0)
    return InterestEstimate(
        principal_paise=cash_tax_paise,
        rate_pct=rate,
        days=days,
        day_count_basis=basis,
        amount_paise=_simple_interest(cash_tax_paise, rate, days, basis),
        conditional=None,
        rules=(RuleRef.of(rate_v), RuleRef.of(basis_v)),
    )


def interest_if_excess_itc_utilised(
    rules: RulesConfig,
    due: DueDate,
    excess_itc_paise: int,
    utilised_from: date,
    as_of: date,
) -> InterestEstimate:
    """s.50(3) interest IF excess ITC was wrongly availed AND utilised.

    This is a what-if figure for C2. The primary C2 message is the DRC-01C notice risk; interest
    applies only if the excess ITC was actually used to pay tax. `utilised_from` is normally the
    date the 3B was filed (when the credit was set off).
    """
    _require_non_negative("excess_itc_paise", excess_itc_paise)
    rate_v = rules.version("interest_excess_itc_utilised_rate_pct", due.period)
    basis_v = rules.version("interest_day_count_basis", due.period)
    rate, basis = Decimal(str(rate_v.value)), int(basis_v.value)
    days = max((as_of - utilised_from).days, 0)
    return InterestEstimate(
        principal_paise=excess_itc_paise,
        rate_pct=rate,
        days=days,
        day_count_basis=basis,
        amount_paise=_simple_interest(excess_itc_paise, rate, days, basis),
        conditional="only_if_utilised",
        rules=(RuleRef.of(rate_v), RuleRef.of(basis_v)),
    )
