"""Invoice-level checks from the matcher: C3 (books vs 2B, IMS buckets), C4 (2B not in books), C7 (head mismatch)."""
from __future__ import annotations

from collections import OrderedDict
from typing import Dict, Iterable, List, Sequence, Tuple

from gst.checks.findings import Finding, gap_light, percent
from gst.checks.matcher import PROBABLE, MatchResult, doc_2b_dict, match_documents
from gst.model import DocType, Document, Gstr2b, ImsStatus, TaxAmounts
from gst.rules import Light, Period, RulesConfig
from gst.text.format import format_date, format_inr, period_label
from gst.text.i18n import t


def eligible_books(purchases: Iterable[Document]) -> List[Document]:
    """Books documents that should appear in the business's GSTR-2B.
    Reverse-charge purchases and unregistered suppliers are left out (ITC there doesn't hinge on 2B)."""
    return [d for d in purchases if d.party_gstin and not d.reverse_charge]


def eligible_2b(gstr2b: Gstr2b) -> List[Document]:
    return [d for d in gstr2b.documents if not d.reverse_charge]


def _chase_text(business_name: str, business_gstin: str, period: Period, supplier_name: str,
                docs: Sequence[Document], locale: str) -> str:
    invoice_list = "; ".join(
        t("chase.invoice", locale, doc_number=d.doc_number, doc_date=format_date(d.doc_date), tax=format_inr(d.tax.total))
        for d in docs
    )
    return t("chase.supplier", locale, supplier_name=supplier_name or "Sir/Madam", business_name=business_name,
             business_gstin=business_gstin, period=period_label(period), invoice_list=invoice_list)


def check_invoices(
    rules: RulesConfig,
    purchases: Sequence[Document],
    gstr2b: Gstr2b,
    *,
    period: Period,
    business_name: str,
    business_gstin: str,
    locale: str = "en",
) -> Tuple[List[Finding], MatchResult]:
    books = eligible_books(purchases)
    result = match_documents(rules, books, eligible_2b(gstr2b))
    findings: List[Finding] = []
    books_itc = TaxAmounts.sum(d.signed_tax for d in books).total

    # C3: in books, not in 2B. Credit notes are left out: a credit note in your books reduces ITC
    # whatever the supplier reports, so it never puts ITC at risk.
    missing = [d for d in result.unmatched_books if d.doc_type is not DocType.CREDIT_NOTE]
    if missing:
        groups: "OrderedDict[str, List[Document]]" = OrderedDict()
        for d in sorted(missing, key=lambda d: (d.party_gstin, d.doc_date, d.doc_number)):
            groups.setdefault(d.party_gstin, []).append(d)
        items = []
        for gstin, docs in groups.items():
            name = next((d.party_name for d in docs if d.party_name), "")
            items.append({
                "supplier_gstin": gstin,
                "supplier_name": name,
                "tax_paise": sum(d.tax.total for d in docs),
                "docs": [d.to_dict() for d in docs],
                "chase_text": _chase_text(business_name, business_gstin, period, name, docs, locale),
            })
        amount = sum(i["tax_paise"] for i in items)
        findings.append(Finding("C3", "C3_MISSING_IN_2B", gap_light(rules, amount, books_itc), amount_paise=amount,
                                items=items, facts={"base_paise": books_itc}))

    probable = [p for p in result.pairs if p.kind == PROBABLE]
    if probable:
        findings.append(Finding("C3", "C3_PROBABLE_MATCH", Light.YELLOW,
                                amount_paise=sum(p.books.tax.total for p in probable),
                                items=[p.to_item() for p in probable]))

    for status, code, light in ((ImsStatus.PENDING, "C3_IMS_PENDING", Light.YELLOW),
                                (ImsStatus.REJECTED, "C3_IMS_REJECTED", Light.RED)):
        pairs = [p for p in result.pairs if p.gstr2b.ims_status is status]
        if pairs:
            findings.append(Finding("C3", code, light, amount_paise=sum(p.gstr2b.tax.total for p in pairs),
                                    items=[{"books": p.books.to_dict(), "gstr2b": doc_2b_dict(p.gstr2b)} for p in pairs]))

    # C4: in 2B, not in books. A row you rejected in IMS and don't have in your books is consistent.
    not_in_books = [d for d in result.unmatched_2b if d.ims_status is not ImsStatus.REJECTED]

    # A supplier credit note you haven't booked: the supplier reduced tax, so your ITC must come down too.
    # If 3B claims ITC per your books, it will exceed 2B (DRC-01C risk). Graded like C3.
    credit_notes = [d for d in not_in_books if d.doc_type is DocType.CREDIT_NOTE]
    if credit_notes:
        amount = sum(d.tax.total for d in credit_notes)
        findings.append(Finding(
            "C4", "C4_CREDIT_NOTE_NOT_IN_BOOKS", gap_light(rules, amount, books_itc), amount_paise=amount,
            by_head_paise={h: v for h, v in TaxAmounts.sum(d.tax for d in credit_notes).heads().items() if v},
            items=[doc_2b_dict(d) for d in credit_notes],
            facts={"base_paise": books_itc, "pct": percent(amount, books_itc)},
        ))

    extra = [d for d in not_in_books if d.doc_type is not DocType.CREDIT_NOTE]
    if extra:
        findings.append(Finding("C4", "C4_NOT_IN_BOOKS", Light.YELLOW, amount_paise=sum(d.tax.total for d in extra),
                                items=[doc_2b_dict(d) for d in extra]))

    heads = [p for p in result.pairs if p.head_mismatch]
    if heads:
        findings.append(Finding(
            "C7", "C7_INVOICE_HEAD_MISMATCH", Light.YELLOW, amount_paise=sum(p.books.tax.total for p in heads),
            items=[{"books": p.books.to_dict(), "gstr2b": doc_2b_dict(p.gstr2b)} for p in heads],
        ))
    return findings, result
