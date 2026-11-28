"""C6: due date, late fee and time-bar status for the month's two returns (from the M1 rules engine)."""
from __future__ import annotations

from datetime import date
from typing import Iterable, List, Optional

from gst.checks.findings import Finding
from gst.rules import (
    DueDateOverride,
    Period,
    ReturnType,
    RuleNotAvailable,
    RulesConfig,
    TurnoverBand,
    due_date,
    filing_status,
    late_fee,
    time_bar_status,
)


def check_return_status(
    rules: RulesConfig,
    return_type: ReturnType,
    period: Period,
    filed_on: Optional[date],
    as_of: date,
    *,
    is_nil: bool,
    turnover_band: TurnoverBand,
    overrides: Iterable[DueDateOverride] = (),
) -> List[Finding]:
    due = due_date(rules, return_type, period, overrides)
    status = filing_status(rules, due, filed_on, as_of)
    facts = {
        "return_type": return_type.value,
        "state": status.state,
        "filed_on": filed_on.isoformat() if filed_on else None,
        "due_date": due.date.isoformat(),
        "due_date_overridden": due.overridden,
        "days_late": status.days_late,
        "days_left": status.days_left,
    }
    rules_used = [due.rule]
    amount = 0
    try:
        fee = late_fee(rules, due, filed_on, as_of, is_nil=is_nil, turnover_band=turnover_band)
        amount = fee.total_paise
        facts.update(late_fee_paise=fee.total_paise, late_fee_capped=fee.capped, late_fee_still_accruing=fee.still_accruing)
        rules_used.append(fee.rule)
    except RuleNotAvailable:
        facts.update(late_fee_paise=None, late_fee_note="ask_ca")
    findings = [Finding("C6", "C6_FILING_STATUS", status.light, amount_paise=amount, facts=facts, rules=tuple(rules_used))]

    bar = time_bar_status(rules, due, filed_on, as_of)
    if bar is not None and bar.light is not None:
        findings.append(Finding("C6", "C6_TIME_BAR", bar.light, facts={
            "return_type": return_type.value,
            "last_day_to_file": bar.last_day_to_file.isoformat(),
            "days_left": bar.days_left,
            "portal_blocking": bar.portal_blocking,
        }, rules=(bar.rule,)))
    return findings
