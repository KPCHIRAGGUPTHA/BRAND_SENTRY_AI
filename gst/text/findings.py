"""Plain-language sentences for report findings, filing lines and the "not checked" list.

Single source for the web app, PDF, Excel, email and WhatsApp. Numbers come only from the rules engine.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Mapping, Optional

from gst.text.format import format_inr
from gst.text.i18n import t

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
HEAD_LABEL = {"IGST": "IGST", "CGST+SGST": "CGST + SGST"}
LIGHT_RANK = {"red": 0, "yellow": 1, "green": 2}


def short_date(iso: Optional[str]) -> str:
    if not iso:
        return "—"
    d = date.fromisoformat(iso)
    return f"{d.day} {_MONTHS[d.month - 1]} {d.year}"


def _count(f: Mapping[str, Any]) -> int:
    if f["code"] == "C3_MISSING_IN_2B":
        return sum(len(i.get("docs", [])) for i in f.get("items", []))
    return len(f.get("items", []))


def return_line(facts: Mapping[str, Any], locale: str = "en") -> str:
    detail = t(f"ret.state.{facts['state']}", locale,
               filed_on=short_date(facts.get("filed_on")), due_date=short_date(facts.get("due_date")),
               days_late=facts.get("days_late", 0), days_left=facts.get("days_left") or 0,
               fee=format_inr(facts.get("late_fee_paise") or 0))
    return t("ret.line", locale, return_name=t(f"return.{facts['return_type']}", locale), detail=detail)


def sentence(f: Mapping[str, Any], locale: str = "en") -> str:
    facts = f.get("facts", {}) or {}
    base = {
        "amount": format_inr(f.get("amount_paise", 0)),
        "count": _count(f),
        "source": t(f"f.source.{facts['source']}", locale) if facts.get("source") else "",
    }
    code = f["code"]
    if code == "C2_EXCESS_ITC":
        text = t("f.C2_EXCESS_ITC", locale, **base)
        if facts.get("interest_if_utilised_paise"):
            text += " " + t("f.C2_EXCESS_ITC.interest", locale, interest=format_inr(facts["interest_if_utilised_paise"]))
        return text
    if code == "C6_FILING_STATUS":
        return return_line(facts, locale)
    if code == "C6_TIME_BAR":
        rname = t(f"return.{facts['return_type']}", locale)
        if facts.get("portal_blocking"):
            return t("f.C6_TIME_BAR.blocked", locale, **{"return": rname})
        return t("f.C6_TIME_BAR", locale, **{"return": rname, "date": short_date(facts.get("last_day_to_file"))})
    if code == "C7_OUTWARD_HEAD_MISMATCH":
        return t(f"f.{code}", locale, **base, source_head=HEAD_LABEL.get(facts["source_head"], facts["source_head"]),
                 reported=HEAD_LABEL.get(facts["reported_in_3b_as"], facts["reported_in_3b_as"]))
    if code == "C7_ITC_HEAD_MISMATCH":
        return t(f"f.{code}", locale, **base, claimed=HEAD_LABEL.get(facts["claimed_in_3b_as"], facts["claimed_in_3b_as"]),
                 in_2b=HEAD_LABEL.get(facts["head_in_2b"], facts["head_in_2b"]))
    return t(f"f.{code}", locale, **base)


def not_checked_line(n: Mapping[str, Any], locale: str = "en") -> str:
    what = t(f"nc.what.{n['id']}", locale)
    if n["reason"] == "not_in_v1":
        return t("nc.not_in_v1", locale, what=what)
    inputs = t("nc.and", locale).join(t(f"nc.input.{u}", locale) for u in n.get("upload", []))
    return t("nc.missing", locale, what=what, inputs=inputs)


def problem_findings(findings: List[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """What the owner must act on: everything except green filing lines, fix-now first, then check order."""
    shown = [f for f in findings if not (f["code"] == "C6_FILING_STATUS" and f["light"] == "green")]
    return sorted(shown, key=lambda f: LIGHT_RANK[f["light"]])  # stable: keeps check order within a colour


def summary_counts(report: Mapping[str, Any]) -> Dict[str, int]:
    shown = problem_findings(report["findings"])
    fee = sum((f.get("facts") or {}).get("late_fee_paise") or 0 for f in report["findings"] if f["code"] == "C6_FILING_STATUS")
    return {"red": sum(f["light"] == "red" for f in shown), "yellow": sum(f["light"] == "yellow" for f in shown), "late_fee_paise": fee}
