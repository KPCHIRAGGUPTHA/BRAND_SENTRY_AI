"""Manual entry of GSTR-3B and GSTR-1 key figures (always available, whatever the uploads).

Input is what a form posts: rupee strings or numbers per table and head, e.g.
    {"3.1a": {"igst": "7380", "cgst": "7,200.00"}, "4A5": {...}}
"""
from __future__ import annotations

from typing import Any, Dict, Mapping

from gst.model import Gstr1Figures, Gstr3bFigures, TaxAmounts
from gst.parsers.values import ValueParseError, parse_money_paise

GSTR3B_TABLES = {
    "3.1a": "outward_taxable",
    "3.1b": "outward_zero_rated",
    "3.1d": "inward_reverse_charge",
    "4A5": "itc_all_other",
}
GSTR3B_OTHER_TABLES = ("3.1c", "3.1e", "4A1", "4A2", "4A3", "4A4", "4B1", "4B2", "4D1", "4D2")
_HEAD_KEYS = {"igst": "IGST", "cgst": "CGST", "sgst": "SGST", "utgst": "SGST", "cess": "CESS"}


class ManualEntryError(ValueError):
    pass


def _parse_heads(table: str, raw: Mapping[str, Any]) -> TaxAmounts:
    if not isinstance(raw, Mapping):
        raise ManualEntryError(f"{table}: expected amounts per tax head")
    heads: Dict[str, int] = {}
    for key, value in raw.items():
        head = _HEAD_KEYS.get(str(key).lower())
        if head is None:
            raise ManualEntryError(f"{table}: unknown tax head '{key}'")
        try:
            paise = parse_money_paise(value)
        except ValueParseError as exc:
            raise ManualEntryError(f"{table} {key}: {exc}") from exc
        if paise < 0:
            raise ManualEntryError(f"{table} {key}: amount cannot be negative")
        heads[head] = heads.get(head, 0) + paise
    return TaxAmounts.from_heads(heads)


def parse_gstr3b_manual(raw: Mapping[str, Any]) -> Gstr3bFigures:
    unknown = set(raw) - set(GSTR3B_TABLES) - set(GSTR3B_OTHER_TABLES)
    if unknown:
        raise ManualEntryError(f"Unknown GSTR-3B tables: {sorted(unknown)}")
    main = {attr: _parse_heads(table, raw.get(table, {})) for table, attr in GSTR3B_TABLES.items()}
    other = {table: _parse_heads(table, raw[table]) for table in GSTR3B_OTHER_TABLES if table in raw}
    return Gstr3bFigures(other=other, **main)


def parse_gstr1_manual(raw: Mapping[str, Any]) -> Gstr1Figures:
    return Gstr1Figures(outward_liability=_parse_heads("GSTR-1", raw.get("outward_liability", raw)))
