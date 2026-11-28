"""Return-level checks: C1 outward liability, C1 reverse-charge liability, C2 ITC vs GSTR-2B, C5 hard-lock."""
from __future__ import annotations

from datetime import date
from typing import Iterable, List, Optional

from gst.checks.findings import Finding, gap_light, negative_heads_abs, percent, positive_heads
from gst.checks.heads import split_head_mismatch
from gst.model import Document, Gstr2b, Gstr3bFigures, ImsStatus, TaxAmounts
from gst.rules import DueDate, Light, Period, RuleRef, RulesConfig, interest_if_excess_itc_utilised

SOURCE_GSTR1, SOURCE_SALES_REGISTER = "gstr1", "sales_register"
HARD_LOCK_TRIGGERS = ("C1_OUTWARD_GAP", "C7_OUTWARD_HEAD_MISMATCH")


def _tolerance(rules: RulesConfig) -> int:
    return int(rules.product["aggregate_rounding_tolerance_paise"])


def outward_tax_from_sales(docs: Iterable[Document]) -> TaxAmounts:
    """Outward liability from a sales register: invoices + debit notes - credit notes.
    Supplies where the recipient pays tax (reverse charge) are not the supplier's liability."""
    return TaxAmounts.sum(d.signed_tax for d in docs if not d.reverse_charge)


def rcm_tax_from_purchases(docs: Iterable[Document]) -> TaxAmounts:
    return TaxAmounts.sum(d.signed_tax for d in docs if d.reverse_charge)


def available_itc_from_2b(gstr2b: Gstr2b) -> TaxAmounts:
    """ITC GSTR-2B makes available for Table 4A(5): non-RCM rows accepted in IMS (incl. deemed)."""
    return TaxAmounts.sum(
        d.available_itc for d in gstr2b.documents if not d.reverse_charge and d.ims_status is ImsStatus.ACCEPTED
    )


def check_outward(rules: RulesConfig, source_tax: TaxAmounts, source_kind: str, gstr3b: Gstr3bFigures) -> List[Finding]:
    """C1: outward tax per GSTR-1 (or the sales register) vs GSTR-3B 3.1(a)+(b). Under-reporting -> DRC-01B risk."""
    base = source_tax.total
    split = split_head_mismatch(source_tax - gstr3b.outward_liability, _tolerance(rules))
    findings: List[Finding] = []
    if split.shifted_paise:
        reported = "CGST+SGST" if split.positive_side == "IGST" else "IGST"
        findings.append(Finding(
            "C7", "C7_OUTWARD_HEAD_MISMATCH", gap_light(rules, split.shifted_paise, base),
            amount_paise=split.shifted_paise,
            facts={"source": source_kind, "source_head": split.positive_side, "reported_in_3b_as": reported,
                   "base_paise": base, "pct": percent(split.shifted_paise, base)},
        ))
    under = positive_heads(split.residual)
    if under:
        amount = sum(under.values())
        findings.append(Finding(
            "C1", "C1_OUTWARD_GAP", gap_light(rules, amount, base), amount_paise=amount, by_head_paise=under,
            facts={"source": source_kind, "base_paise": base, "pct": percent(amount, base), "hard_lock_applies": True},
        ))
    over = negative_heads_abs(split.residual)
    if over:
        findings.append(Finding(
            "C1", "C1_3B_HIGHER", Light.YELLOW, amount_paise=sum(over.values()), by_head_paise=over,
            facts={"source": source_kind},
        ))
    return findings


def check_reverse_charge(rules: RulesConfig, purchases: Iterable[Document], gstr3b: Gstr3bFigures) -> List[Finding]:
    """C1 (RCM): reverse-charge tax in the purchase register vs GSTR-3B 3.1(d).
    Not auto-populated from GSTR-1, so it never triggers the hard-lock warning (C5)."""
    books = rcm_tax_from_purchases(purchases)
    gap = books - gstr3b.inward_reverse_charge
    tol = _tolerance(rules)
    under = {h: v for h, v in gap.heads().items() if v > tol}
    if not under:
        return []
    amount = sum(under.values())
    return [Finding(
        "C1", "C1_RCM_LIABILITY_GAP", gap_light(rules, amount, books.total), amount_paise=amount, by_head_paise=under,
        facts={"base_paise": books.total, "pct": percent(amount, books.total), "hard_lock_applies": False},
    )]


def check_itc(
    rules: RulesConfig,
    gstr2b: Gstr2b,
    gstr3b: Gstr3bFigures,
    due_3b: DueDate,
    gstr3b_filed_on: Optional[date],
    as_of: date,
) -> List[Finding]:
    """C2: ITC claimed in 3B Table 4A(5) vs ITC available in GSTR-2B. Excess -> DRC-01C risk (primary);
    interest only as an 'if utilised' estimate once the 3B is filed."""
    available = available_itc_from_2b(gstr2b)
    base = available.total
    split = split_head_mismatch(gstr3b.itc_all_other - available, _tolerance(rules))
    findings: List[Finding] = []
    if split.shifted_paise:
        in_2b = "CGST+SGST" if split.positive_side == "IGST" else "IGST"
        findings.append(Finding(
            "C7", "C7_ITC_HEAD_MISMATCH", gap_light(rules, split.shifted_paise, base),
            amount_paise=split.shifted_paise,
            facts={"head_in_2b": in_2b, "claimed_in_3b_as": split.positive_side,
                   "base_paise": base, "pct": percent(split.shifted_paise, base)},
        ))
    excess = positive_heads(split.residual)
    if excess:
        amount = sum(excess.values())
        facts = {"base_paise": base, "pct": percent(amount, base), "interest_if_utilised_paise": None}
        rules_used = ()
        if gstr3b_filed_on is not None:
            est = interest_if_excess_itc_utilised(rules, due_3b, amount, gstr3b_filed_on, as_of)
            facts["interest_if_utilised_paise"] = est.amount_paise
            facts["interest_days"] = est.days
            rules_used = est.rules
        findings.append(Finding(
            "C2", "C2_EXCESS_ITC", gap_light(rules, amount, base), amount_paise=amount, by_head_paise=excess,
            facts=facts, rules=rules_used,
        ))
    unclaimed = negative_heads_abs(split.residual)
    if unclaimed:
        findings.append(Finding(
            "C2", "C2_ITC_NOT_CLAIMED", Light.YELLOW, amount_paise=sum(unclaimed.values()), by_head_paise=unclaimed,
        ))
    return findings


def check_hard_lock(rules: RulesConfig, period: Period, findings: Iterable[Finding], gstr3b_filed: bool) -> Optional[Finding]:
    """C5: from the July 2025 period, 3B Table 3 auto-filled from GSTR-1 can't be edited. If C1 found an
    outward gap and 3B isn't filed yet, the fix (GSTR-1A) must happen BEFORE filing 3B."""
    version = rules.version("gstr3b_table3_hard_lock", period)
    if not version.value or gstr3b_filed:
        return None
    triggers = sorted({f.code for f in findings if f.code in HARD_LOCK_TRIGGERS})
    if not triggers:
        return None
    return Finding("C5", "C5_FIX_GSTR1_BEFORE_3B", Light.RED, facts={"triggered_by": triggers}, rules=(RuleRef.of(version),))
