"""Loads and validates gst_rules.yaml.

Loading reads one file; everything else in gst.rules is pure and takes a RulesConfig.

CLI:  python -m gst.rules.cli --unverified
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import yaml

from gst.rules.period import Period

DEFAULT_RULES_PATH = Path(__file__).with_name("gst_rules.yaml")
SUPPORTED_SCHEMA_VERSION = 1

# Keys the engine relies on. Loading fails if any is missing, so a typo can't silently disable a rule.
REQUIRED_LEGAL_KEYS = (
    "gstr1_due_day",
    "gstr3b_due_day",
    "due_date_weekend_holiday_shift",
    "gstr1_late_fee",
    "gstr3b_late_fee",
    "interest_late_payment_rate_pct",
    "interest_excess_itc_utilised_rate_pct",
    "interest_day_count_basis",
    "gstr3b_table3_hard_lock",
    "return_time_bar",
)
REQUIRED_PRODUCT_KEYS = (
    "reminder_offsets_days",
    "overdue_reminder_days",
    "overdue_repeat_every_days",
    "due_soon_days",
    "time_bar_red_within_days",
    "time_bar_yellow_within_days",
    "match_amount_tolerance_paise",
    "match_date_tolerance_days",
    "aggregate_rounding_tolerance_paise",
    "gap_red_min_paise",
    "gap_red_min_pct",
)
_VERSION_FIELDS = {"value", "effective_from", "source_ref", "source_url", "verified_on", "todo"}


class RulesConfigError(ValueError):
    """gst_rules.yaml is malformed."""


class RuleNotAvailable(LookupError):
    """No rule version covers the requested tax period. The UI should say: ask your CA."""


@dataclass(frozen=True)
class RuleVersion:
    key: str
    value: Any
    effective_from: Period
    source_ref: str
    source_url: Optional[str]
    verified_on: Optional[date]
    todo: Optional[str]

    @property
    def verified(self) -> bool:
        return self.verified_on is not None


@dataclass(frozen=True)
class RuleRef:
    """Which rule version produced a number, for display next to every estimate."""

    key: str
    effective_from: str
    source_ref: str
    source_url: Optional[str]
    verified: bool

    @classmethod
    def of(cls, version: RuleVersion) -> "RuleRef":
        return cls(
            key=version.key,
            effective_from=str(version.effective_from),
            source_ref=version.source_ref,
            source_url=version.source_url,
            verified=version.verified,
        )


@dataclass(frozen=True)
class RulesConfig:
    rules_version: str
    legal: Mapping[str, Tuple[RuleVersion, ...]]
    product: Mapping[str, Any]

    def version(self, key: str, period: Period) -> RuleVersion:
        """The version of `key` in force for `period`."""
        if key not in self.legal:
            raise KeyError(f"Unknown rule key: {key}")
        in_force = [v for v in self.legal[key] if v.effective_from <= period]
        if not in_force:
            raise RuleNotAvailable(f"No '{key}' rule covers tax period {period}")
        return in_force[-1]

    def value(self, key: str, period: Period) -> Any:
        return self.version(key, period).value

    def unverified(self) -> List[RuleVersion]:
        return [v for versions in self.legal.values() for v in versions if not v.verified]


def _parse_date(raw: Any, where: str) -> Optional[date]:
    if raw is None:
        return None
    if isinstance(raw, date):
        return raw
    try:
        return date.fromisoformat(str(raw))
    except ValueError as exc:
        raise RulesConfigError(f"{where}: invalid date {raw!r}") from exc


def _parse_version(key: str, index: int, raw: Any) -> RuleVersion:
    where = f"legal.{key}.versions[{index}]"
    if not isinstance(raw, dict):
        raise RulesConfigError(f"{where}: must be a mapping")
    unknown = set(raw) - _VERSION_FIELDS
    if unknown:
        raise RulesConfigError(f"{where}: unknown fields {sorted(unknown)}")
    for field_name in ("value", "effective_from", "source_ref"):
        if raw.get(field_name) is None:
            raise RulesConfigError(f"{where}: '{field_name}' is required")
    try:
        effective_from = Period.parse(str(raw["effective_from"]))
    except ValueError as exc:
        raise RulesConfigError(f"{where}: {exc}") from exc
    verified_on = _parse_date(raw.get("verified_on"), where)
    todo = raw.get("todo")
    if verified_on is None and not todo:
        raise RulesConfigError(f"{where}: unverified values must say what to check in 'todo'")
    return RuleVersion(
        key=key,
        value=raw["value"],
        effective_from=effective_from,
        source_ref=str(raw["source_ref"]),
        source_url=raw.get("source_url"),
        verified_on=verified_on,
        todo=todo,
    )


def parse_rules(data: Any) -> RulesConfig:
    """Validates a parsed YAML document and builds a RulesConfig."""
    if not isinstance(data, dict):
        raise RulesConfigError("Rules file must be a mapping")
    if data.get("schema_version") != SUPPORTED_SCHEMA_VERSION:
        raise RulesConfigError(f"Unsupported schema_version {data.get('schema_version')!r}")
    if not data.get("rules_version"):
        raise RulesConfigError("rules_version is required")

    legal_raw = data.get("legal") or {}
    product = data.get("product") or {}
    if not isinstance(legal_raw, dict) or not isinstance(product, dict):
        raise RulesConfigError("'legal' and 'product' must be mappings")

    legal: Dict[str, Tuple[RuleVersion, ...]] = {}
    for key, entry in legal_raw.items():
        raw_versions = entry.get("versions") if isinstance(entry, dict) else None
        if not raw_versions:
            raise RulesConfigError(f"legal.{key}: needs at least one version")
        versions = [_parse_version(key, i, v) for i, v in enumerate(raw_versions)]
        starts = [v.effective_from for v in versions]
        if starts != sorted(starts) or len(set(starts)) != len(starts):
            raise RulesConfigError(f"legal.{key}: versions must be in strictly increasing effective_from order")
        legal[key] = tuple(versions)

    missing = [k for k in REQUIRED_LEGAL_KEYS if k not in legal]
    missing += [f"product.{k}" for k in REQUIRED_PRODUCT_KEYS if k not in product]
    if missing:
        raise RulesConfigError(f"Missing required rule keys: {missing}")

    return RulesConfig(rules_version=str(data["rules_version"]), legal=legal, product=dict(product))


def load_rules(path: Optional[Path] = None) -> RulesConfig:
    with open(path or DEFAULT_RULES_PATH, encoding="utf-8") as fh:
        return parse_rules(yaml.safe_load(fh))


@lru_cache(maxsize=1)
def default_rules() -> RulesConfig:
    return load_rules()
