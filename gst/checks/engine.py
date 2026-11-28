"""Runs every check that the available inputs allow and builds the month's traffic-light report.

Deterministic and pure: no LLM, no I/O, no clock (as_of is passed in).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional, Sequence, Tuple

from gst.checks.findings import CHECK_ORDER, CheckReport, Finding, worst
from gst.checks.invoices import check_invoices
from gst.checks.returns import (
    SOURCE_GSTR1,
    SOURCE_SALES_REGISTER,
    check_hard_lock,
    check_itc,
    check_outward,
    check_reverse_charge,
    outward_tax_from_sales,
)
from gst.checks.status import check_return_status
from gst.model import Document, Gstr1Figures, Gstr2b, Gstr3bFigures
from gst.rules import DueDateOverride, Light, Period, ReturnType, RulesConfig, TurnoverBand, due_date


# Parts of GSTR-3B that v1 never compares (D21): imports 4A(1)/(2), inward RCM ITC 4A(3), ISD 4A(4).
NOT_IN_V1 = ("ITC_IMPORTS", "ITC_INWARD_RCM", "ITC_ISD")


@dataclass(frozen=True)
class BusinessProfile:
    name: str
    gstin: str
    turnover_band: TurnoverBand


@dataclass
class MonthInputs:
    """Any subset may be missing; checks that need a missing input are reported as skipped."""

    period: Period
    sales: Optional[Sequence[Document]] = None
    purchases: Optional[Sequence[Document]] = None
    gstr2b: Optional[Gstr2b] = None
    gstr1: Optional[Gstr1Figures] = None
    gstr3b: Optional[Gstr3bFigures] = None
    gstr1_filed_on: Optional[date] = None
    gstr3b_filed_on: Optional[date] = None
    gstr1_is_nil: bool = False
    gstr3b_is_nil: bool = False
    overrides: Tuple[DueDateOverride, ...] = field(default_factory=tuple)

    def available(self) -> List[str]:
        names = {
            "sales_register": self.sales is not None,
            "purchase_register": self.purchases is not None,
            "gstr2b": self.gstr2b is not None,
            "gstr1": self.gstr1 is not None,
            "gstr3b": self.gstr3b is not None,
        }
        return sorted(k for k, v in names.items() if v)


def run_checks(rules: RulesConfig, business: BusinessProfile, inputs: MonthInputs, as_of: date, locale: str = "en") -> CheckReport:
    findings: List[Finding] = []
    skipped: List[dict] = []
    match_summary = None
    period = inputs.period

    # C1 (+ C7 outward head mismatch, + RCM liability) and C5
    if inputs.gstr3b is not None and (inputs.gstr1 is not None or inputs.sales is not None):
        if inputs.gstr1 is not None:
            source, kind = inputs.gstr1.outward_liability, SOURCE_GSTR1
        else:
            source, kind = outward_tax_from_sales(inputs.sales), SOURCE_SALES_REGISTER
        c1 = check_outward(rules, source, kind, inputs.gstr3b)
        findings += c1
        lock = check_hard_lock(rules, period, c1, gstr3b_filed=inputs.gstr3b_filed_on is not None)
        if lock:
            findings.append(lock)
    else:
        missing = [] if inputs.gstr3b is not None else ["gstr3b"]
        if inputs.gstr1 is None and inputs.sales is None:
            missing.append("gstr1|sales_register")
        skipped += [{"check_id": "C1", "missing": missing}, {"check_id": "C5", "missing": missing}]

    if inputs.gstr3b is not None and inputs.purchases is not None:
        findings += check_reverse_charge(rules, inputs.purchases, inputs.gstr3b)

    # C2 (+ C7 ITC head mismatch)
    if inputs.gstr3b is not None and inputs.gstr2b is not None:
        due_3b = due_date(rules, ReturnType.GSTR3B, period, inputs.overrides)
        findings += check_itc(rules, inputs.gstr2b, inputs.gstr3b, due_3b, inputs.gstr3b_filed_on, as_of)
    else:
        skipped.append({"check_id": "C2", "missing": [n for n, v in (("gstr2b", inputs.gstr2b), ("gstr3b", inputs.gstr3b)) if v is None]})

    # C3, C4 (+ C7 invoice head mismatch)
    if inputs.purchases is not None and inputs.gstr2b is not None:
        inv, result = check_invoices(rules, inputs.purchases, inputs.gstr2b, period=period,
                                     business_name=business.name, business_gstin=business.gstin, locale=locale)
        findings += inv
        match_summary = result.summary()
    else:
        missing = [n for n, v in (("gstr2b", inputs.gstr2b), ("purchase_register", inputs.purchases)) if v is None]
        skipped += [{"check_id": "C3", "missing": missing}, {"check_id": "C4", "missing": missing}]

    # C6 always runs.
    for rtype, filed, nil in ((ReturnType.GSTR1, inputs.gstr1_filed_on, inputs.gstr1_is_nil),
                              (ReturnType.GSTR3B, inputs.gstr3b_filed_on, inputs.gstr3b_is_nil)):
        findings += check_return_status(rules, rtype, period, filed, as_of, is_nil=nil,
                                        turnover_band=business.turnover_band, overrides=inputs.overrides)

    # What was NOT checked, so a green month is never misleading: skipped checks (with what to
    # upload), then parts of the return v1 doesn't compare at all.
    not_checked = [{"id": s["check_id"], "reason": "missing_input", "upload": s["missing"]} for s in skipped]
    if inputs.purchases is None and inputs.gstr3b is not None and inputs.gstr3b.inward_reverse_charge.total:
        not_checked.append({"id": "C1_RCM", "reason": "missing_input", "upload": ["purchase_register"]})
    not_checked += [{"id": scope, "reason": "not_in_v1"} for scope in NOT_IN_V1]

    findings.sort(key=lambda f: (CHECK_ORDER.index(f.check_id), f.code))
    overall = worst(f.light for f in findings)
    if {"C1", "C2"} <= {s["check_id"] for s in skipped}:
        overall = worst([overall, Light.YELLOW])  # we couldn't check the two notice risks
    return CheckReport(
        period=str(period),
        as_of=as_of.isoformat(),
        rules_version=rules.rules_version,
        overall=overall,
        findings=findings,
        not_checked=not_checked,
        inputs_used=inputs.available(),
        match_summary=match_summary,
    )
