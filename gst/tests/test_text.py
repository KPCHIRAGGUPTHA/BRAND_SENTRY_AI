"""Finding sentences: every golden finding renders completely; key sentences read exactly right."""
import json
import re
from pathlib import Path

import pytest

from gst.text.findings import not_checked_line, problem_findings, return_line, sentence, summary_counts
from gst.text.i18n import _strings

GOLDEN = Path(__file__).with_name("golden")
REPORTS = {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in GOLDEN.glob("*/expected_report.json")}
ALL_CODES = [
    "C1_OUTWARD_GAP", "C1_3B_HIGHER", "C1_RCM_LIABILITY_GAP", "C2_EXCESS_ITC", "C2_ITC_NOT_CLAIMED",
    "C3_MISSING_IN_2B", "C3_PROBABLE_MATCH", "C3_IMS_PENDING", "C3_IMS_REJECTED", "C4_CREDIT_NOTE_NOT_IN_BOOKS",
    "C4_NOT_IN_BOOKS", "C5_FIX_GSTR1_BEFORE_3B", "C6_TIME_BAR", "C7_OUTWARD_HEAD_MISMATCH", "C7_ITC_HEAD_MISMATCH",
    "C7_INVOICE_HEAD_MISMATCH",
]


@pytest.mark.parametrize("month", sorted(REPORTS))
def test_every_golden_finding_has_a_complete_sentence(month):
    for f in REPORTS[month]["findings"]:
        s = sentence(f)
        assert not re.search(r"\{\w+\}", s), (f["code"], s)
        assert not s.startswith(("f.", "C")), (f["code"], s)
        assert len(s) > 20
    for n in REPORTS[month]["not_checked"]:
        line = not_checked_line(n)
        assert "nc." not in line and not re.search(r"\{\w+\}", line)


def test_every_code_has_a_string():
    keys = _strings("en")
    assert [c for c in ALL_CODES if f"f.{c}" not in keys] == []


def test_purchase_month_sentences():
    by_code = {f["code"]: f for f in REPORTS["2026-10-purchases"]["findings"]}
    assert sentence(by_code["C2_EXCESS_ITC"]) == (
        "Your 3B claims ₹2,360 more input tax credit than your GSTR-2B allows. This can bring an automatic notice (DRC-01C).")
    assert "2 purchase bill(s) with ₹2,160 tax" in sentence(by_code["C3_MISSING_IN_2B"])
    assert sentence(by_code["C7_ITC_HEAD_MISMATCH"]) == "₹5,400 of credit is claimed as CGST + SGST, but GSTR-2B shows it as IGST."
    gstr1 = next(f for f in REPORTS["2026-10-purchases"]["findings"] if f["code"] == "C6_FILING_STATUS")
    assert return_line(gstr1["facts"]) == "GSTR-1: Filed on 10 Nov 2026"


def test_interest_sentence_when_filed():
    f = {"code": "C2_EXCESS_ITC", "light": "red", "amount_paise": 100000, "facts": {"interest_if_utilised_paise": 1973}}
    assert sentence(f).endswith("If this credit was already used, interest could be about ₹19.73.")


def test_problem_order_and_counts():
    p = REPORTS["2026-10-purchases"]
    lights = [f["light"] for f in problem_findings(p["findings"])]
    assert lights == sorted(lights, key=lambda x: {"red": 0, "yellow": 1}[x])
    assert problem_findings(REPORTS["2026-09-clean"]["findings"]) == []
    assert summary_counts(REPORTS["2026-08-sparse"]) == {"red": 2, "yellow": 0, "late_fee_paise": 735000}


def test_not_checked_lines():
    assert not_checked_line({"id": "C2", "reason": "missing_input", "upload": ["gstr2b"]}) == (
        "Input tax credit vs GSTR-2B not checked — upload your GSTR-2B to check this.")
    assert not_checked_line({"id": "ITC_ISD", "reason": "not_in_v1"}) == (
        "Credit from an ISD (4A4) — not checked in this version. Ask your CA.")
