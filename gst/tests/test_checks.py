"""Unit tests for the model, matcher, head-mismatch split, severity, and each check's edge cases."""
from datetime import date

import pytest

from gst.checks import BusinessProfile, MonthInputs, match_documents, normalize_doc_number, run_checks
from gst.checks.findings import gap_light, percent, worst
from gst.checks.heads import split_head_mismatch
from gst.checks.returns import check_hard_lock, check_itc, check_outward
from gst.checks.findings import Finding
from gst.model import DocType, Document, Gstr2b, Gstr3bFigures, ImsStatus, Source, TaxAmounts, document_from_dict
from gst.rules import Light, Period, ReturnType, TurnoverBand, due_date

S1, S2 = "29BBBBB0002B1ZN", "27CCCCC0003C1ZH"
BIZ = BusinessProfile("Test Shop", "29AAAAA0001A1ZX", TurnoverBand.UPTO_1_5CR)
OCT = Period(2026, 10)


def doc(number, gstin=S1, day=5, taxable=100000, source=Source.PURCHASE_REGISTER, doc_type=DocType.INVOICE, **kw):
    tax = kw.pop("tax", TaxAmounts(cgst=9000, sgst=9000))
    return Document(source, doc_type, number, date(2026, 10, day), taxable, tax, party_gstin=gstin, **kw)


def twob(number, **kw):
    kw.setdefault("ims_status", ImsStatus.ACCEPTED)
    return doc(number, source=Source.GSTR2B, **kw)


# --- model --------------------------------------------------------------------

def test_tax_amounts_arithmetic_and_validation():
    a = TaxAmounts(igst=100, cgst=50, sgst=50)
    assert (a + a).total == 400 and (a - a) == TaxAmounts() and a.scaled(-1).igst == -100
    assert a.nonzero() == {"IGST": 100, "CGST": 50, "SGST": 50}
    with pytest.raises(TypeError):
        TaxAmounts(igst=1.5)
    with pytest.raises(ValueError):
        TaxAmounts.from_heads({"VAT": 1})


def test_document_rejects_negative_amounts_and_normalizes_gstin():
    with pytest.raises(ValueError, match="positive"):
        doc("X", taxable=-1)
    assert doc("X", gstin=" 29bbbbb0002b1zn ").party_gstin == S1


def test_available_itc_defaults():
    assert twob("A").available_itc == TaxAmounts(cgst=9000, sgst=9000)
    assert twob("A", doc_type=DocType.CREDIT_NOTE).available_itc == TaxAmounts(cgst=-9000, sgst=-9000)
    assert twob("A", itc_available=False).available_itc == TaxAmounts()
    assert twob("A", itc=TaxAmounts(cgst=1)).available_itc == TaxAmounts(cgst=1)


def test_2b_from_dict_defaults_ims_to_accepted():
    g = Gstr2b.from_dict({"period": "2026-10", "documents": [
        {"doc_number": "1", "doc_date": "2026-10-01", "taxable_paise": 1, "tax": {"igst": 1}}]})
    assert g.documents[0].ims_status is ImsStatus.ACCEPTED and g.documents[0].row_ref == "gstr2b:1"


# --- invoice numbers & matcher ---------------------------------------------------

@pytest.mark.parametrize("a, b", [
    ("INV/001", "inv-1"), ("INV 1", "INV1"), ("SLT/CN/01", "slt-cn-1"), ("A.12#3", "a12-3"),
    ("2026-27/005", "2026/27/5"), ("000", "0"), ("DN-7", "DN7"),
])
def test_normalize_doc_number_equal(a, b):
    assert normalize_doc_number(a) == normalize_doc_number(b)


@pytest.mark.parametrize("a, b", [("INV-10", "INV-1"), ("A1", "B1"), ("INV-1", "INV-1A")])
def test_normalize_doc_number_different(a, b):
    assert normalize_doc_number(a) != normalize_doc_number(b)


def test_exact_match_and_rounding_tolerance(rules):
    r = match_documents(rules, [doc("A/1", taxable=100099)], [twob("a-1")])
    assert r.summary() == {"exact": 1, "probable": 0, "unmatched_books": 0, "unmatched_2b": 0}
    r = match_documents(rules, [doc("A/1", taxable=100101)], [twob("A/1")])
    assert r.pairs[0].kind == "probable" and r.pairs[0].reasons == ("taxable_value_differs",)


def test_date_tolerance_boundary(rules):
    assert match_documents(rules, [doc("A", day=5)], [twob("A", day=8)]).pairs[0].kind == "exact"
    assert match_documents(rules, [doc("A", day=5)], [twob("A", day=9)]).pairs[0].reasons == ("date_differs",)


def test_same_number_from_two_suppliers_never_cross_matches(rules):
    r = match_documents(rules, [doc("101", gstin=S1), doc("101", gstin=S2)], [twob("101", gstin=S2)])
    assert [(p.books.party_gstin, p.kind) for p in r.pairs] == [(S2, "exact")]
    assert [d.party_gstin for d in r.unmatched_books] == [S1]


def test_credit_note_only_matches_credit_note(rules):
    r = match_documents(rules, [doc("5", doc_type=DocType.CREDIT_NOTE)], [twob("5")])
    assert r.summary()["exact"] == 0 and len(r.unmatched_books) == 1


def test_amendment_matches_through_original_number(rules):
    amended = twob("A-9R", is_amendment=True, original_doc_number="A-9")
    r = match_documents(rules, [doc("A/9")], [amended])
    assert r.pairs[0].kind == "probable" and r.pairs[0].reasons == ("number_amended",)


def test_different_number_same_amounts_is_probable_only_when_unique(rules):
    r = match_documents(rules, [doc("X-1")], [twob("Y-9")])
    assert r.pairs[0].kind == "probable" and r.pairs[0].reasons == ("number_differs",)
    r = match_documents(rules, [doc("X-1")], [twob("Y-9"), twob("Y-10")])
    assert r.pairs == [] and len(r.unmatched_2b) == 2


def test_head_mismatch_flag(rules):
    r = match_documents(rules, [doc("A")], [twob("A", tax=TaxAmounts(igst=18000))])
    assert r.pairs[0].kind == "exact" and r.pairs[0].head_mismatch


def test_matcher_is_order_independent(rules):
    books = [doc("1"), doc("2", day=6), doc("3", gstin=S2)]
    gs = [twob("3", gstin=S2), twob("2", day=6), twob("1")]
    a = match_documents(rules, books, gs).summary()
    b = match_documents(rules, list(reversed(books)), list(reversed(gs))).summary()
    assert a == b == {"exact": 3, "probable": 0, "unmatched_books": 0, "unmatched_2b": 0}


# --- head split & severity ------------------------------------------------------

def test_split_head_mismatch_cases():
    s = split_head_mismatch(TaxAmounts(igst=550000, cgst=-225000, sgst=-225000), 100)
    assert s.shifted_paise == 450000 and s.positive_side == "IGST" and s.residual == TaxAmounts(igst=100000)
    s = split_head_mismatch(TaxAmounts(igst=500, cgst=500), 100)  # same direction: no mismatch
    assert s.shifted_paise == 0 and s.residual == TaxAmounts(igst=500, cgst=500)
    s = split_head_mismatch(TaxAmounts(igst=60, cgst=-50), 100)  # rounding only
    assert s.shifted_paise == 0 and s.residual == TaxAmounts()
    s = split_head_mismatch(TaxAmounts(igst=-1000, cgst=700, sgst=300, cess=200), 100)
    assert s.shifted_paise == 1000 and s.positive_side == "CGST+SGST" and s.residual == TaxAmounts(cess=200)


def test_gap_light_bands(rules):
    assert gap_light(rules, 0, 100) == Light.GREEN
    assert gap_light(rules, 100000, 10**12) == Light.RED       # >= Rs 1,000
    assert gap_light(rules, 99999, 10**12) == Light.YELLOW     # < Rs 1,000 and tiny %
    assert gap_light(rules, 1000, 100000) == Light.RED         # 1% of base
    assert gap_light(rules, 999, 100000) == Light.YELLOW
    assert gap_light(rules, 1, 0) == Light.RED                 # nothing expected, something claimed
    assert percent(1, 3) == "33.33" and percent(1, 0) is None
    assert worst([Light.GREEN, Light.YELLOW]) == Light.YELLOW and worst([]) == Light.GREEN


# --- individual checks --------------------------------------------------------

def test_c2_interest_only_once_3b_filed(rules):
    g = Gstr2b("x", "2026-10", (twob("A"),))
    claimed = Gstr3bFigures(itc_all_other=TaxAmounts(cgst=9000 + 50000, sgst=9000 + 50000))
    due = due_date(rules, ReturnType.GSTR3B, OCT)
    unfiled = check_itc(rules, g, claimed, due, None, date(2026, 11, 15))
    assert unfiled[0].code == "C2_EXCESS_ITC" and unfiled[0].facts["interest_if_utilised_paise"] is None
    filed = check_itc(rules, g, claimed, due, date(2026, 11, 20), date(2026, 12, 30))
    # Rs 1,000 x 18% x 40/365 = Rs 19.73
    assert filed[0].facts["interest_if_utilised_paise"] == 1973 and filed[0].facts["interest_days"] == 40
    assert filed[0].rules[0].key == "interest_excess_itc_utilised_rate_pct"


def test_c2_pending_and_rejected_are_not_available(rules):
    g = Gstr2b("x", "2026-10", (twob("A"), twob("B", ims_status=ImsStatus.PENDING), twob("C", ims_status=ImsStatus.REJECTED)))
    claimed = Gstr3bFigures(itc_all_other=TaxAmounts(cgst=27000, sgst=27000))
    f = check_itc(rules, g, claimed, due_date(rules, ReturnType.GSTR3B, OCT), None, date(2026, 11, 1))
    assert f[0].by_head_paise == {"CGST": 18000, "SGST": 18000}


def test_c2_unclaimed_itc_is_yellow(rules):
    g = Gstr2b("x", "2026-10", (twob("A"),))
    f = check_itc(rules, g, Gstr3bFigures(), due_date(rules, ReturnType.GSTR3B, OCT), None, date(2026, 11, 1))
    assert [(x.code, x.light) for x in f] == [("C2_ITC_NOT_CLAIMED", Light.YELLOW)]


def test_c1_3b_higher_is_yellow(rules):
    f = check_outward(rules, TaxAmounts(cgst=1000), "gstr1", Gstr3bFigures(outward_taxable=TaxAmounts(cgst=50000)))
    assert [(x.code, x.light, x.amount_paise) for x in f] == [("C1_3B_HIGHER", Light.YELLOW, 49000)]


def test_c5_needs_hard_lock_period_and_unfiled_3b(rules):
    gap = [Finding("C1", "C1_OUTWARD_GAP", Light.RED)]
    assert check_hard_lock(rules, Period(2025, 7), gap, gstr3b_filed=False).code == "C5_FIX_GSTR1_BEFORE_3B"
    assert check_hard_lock(rules, Period(2025, 6), gap, gstr3b_filed=False) is None   # before hard-lock
    assert check_hard_lock(rules, Period(2025, 7), gap, gstr3b_filed=True) is None     # too late for GSTR-1A route
    rcm_only = [Finding("C1", "C1_RCM_LIABILITY_GAP", Light.RED)]
    assert check_hard_lock(rules, Period(2025, 7), rcm_only, gstr3b_filed=False) is None


def test_c3_excludes_rcm_unregistered_and_credit_notes(rules):
    purchases = [
        doc("R1", reverse_charge=True), doc("U1", gstin=""),
        doc("CN1", doc_type=DocType.CREDIT_NOTE), doc("I1"),
    ]
    rep = run_checks(rules, BIZ, MonthInputs(OCT, purchases=purchases, gstr2b=Gstr2b("x", "2026-10", ())), date(2026, 11, 1))
    c3 = [f for f in rep.findings if f.code == "C3_MISSING_IN_2B"][0]
    assert [d["doc_number"] for i in c3.items for d in i["docs"]] == ["I1"]
    assert rep.match_summary == {"exact": 0, "probable": 0, "unmatched_books": 2, "unmatched_2b": 0}


def test_c3_chase_text_lists_every_invoice_for_the_supplier(rules):
    purchases = [doc("A-1", party_name="Lakshmi"), doc("A-2", day=9, party_name="Lakshmi")]
    rep = run_checks(rules, BIZ, MonthInputs(OCT, purchases=purchases, gstr2b=Gstr2b("x", "2026-10", ())), date(2026, 11, 1))
    item = [f for f in rep.findings if f.code == "C3_MISSING_IN_2B"][0].items[0]
    assert "A-1 dated 05-10-2026 (tax ₹180); A-2 dated 09-10-2026 (tax ₹180)" in item["chase_text"]
    assert item["chase_text"].startswith("Hello Lakshmi, this is Test Shop (GSTIN 29AAAAA0001A1ZX).")


def test_nothing_uploaded_is_at_least_yellow(rules):
    rep = run_checks(rules, BIZ, MonthInputs(OCT), date(2026, 10, 1))
    assert rep.overall == Light.YELLOW
    skipped = {n["id"]: n for n in rep.not_checked if n["reason"] == "missing_input"}
    assert set(skipped) == {"C1", "C2", "C3", "C4", "C5"}
    assert skipped["C2"]["upload"] == ["gstr2b", "gstr3b"]
    assert [n["id"] for n in rep.not_checked if n["reason"] == "not_in_v1"] == ["ITC_IMPORTS", "ITC_INWARD_RCM", "ITC_ISD"]
    assert [f.code for f in rep.findings] == ["C6_FILING_STATUS", "C6_FILING_STATUS"]


def test_c6_time_bar_and_old_period(rules):
    rep = run_checks(rules, BIZ, MonthInputs(Period(2023, 12)), date(2026, 11, 28))
    codes = [(f.code, f.facts.get("return_type"), f.light) for f in rep.findings]
    assert ("C6_TIME_BAR", "GSTR3B", Light.RED) in codes
    with pytest.raises(Exception):
        run_checks(rules, BIZ, MonthInputs(Period(2020, 12)), date(2026, 11, 28))  # GSTR-1 rule not available


def test_c6_late_fee_before_june_2021_says_ask_ca(rules):
    from gst.checks.status import check_return_status

    f = check_return_status(rules, ReturnType.GSTR3B, Period(2021, 5), None, date(2021, 7, 1),
                            is_nil=False, turnover_band=TurnoverBand.UPTO_1_5CR)
    assert f[0].facts["late_fee_paise"] is None and f[0].facts["late_fee_note"] == "ask_ca"


def test_report_is_deterministic(rules):
    purchases = [doc("A"), doc("B", gstin=S2, tax=TaxAmounts(igst=18000))]
    inputs = MonthInputs(OCT, purchases=purchases, gstr2b=Gstr2b("x", "2026-10", (twob("A"),)))
    assert run_checks(rules, BIZ, inputs, date(2026, 11, 1)).to_dict() == run_checks(rules, BIZ, inputs, date(2026, 11, 1)).to_dict()


def test_document_from_dict_round_trip():
    d = document_from_dict({"doc_number": "A", "doc_date": "2026-10-01", "taxable_paise": 5, "tax": {"igst": 1},
                            "doc_type": "debit_note", "reverse_charge": True}, Source.GSTR2B)
    assert d.doc_type is DocType.DEBIT_NOTE and d.reverse_charge and d.tax == TaxAmounts(igst=1)


def test_green_report_still_lists_what_was_not_checked(rules):
    rep = run_checks(rules, BIZ, MonthInputs(OCT, gstr1_filed_on=date(2026, 11, 10)), date(2026, 11, 1))
    assert {"ITC_IMPORTS", "ITC_INWARD_RCM", "ITC_ISD"} <= {n["id"] for n in rep.not_checked}


def test_rcm_not_checked_without_purchase_register(rules):
    from gst.model import Gstr1Figures

    f3b = Gstr3bFigures(inward_reverse_charge=TaxAmounts(cgst=100))
    rep = run_checks(rules, BIZ, MonthInputs(OCT, gstr1=Gstr1Figures(), gstr3b=f3b), date(2026, 11, 1))
    assert {"id": "C1_RCM", "reason": "missing_input", "upload": ["purchase_register"]} in rep.not_checked
    rep = run_checks(rules, BIZ, MonthInputs(OCT, gstr1=Gstr1Figures(), gstr3b=Gstr3bFigures()), date(2026, 11, 1))
    assert "C1_RCM" not in {n["id"] for n in rep.not_checked}


def test_credit_note_in_2b_not_in_books(rules):
    cn = twob("CN-9", doc_type=DocType.CREDIT_NOTE, tax=TaxAmounts(cgst=60000, sgst=60000))
    rejected_cn = twob("CN-10", doc_type=DocType.CREDIT_NOTE, ims_status=ImsStatus.REJECTED)
    inputs = MonthInputs(OCT, purchases=[doc("A")], gstr2b=Gstr2b("x", "2026-10", (twob("A"), cn, rejected_cn)))
    rep = run_checks(rules, BIZ, inputs, date(2026, 11, 1))
    f = [x for x in rep.findings if x.code == "C4_CREDIT_NOTE_NOT_IN_BOOKS"]
    assert len(f) == 1 and f[0].amount_paise == 120000 and f[0].light == Light.RED
    assert [i["doc_number"] for i in f[0].items] == ["CN-9"]          # rejected CN left out
    assert not [x for x in rep.findings if x.code == "C4_NOT_IN_BOOKS"]  # credit notes aren't double-listed


def test_small_credit_note_is_yellow_by_bands(rules):
    cn = twob("CN-9", doc_type=DocType.CREDIT_NOTE, tax=TaxAmounts(cgst=400, sgst=400))
    big_books = [doc("A", tax=TaxAmounts(cgst=900000, sgst=900000))]
    inputs = MonthInputs(OCT, purchases=big_books, gstr2b=Gstr2b("x", "2026-10", (twob("A", tax=TaxAmounts(cgst=900000, sgst=900000)), cn)))
    f = [x for x in run_checks(rules, BIZ, inputs, date(2026, 11, 1)).findings if x.code == "C4_CREDIT_NOTE_NOT_IN_BOOKS"][0]
    assert f.light == Light.YELLOW  # Rs 8 on Rs 18,000 of ITC: under Rs 1,000 and under 1%
