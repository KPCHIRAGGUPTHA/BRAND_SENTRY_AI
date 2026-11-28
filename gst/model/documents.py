"""Internal model for invoices, notes and GSTR-2B.

Deliberately loose: register parsers and (later) real GSTR-2B JSON/Excel adapters both map into
these classes, so the checks never see a source format. Amounts are positive paise; the document
type carries the sign (a credit note reduces tax).

GSTR-2B adapter contract (M2 has only the internal JSON form below; real adapters wait for samples):
- one Document per 2B row (B2B, B2BA, CDNR, CDNRA, ...), source="gstr2b";
- `ims_status`: accepted / pending / rejected. "No action" in IMS is deemed accepted -> ACCEPTED;
- `itc`: the ITC this row makes available in THIS 2B, already signed for credit notes. For an
  amendment row the adapter decides (from the real schema) whether that is the full revised tax
  or only the difference; checks use `itc` as given. Defaults to the signed document tax when
  `itc_available` is true, else zero;
- `is_amendment` with `original_doc_number` / `original_doc_date` / `original_period` for B2BA/CDNRA;
- anything else from the source goes in `extra`, untouched.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Tuple

from gst.model.gstin import normalize_gstin
from gst.model.money import TaxAmounts


class DocType(str, Enum):
    INVOICE = "invoice"
    CREDIT_NOTE = "credit_note"
    DEBIT_NOTE = "debit_note"

    @property
    def sign(self) -> int:
        return -1 if self is DocType.CREDIT_NOTE else 1


class ImsStatus(str, Enum):
    ACCEPTED = "accepted"   # includes IMS "no action" (deemed accepted)
    PENDING = "pending"
    REJECTED = "rejected"


class Source(str, Enum):
    PURCHASE_REGISTER = "purchase_register"
    SALES_REGISTER = "sales_register"
    GSTR2B = "gstr2b"


@dataclass(frozen=True)
class Document:
    source: Source
    doc_type: DocType
    doc_number: str
    doc_date: date
    taxable_paise: int
    tax: TaxAmounts
    party_gstin: str = ""          # supplier for purchases / 2B, customer for sales ("" = unregistered / B2C)
    party_name: str = ""
    reverse_charge: bool = False
    row_ref: str = ""              # e.g. "purchase.csv:14" for traceability
    # GSTR-2B only
    ims_status: Optional[ImsStatus] = None
    itc_available: bool = True
    itc: Optional[TaxAmounts] = None
    is_amendment: bool = False
    original_doc_number: Optional[str] = None
    original_doc_date: Optional[date] = None
    original_period: Optional[str] = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.taxable_paise < 0 or any(v < 0 for v in self.tax.heads().values()):
            raise ValueError(f"{self.row_ref or self.doc_number}: amounts must be positive; use doc_type for notes")
        object.__setattr__(self, "party_gstin", normalize_gstin(self.party_gstin))

    @property
    def signed_tax(self) -> TaxAmounts:
        return self.tax.scaled(self.doc_type.sign)

    @property
    def signed_taxable(self) -> int:
        return self.taxable_paise * self.doc_type.sign

    @property
    def available_itc(self) -> TaxAmounts:
        """ITC from a 2B row (see module docstring)."""
        if self.itc is not None:
            return self.itc
        return self.signed_tax if self.itc_available else TaxAmounts()

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "doc_type": self.doc_type.value,
            "doc_number": self.doc_number,
            "doc_date": self.doc_date.isoformat(),
            "party_gstin": self.party_gstin,
            "taxable_paise": self.taxable_paise,
            "tax": self.tax.nonzero(),
        }
        if self.row_ref:
            out["row_ref"] = self.row_ref
        return out


def _tax_from(raw: Mapping[str, Any]) -> TaxAmounts:
    return TaxAmounts.from_heads({k.upper(): int(v) for k, v in (raw or {}).items()})


def document_from_dict(raw: Mapping[str, Any], source: Source, row_ref: str = "") -> Document:
    """Internal JSON form (amounts in paise). Used by fixtures and the golden months."""
    itc = raw.get("itc")
    return Document(
        source=source,
        doc_type=DocType(raw.get("doc_type", "invoice")),
        doc_number=str(raw["doc_number"]),
        doc_date=date.fromisoformat(raw["doc_date"]),
        taxable_paise=int(raw["taxable_paise"]),
        tax=_tax_from(raw.get("tax", {})),
        party_gstin=raw.get("party_gstin", ""),
        party_name=raw.get("party_name", ""),
        reverse_charge=bool(raw.get("reverse_charge", False)),
        row_ref=raw.get("row_ref", row_ref),
        ims_status=ImsStatus(raw["ims_status"]) if raw.get("ims_status") else None,
        itc_available=bool(raw.get("itc_available", True)),
        itc=_tax_from(itc) if itc is not None else None,
        is_amendment=bool(raw.get("is_amendment", False)),
        original_doc_number=raw.get("original_doc_number"),
        original_doc_date=date.fromisoformat(raw["original_doc_date"]) if raw.get("original_doc_date") else None,
        original_period=raw.get("original_period"),
        extra=dict(raw.get("extra", {})),
    )


@dataclass(frozen=True)
class Gstr2b:
    """One month's GSTR-2B for the business, as normalized documents."""

    recipient_gstin: str
    period: str
    documents: Tuple[Document, ...]

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "Gstr2b":
        docs: List[Document] = []
        for i, d in enumerate(raw.get("documents", [])):
            doc = document_from_dict(d, Source.GSTR2B, row_ref=f"gstr2b:{i + 1}")
            if doc.ims_status is None:
                doc = replace(doc, ims_status=ImsStatus.ACCEPTED)
            docs.append(doc)
        return cls(normalize_gstin(raw.get("recipient_gstin", "")), str(raw["period"]), tuple(docs))

