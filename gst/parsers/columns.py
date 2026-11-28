"""Column auto-detection for sales/purchase registers (Tally, Vyapar, Busy, Zoho, CA sheets).

The proposal is shown to the user to confirm or fix; the confirmed mapping is saved per user,
keyed by the header fingerprint, so the next upload of the same export maps itself.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Canonical fields. Synonyms are matched after normalization (lowercase, letters/digits only),
# and listed most-specific first: a Tally purchase register has both "Voucher No." (internal)
# and "Supplier Invoice No." (the one that appears in GSTR-2B).
SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "party_gstin": (
        "suppliergstin", "gstinofsupplier", "suppliergstinuin", "customergstin", "buyergstin",
        "gstinofrecipient", "recipientgstin", "vendorgstin", "partygstin", "gstidentificationnumbergstin",
        "gstinuin", "gstin", "gstno", "gstnumber",
    ),
    "party_name": (
        "suppliername", "vendorname", "customername", "buyername", "partyname", "nameofsupplier", "tradename",
        "particulars", "party", "name",
    ),
    "doc_number": (
        "supplierinvoiceno", "supplierinvoicenumber", "supplierbillno", "invoiceno", "invoicenumber",
        "invno", "billno", "billnumber", "documentno", "documentnumber", "docno", "notenumber",
        "noteno", "vchno", "vchnumber", "vouchernumber", "voucherno", "refno",
    ),
    "doc_date": (
        "supplierinvoicedate", "invoicedate", "invdate", "billdate", "documentdate", "docdate",
        "notedate", "date", "voucherdate",
    ),
    "doc_type": ("documenttype", "doctype", "vouchertype", "invoicetype", "transactiontype", "type", "notetype"),
    "taxable_value": ("taxablevalue", "taxableamount", "taxableamt", "assessablevalue", "taxable", "netamount"),
    "igst": ("igst", "igstamount", "igstamt", "integratedtax", "integratedtaxamount"),
    "cgst": ("cgst", "cgstamount", "cgstamt", "centraltax", "centraltaxamount"),
    "sgst": (
        "sgst", "sgstamount", "sgstamt", "sgstutgst", "sgstutgstamount", "statetax", "statetaxamount",
        "stateuttax", "stateuttaxamount", "utgst",
    ),
    "cess": ("cess", "cessamount", "cessamt", "compensationcess"),
    "reverse_charge": ("reversecharge", "reversechargeyn", "rcm", "rcmapplicable", "isrcm", "reversechargeapplicable"),
}
TAX_FIELDS = ("igst", "cgst", "sgst", "cess")
REQUIRED_FIELDS = {
    "purchase": ("party_gstin", "doc_number", "doc_date", "taxable_value"),
    "sales": ("doc_number", "doc_date", "taxable_value"),
}
HEADER_SCAN_ROWS = 25
MIN_HEADER_MATCHES = 3


def normalize_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _field_for(header: str) -> Optional[Tuple[str, int]]:
    """(field, rank) for a normalized header; lower rank = more specific synonym."""
    best: Optional[Tuple[str, int]] = None
    for field_name, synonyms in SYNONYMS.items():
        if header in synonyms:
            rank = synonyms.index(header)
            if best is None or rank < best[1]:
                best = (field_name, rank)
    return best


def detect_header_row(rows: Sequence[Sequence[Any]]) -> Optional[int]:
    """Index of the first row (within the first few) that looks like a header. Exports often have title rows."""
    for i, row in enumerate(rows[:HEADER_SCAN_ROWS]):
        matches = {f[0] for f in (_field_for(normalize_header(c)) for c in row) if f}
        if len(matches) >= MIN_HEADER_MATCHES:
            return i
    return None


def header_fingerprint(headers: Sequence[Any]) -> str:
    joined = "|".join(normalize_header(h) for h in headers)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


@dataclass
class MappingProposal:
    kind: str                            # "purchase" | "sales"
    header_row: int
    headers: List[str]
    mapping: Dict[str, int]              # field -> column index
    fingerprint: str
    missing_required: List[str] = field(default_factory=list)
    unmapped_columns: List[str] = field(default_factory=list)

    @property
    def needs_confirmation(self) -> bool:
        return bool(self.missing_required)


def propose_mapping(rows: Sequence[Sequence[Any]], kind: str) -> MappingProposal:
    if kind not in REQUIRED_FIELDS:
        raise ValueError(f"kind must be one of {sorted(REQUIRED_FIELDS)}")
    header_row = detect_header_row(rows)
    if header_row is None:
        raise ValueError("Couldn't find a header row. Please make sure the column names are in the file.")
    headers = [str(c or "").strip() for c in rows[header_row]]

    # Each field takes the most specific matching column; each column serves one field.
    candidates = []
    for col, h in enumerate(headers):
        hit = _field_for(normalize_header(h))
        if hit:
            candidates.append((hit[1], col, hit[0]))
    mapping: Dict[str, int] = {}
    used = set()
    for _rank, col, field_name in sorted(candidates):
        if field_name not in mapping and col not in used:
            mapping[field_name] = col
            used.add(col)

    missing = [f for f in REQUIRED_FIELDS[kind] if f not in mapping]
    if not any(f in mapping for f in TAX_FIELDS):
        missing.append("igst|cgst|sgst")
    return MappingProposal(
        kind=kind,
        header_row=header_row,
        headers=headers,
        mapping=mapping,
        fingerprint=header_fingerprint(headers),
        missing_required=missing,
        unmapped_columns=[h for c, h in enumerate(headers) if c not in used and h],
    )


def validate_mapping(kind: str, mapping: Dict[str, int], column_count: int) -> List[str]:
    """Problems with a user-confirmed mapping (empty list = OK)."""
    problems = [f"Unknown field '{f}'" for f in mapping if f not in SYNONYMS]
    problems += [f"Column {c} for '{f}' is out of range" for f, c in mapping.items() if not 0 <= c < column_count]
    if len(set(mapping.values())) != len(mapping):
        problems.append("The same column is used for two fields")
    problems += [f"'{f}' is required" for f in REQUIRED_FIELDS[kind] if f not in mapping]
    if not any(f in mapping for f in TAX_FIELDS):
        problems.append("At least one tax column (IGST, CGST or SGST) is required")
    return problems
