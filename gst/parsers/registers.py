"""Turns register rows + a confirmed column mapping into Documents.

Bad rows are reported, not fatal: the owner sees "3 rows skipped" with reasons and the CA can fix them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from gst.model import DocType, Document, Source, TaxAmounts, is_valid_gstin, normalize_gstin
from gst.parsers.columns import MappingProposal, TAX_FIELDS, validate_mapping
from gst.parsers.tables import RawTable
from gst.parsers.values import (
    ValueParseError,
    is_blank,
    parse_date,
    parse_money_paise,
    parse_yes_no,
    text_or_empty,
)

_CREDIT_WORDS = {"c", "cn", "crn", "cdn", "salesreturn", "purchasereturn", "return"}
_DEBIT_WORDS = {"d", "dn", "drn"}
_INVOICE_WORDS = {"inv", "bill", "purchase", "purchases", "sales", "sale", "b2b", "b2c", "b2cs", "b2cl", "regular", "r", "i"}
_TOTAL_MARKERS = ("total", "grandtotal", "subtotal")


@dataclass
class RowIssue:
    row: int          # 1-based row number in the file
    message: str


@dataclass
class RegisterParseResult:
    documents: List[Document] = field(default_factory=list)
    errors: List[RowIssue] = field(default_factory=list)     # row skipped
    warnings: List[RowIssue] = field(default_factory=list)   # row kept, but check it
    skipped_blank_or_total: int = 0


def _doc_type(raw: Any, amounts_negative: bool) -> DocType:
    word = "".join(ch for ch in str(raw or "").lower() if ch.isalnum())
    if not word:
        return DocType.CREDIT_NOTE if amounts_negative else DocType.INVOICE
    if word.startswith("credit") or word in _CREDIT_WORDS:
        return DocType.CREDIT_NOTE
    if word.startswith("debit") or word in _DEBIT_WORDS:
        return DocType.DEBIT_NOTE
    if word.startswith("invoice") or word.startswith("tax") or word in _INVOICE_WORDS:
        return DocType.INVOICE
    raise ValueParseError(f"Unknown document type {raw!r}")


def _cell(row: Sequence[Any], mapping: Dict[str, int], name: str) -> Any:
    col = mapping.get(name)
    if col is None or col >= len(row):
        return None
    return row[col]


def _is_blank_or_total(row: Sequence[Any], mapping: Dict[str, int]) -> bool:
    if all(is_blank(c) for c in row):
        return True
    first_text = next((str(c).strip().lower().replace(" ", "") for c in row if not is_blank(c)), "")
    if any(first_text.startswith(m) for m in _TOTAL_MARKERS):
        return True
    return is_blank(_cell(row, mapping, "doc_number")) and is_blank(_cell(row, mapping, "doc_date"))


def parse_register(table: RawTable, proposal: MappingProposal, mapping: Optional[Dict[str, int]] = None) -> RegisterParseResult:
    """Parse rows after the header using `mapping` (defaults to the auto-detected one)."""
    mapping = dict(mapping if mapping is not None else proposal.mapping)
    problems = validate_mapping(proposal.kind, mapping, len(proposal.headers))
    if problems:
        raise ValueError("; ".join(problems))
    source = Source.PURCHASE_REGISTER if proposal.kind == "purchase" else Source.SALES_REGISTER

    result = RegisterParseResult()
    for index in range(proposal.header_row + 1, len(table.rows)):
        row = table.rows[index]
        line = index + 1
        if _is_blank_or_total(row, mapping):
            result.skipped_blank_or_total += 1
            continue
        try:
            doc, warnings = _parse_row(row, mapping, source, f"{table.name}:{line}")
        except ValueParseError as exc:
            result.errors.append(RowIssue(line, str(exc)))
            continue
        result.documents.append(doc)
        result.warnings.extend(RowIssue(line, w) for w in warnings)
    return result


def _parse_row(row: Sequence[Any], mapping: Dict[str, int], source: Source, row_ref: str):
    warnings: List[str] = []
    doc_number = text_or_empty(_cell(row, mapping, "doc_number"))
    if not doc_number:
        raise ValueParseError("Invoice number is empty")
    doc_date = parse_date(_cell(row, mapping, "doc_date"))
    taxable = parse_money_paise(_cell(row, mapping, "taxable_value"))
    heads = {f.upper(): parse_money_paise(_cell(row, mapping, f)) for f in TAX_FIELDS}

    values = [taxable, *heads.values()]
    negatives = [v for v in values if v < 0]
    if negatives and len(negatives) != len([v for v in values if v]):
        raise ValueParseError("Mixed positive and negative amounts in one row")
    doc_type = _doc_type(_cell(row, mapping, "doc_type"), amounts_negative=bool(negatives))
    if negatives and doc_type is not DocType.CREDIT_NOTE:
        raise ValueParseError("Negative amounts on a row that isn't a credit note")

    gstin = normalize_gstin(_cell(row, mapping, "party_gstin"))
    if gstin and not is_valid_gstin(gstin):
        warnings.append(f"GSTIN {gstin} doesn't look valid (format or checksum)")
    if source is Source.PURCHASE_REGISTER and not gstin:
        warnings.append("No supplier GSTIN: treated as an unregistered purchase (no ITC match)")

    doc = Document(
        source=source,
        doc_type=doc_type,
        doc_number=doc_number,
        doc_date=doc_date,
        taxable_paise=abs(taxable),
        tax=TaxAmounts.from_heads({h: abs(v) for h, v in heads.items()}),
        party_gstin=gstin,
        party_name=text_or_empty(_cell(row, mapping, "party_name")),
        reverse_charge=parse_yes_no(_cell(row, mapping, "reverse_charge")),
        row_ref=row_ref,
    )
    if doc.tax.total == 0 and not doc.reverse_charge:
        warnings.append("No tax on this row")
    return doc, warnings
