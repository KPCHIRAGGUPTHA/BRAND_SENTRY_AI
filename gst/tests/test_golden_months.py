"""Golden months: synthetic businesses with planted mismatches must produce EXACTLY the expected report.

Each golden/<month>/ folder has inputs.json, the uploaded files, a README.md describing what is
planted and why, and a hand-written expected_report.json. Expected reports are never regenerated
from the code: a mismatch means either a bug or a wrong hand calculation, and must be explained.
"""
import json
from datetime import date
from pathlib import Path

import pytest

from gst.checks import BusinessProfile, MonthInputs, run_checks
from gst.model import Gstr2b
from gst.parsers.columns import propose_mapping
from gst.parsers.manual import parse_gstr1_manual, parse_gstr3b_manual
from gst.parsers.registers import parse_register
from gst.parsers.tables import read_table
from gst.rules import Period, TurnoverBand

GOLDEN = Path(__file__).with_name("golden")
MONTHS = sorted(p.name for p in GOLDEN.iterdir() if (p / "inputs.json").exists())


def _register(folder: Path, filename, kind):
    if not filename:
        return None
    table = read_table(filename, (folder / filename).read_bytes())
    proposal = propose_mapping(table.rows, kind)
    assert not proposal.missing_required, f"{filename}: auto-mapping missed {proposal.missing_required}"
    parsed = parse_register(table, proposal)
    assert not parsed.errors, f"{filename}: {parsed.errors}"
    return parsed.documents


def _optional_date(value):
    return date.fromisoformat(value) if value else None


def build_report(month: str):
    folder = GOLDEN / month
    spec = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    business = BusinessProfile(spec["business"]["name"], spec["business"]["gstin"], TurnoverBand(spec["business"]["turnover_band"]))
    gstr2b = None
    if spec.get("gstr2b"):
        gstr2b = Gstr2b.from_dict(json.loads((folder / spec["gstr2b"]).read_text(encoding="utf-8")))
    inputs = MonthInputs(
        period=Period.parse(spec["period"]),
        sales=_register(folder, spec.get("sales_register"), "sales"),
        purchases=_register(folder, spec.get("purchase_register"), "purchase"),
        gstr2b=gstr2b,
        gstr1=parse_gstr1_manual(spec["gstr1_manual"]) if spec.get("gstr1_manual") else None,
        gstr3b=parse_gstr3b_manual(spec["gstr3b_manual"]) if spec.get("gstr3b_manual") else None,
        gstr1_filed_on=_optional_date(spec.get("gstr1_filed_on")),
        gstr3b_filed_on=_optional_date(spec.get("gstr3b_filed_on")),
        gstr1_is_nil=spec.get("gstr1_is_nil", False),
        gstr3b_is_nil=spec.get("gstr3b_is_nil", False),
    )
    from gst.rules import default_rules

    return run_checks(default_rules(), business, inputs, date.fromisoformat(spec["as_of"]))


@pytest.mark.parametrize("month", MONTHS)
def test_golden_month(month):
    expected = json.loads((GOLDEN / month / "expected_report.json").read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(build_report(month).to_dict(), ensure_ascii=False))
    # Compare piece by piece first so a failure points at the finding that differs.
    for key in ("period", "as_of", "rules_version", "overall", "inputs_used", "not_checked", "match_summary"):
        assert actual[key] == expected[key], f"{month}: {key}"
    assert [(f["check_id"], f["code"]) for f in actual["findings"]] == [(f["check_id"], f["code"]) for f in expected["findings"]]
    for got, want in zip(actual["findings"], expected["findings"]):
        assert got == want, f"{month}: {want['code']}"
    assert actual == expected


def test_there_are_golden_months():
    assert len(MONTHS) >= 4
