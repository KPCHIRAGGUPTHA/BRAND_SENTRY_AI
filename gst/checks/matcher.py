"""Invoice matching between the purchase register and GSTR-2B. Deterministic, one-to-one.

Key: supplier GSTIN + document type + normalized number + date (± tolerance) + amounts (± tolerance).
  exact    : same number, date and amounts within tolerance (heads may differ -> head mismatch flag)
  probable : same number but date/amounts outside tolerance, or matched only through an amendment's
             original number, or same date and amounts with a different number (unique candidate only)
  unmatched: everything else
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

from gst.model import Document
from gst.rules import RulesConfig

EXACT, PROBABLE = "exact", "probable"


def normalize_doc_number(number: str) -> str:
    """Case, spaces and separators (/ - . # _) ignored; leading zeros dropped from each number part.
    'INV/001' == 'inv-1' == 'INV 1'.
    """
    tokens = re.findall(r"[A-Za-z]+|\d+", str(number).upper())
    return "".join((t.lstrip("0") or "0") if t.isdigit() else t for t in tokens)


@dataclass(frozen=True)
class MatchPair:
    books: Document
    gstr2b: Document
    kind: str
    reasons: Tuple[str, ...]
    date_diff_days: int
    taxable_diff_paise: int   # books - 2B
    tax_diff_paise: int       # books - 2B (total of all heads)
    head_mismatch: bool       # totals agree but the split across heads differs

    def to_item(self) -> Dict:
        item = {"books": self.books.to_dict(), "gstr2b": doc_2b_dict(self.gstr2b)}
        if self.reasons:
            item["reasons"] = list(self.reasons)
        if self.kind == PROBABLE:
            item["date_diff_days"] = self.date_diff_days
            item["taxable_diff_paise"] = self.taxable_diff_paise
            item["tax_diff_paise"] = self.tax_diff_paise
        return item


def doc_2b_dict(doc: Document) -> Dict:
    out = doc.to_dict()
    if doc.ims_status is not None:
        out["ims_status"] = doc.ims_status.value
    if doc.is_amendment:
        out["is_amendment"] = True
        if doc.original_doc_number:
            out["original_doc_number"] = doc.original_doc_number
    return out


@dataclass
class MatchResult:
    pairs: List[MatchPair] = field(default_factory=list)
    unmatched_books: List[Document] = field(default_factory=list)
    unmatched_2b: List[Document] = field(default_factory=list)

    def summary(self) -> Dict[str, int]:
        return {
            "exact": sum(p.kind == EXACT for p in self.pairs),
            "probable": sum(p.kind == PROBABLE for p in self.pairs),
            "unmatched_books": len(self.unmatched_books),
            "unmatched_2b": len(self.unmatched_2b),
        }


def _sort_key(doc: Document):
    return (doc.party_gstin, doc.doc_type.value, normalize_doc_number(doc.doc_number), doc.doc_date, doc.row_ref)


def _pair(rules: RulesConfig, books: Document, twob: Document, kind: str, via_original: bool) -> MatchPair:
    amt_tol = int(rules.product["match_amount_tolerance_paise"])
    day_tol = int(rules.product["match_date_tolerance_days"])
    date_diff = abs((books.doc_date - twob.doc_date).days)
    taxable_diff = books.taxable_paise - twob.taxable_paise
    tax_diff = books.tax.total - twob.tax.total
    reasons: List[str] = []
    if via_original:
        reasons.append("number_amended")
    if kind == PROBABLE:
        if normalize_doc_number(books.doc_number) not in _number_keys(twob):
            reasons.append("number_differs")
        if date_diff > day_tol:
            reasons.append("date_differs")
        if abs(taxable_diff) > amt_tol:
            reasons.append("taxable_value_differs")
        if abs(tax_diff) > amt_tol:
            reasons.append("tax_differs")
    head_mismatch = abs(tax_diff) <= amt_tol and any(
        abs(b - t) > amt_tol for b, t in zip(books.tax.heads().values(), twob.tax.heads().values())
    )
    return MatchPair(books, twob, kind, tuple(reasons), date_diff, taxable_diff, tax_diff, head_mismatch)


def _number_keys(doc: Document) -> set:
    keys = {normalize_doc_number(doc.doc_number)}
    if doc.is_amendment and doc.original_doc_number:
        keys.add(normalize_doc_number(doc.original_doc_number))
    return keys


def _close(rules: RulesConfig, a: Document, b: Document) -> bool:
    amt_tol = int(rules.product["match_amount_tolerance_paise"])
    day_tol = int(rules.product["match_date_tolerance_days"])
    return (
        abs((a.doc_date - b.doc_date).days) <= day_tol
        and abs(a.taxable_paise - b.taxable_paise) <= amt_tol
        and abs(a.tax.total - b.tax.total) <= amt_tol
    )


def _closeness(a: Document, b: Document):
    return (abs((a.doc_date - b.doc_date).days), abs(a.taxable_paise - b.taxable_paise), abs(a.tax.total - b.tax.total), b.row_ref)


def match_documents(rules: RulesConfig, books: Sequence[Document], gstr2b: Sequence[Document]) -> MatchResult:
    books_left = sorted(books, key=_sort_key)
    twob_left = sorted(gstr2b, key=_sort_key)
    result = MatchResult()

    def same_party(a: Document, b: Document) -> bool:
        return a.party_gstin == b.party_gstin and a.doc_type == b.doc_type

    # Pass 1: exact (same current number, close date and amounts).
    for b in list(books_left):
        key = normalize_doc_number(b.doc_number)
        cands = [t for t in twob_left if same_party(b, t) and normalize_doc_number(t.doc_number) == key and _close(rules, b, t)]
        if cands:
            t = min(cands, key=lambda c: _closeness(b, c))
            result.pairs.append(_pair(rules, b, t, EXACT, via_original=False))
            books_left.remove(b)
            twob_left.remove(t)

    # Pass 2: probable by number (current or amendment-original), whatever the date/amounts.
    for b in list(books_left):
        key = normalize_doc_number(b.doc_number)
        cands = [t for t in twob_left if same_party(b, t) and key in _number_keys(t)]
        if cands:
            t = min(cands, key=lambda c: _closeness(b, c))
            via_original = key != normalize_doc_number(t.doc_number)
            result.pairs.append(_pair(rules, b, t, PROBABLE, via_original=via_original))
            books_left.remove(b)
            twob_left.remove(t)

    # Pass 3: probable by date + amounts with a different number, only when unambiguous both ways.
    for b in list(books_left):
        cands = [t for t in twob_left if same_party(b, t) and _close(rules, b, t)]
        if len(cands) != 1:
            continue
        t = cands[0]
        back = [x for x in books_left if same_party(x, t) and _close(rules, x, t)]
        if len(back) != 1:
            continue
        result.pairs.append(_pair(rules, b, t, PROBABLE, via_original=False))
        books_left.remove(b)
        twob_left.remove(t)

    result.unmatched_books = books_left
    result.unmatched_2b = twob_left
    return result
