"""Finding and report types, plus the shared severity rule. Pure."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple

from gst.model import TaxAmounts
from gst.rules import Light, RuleRef, RulesConfig

CHECK_ORDER = ("C1", "C2", "C3", "C4", "C5", "C6", "C7")
_LIGHT_RANK = {Light.GREEN: 0, Light.YELLOW: 1, Light.RED: 2}
_PERCENT = Decimal("100")
_TWO_PLACES = Decimal("0.01")


def worst(lights) -> Light:
    result = Light.GREEN
    for light in lights:
        if _LIGHT_RANK[light] > _LIGHT_RANK[result]:
            result = light
    return result


def percent(amount_paise: int, base_paise: int) -> Optional[str]:
    if base_paise <= 0:
        return None
    pct = Decimal(amount_paise) * _PERCENT / Decimal(base_paise)
    return str(pct.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP))


def gap_light(rules: RulesConfig, amount_paise: int, base_paise: int) -> Light:
    """Every positive gap is at least yellow; red from a fixed amount or a % of the base."""
    if amount_paise <= 0:
        return Light.GREEN
    if amount_paise >= int(rules.product["gap_red_min_paise"]):
        return Light.RED
    if base_paise <= 0:
        return Light.RED
    # Compare the exact ratio; the rounded percent() is for display only.
    exact_pct = Decimal(amount_paise) * _PERCENT / Decimal(base_paise)
    return Light.RED if exact_pct >= Decimal(str(rules.product["gap_red_min_pct"])) else Light.YELLOW


@dataclass
class Finding:
    check_id: str
    code: str
    light: Light
    amount_paise: int = 0
    by_head_paise: Dict[str, int] = field(default_factory=dict)
    items: List[Dict[str, Any]] = field(default_factory=list)
    facts: Dict[str, Any] = field(default_factory=dict)
    rules: Tuple[RuleRef, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "check_id": self.check_id,
            "code": self.code,
            "light": self.light.value,
            "amount_paise": self.amount_paise,
        }
        if self.by_head_paise:
            out["by_head_paise"] = dict(self.by_head_paise)
        if self.items:
            out["items"] = self.items
        if self.facts:
            out["facts"] = self.facts
        if self.rules:
            out["rules"] = [r.key for r in self.rules]
        return out


def positive_heads(tax: TaxAmounts) -> Dict[str, int]:
    return {h: v for h, v in tax.heads().items() if v > 0}


def negative_heads_abs(tax: TaxAmounts) -> Dict[str, int]:
    return {h: -v for h, v in tax.heads().items() if v < 0}


@dataclass
class CheckReport:
    period: str
    as_of: str
    rules_version: str
    overall: Light
    findings: List[Finding]
    not_checked: List[Dict[str, Any]]
    inputs_used: List[str]
    match_summary: Optional[Dict[str, int]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "period": self.period,
            "as_of": self.as_of,
            "rules_version": self.rules_version,
            "overall": self.overall.value,
            "inputs_used": self.inputs_used,
            "not_checked": self.not_checked,
            "match_summary": self.match_summary,
            "findings": [f.to_dict() for f in self.findings],
        }
