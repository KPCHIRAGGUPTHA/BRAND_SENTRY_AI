"""gst_rules.yaml loading, validation, version selection, and the no-magic-numbers guard."""
import ast
import copy
from pathlib import Path

import pytest
import yaml

from gst.rules import Period, RuleNotAvailable, RulesConfigError
from gst.rules.cli import main as cli_main
from gst.rules.config import DEFAULT_RULES_PATH, REQUIRED_LEGAL_KEYS, parse_rules

GST_DIR = Path(__file__).resolve().parents[1]
# Code where legal or threshold numbers would be dangerous: rules engine and checks.
GUARDED_DIRS = (GST_DIR / "rules", GST_DIR / "checks")


@pytest.fixture
def raw():
    with open(DEFAULT_RULES_PATH, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def test_default_rules_load_with_every_required_key(rules):
    assert rules.rules_version
    for key in REQUIRED_LEGAL_KEYS:
        assert key in rules.legal


def test_spec_values_are_encoded(rules):
    p = Period(2026, 10)
    assert rules.value("gstr1_due_day", p) == 11
    assert rules.value("gstr3b_due_day", p) == 20
    fee = rules.value("gstr3b_late_fee", p)
    assert fee["per_day_paise"] == {"normal": 5000, "nil": 2000}
    assert fee["cap_paise"] == {"nil": 50000, "upto_1_5cr": 200000, "1_5cr_to_5cr": 500000, "above_5cr": 1000000}
    assert fee["heads"] == ["CGST", "SGST"]
    assert rules.value("interest_late_payment_rate_pct", p) == 18


def test_excess_itc_interest_is_18_not_24(rules):
    """D7: s.50(3) is 18%, only if utilised. The draft spec's 24% must not come back."""
    version = rules.version("interest_excess_itc_utilised_rate_pct", Period(2026, 10))
    assert version.value == 18
    assert "utilised" in version.todo.lower()


def test_every_version_has_a_source_ref_and_unverified_ones_have_a_todo(rules):
    for versions in rules.legal.values():
        for v in versions:
            assert v.source_ref.strip()
            if not v.verified:
                assert v.todo and v.todo.strip()


def test_nothing_is_marked_verified_yet(rules):
    """No value may be marked verified until a person checks it (D15)."""
    assert len(rules.unverified()) == sum(len(v) for v in rules.legal.values())


def test_hard_lock_switches_on_from_july_2025(rules):
    assert rules.value("gstr3b_table3_hard_lock", Period(2025, 6)) is False
    assert rules.value("gstr3b_table3_hard_lock", Period(2025, 7)) is True
    assert rules.value("gstr3b_table3_hard_lock", Period(2026, 10)) is True


def test_period_before_every_version_is_not_available(rules):
    with pytest.raises(RuleNotAvailable):
        rules.version("gstr3b_late_fee", Period(2021, 5))


def test_unknown_key_raises(rules):
    with pytest.raises(KeyError):
        rules.value("no_such_rule", Period(2026, 1))


def test_latest_version_in_force_is_selected(raw):
    data = copy.deepcopy(raw)
    v1 = data["legal"]["gstr3b_due_day"]["versions"][0]
    v2 = dict(v1, value=22, effective_from="2027-04")
    data["legal"]["gstr3b_due_day"]["versions"].append(v2)
    cfg = parse_rules(data)
    assert cfg.value("gstr3b_due_day", Period(2027, 3)) == 20
    assert cfg.value("gstr3b_due_day", Period(2027, 4)) == 22


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda d: d.update(schema_version=2), "schema_version"),
        (lambda d: d.pop("rules_version"), "rules_version"),
        (lambda d: d["legal"].pop("return_time_bar"), "Missing required"),
        (lambda d: d["product"].pop("due_soon_days"), "Missing required"),
        (lambda d: d["legal"]["gstr1_due_day"]["versions"][0].pop("todo"), "todo"),
        (lambda d: d["legal"]["gstr1_due_day"]["versions"][0].pop("source_ref"), "source_ref"),
        (lambda d: d["legal"]["gstr1_due_day"]["versions"][0].update(colour="blue"), "unknown fields"),
        (lambda d: d["legal"]["gstr1_due_day"]["versions"][0].update(effective_from="2021/01"), "YYYY-MM"),
        (lambda d: d["legal"]["gstr1_due_day"]["versions"][0].update(verified_on="yesterday"), "invalid date"),
        (lambda d: d["legal"]["gstr1_due_day"].update(versions=[]), "at least one version"),
        (lambda d: d["legal"]["gstr3b_table3_hard_lock"]["versions"].reverse(), "increasing"),
    ],
)
def test_malformed_rules_are_rejected(raw, mutate, message):
    data = copy.deepcopy(raw)
    mutate(data)
    with pytest.raises(RulesConfigError, match=message):
        parse_rules(data)


def test_verified_value_needs_no_todo(raw):
    data = copy.deepcopy(raw)
    v = data["legal"]["gstr1_due_day"]["versions"][0]
    v["verified_on"] = "2026-12-01"
    v.pop("todo")
    cfg = parse_rules(data)
    assert cfg.version("gstr1_due_day", Period(2026, 1)).verified


def test_cli_lists_unverified_values(capsys):
    assert cli_main(["--unverified"]) == 0
    out = capsys.readouterr().out
    assert "unverified value(s)" in out
    assert "interest_excess_itc_utilised_rate_pct" in out


# Numbers that are arithmetic, not law: zero, one, halves, months in a year, percent.
_ALLOWED_NUMBERS = {0, 1, 2, 12, 100}


def test_no_legal_magic_numbers_in_rule_code():
    """Legal values must live in gst_rules.yaml, never in code (spec + D15)."""
    offenders = []
    for path in sorted(p for d in GUARDED_DIRS for p in d.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, (int, float))
                and not isinstance(node.value, bool)
                and node.value not in _ALLOWED_NUMBERS
            ):
                offenders.append(f"{path.name}:{node.lineno} -> {node.value}")
    assert not offenders, f"Move these into gst_rules.yaml: {offenders}"
