"""Value parsing, GSTIN, column auto-mapping, register parsing (CSV + XLSX) and manual entry."""
import io
from datetime import date, datetime

import pytest

from gst.model import DocType, Source, TaxAmounts, gstin_checksum, is_valid_gstin
from gst.parsers.columns import header_fingerprint, propose_mapping, validate_mapping
from gst.parsers.manual import ManualEntryError, parse_gstr1_manual, parse_gstr3b_manual
from gst.parsers.registers import parse_register
from gst.parsers.tables import TableReadError, read_table
from gst.parsers.values import ValueParseError, parse_date, parse_money_paise, parse_yes_no, text_or_empty

# --- values -----------------------------------------------------------------

@pytest.mark.parametrize("raw, paise", [
    ("1,18,000.50", 11800050), ("₹ 500", 50000), ("Rs. 1,000", 100000), ("INR 25", 2500),
    ("(250.00)", -25000), ("-250", -25000), ("250.00-", -25000), (1180.4999999, 118050),
    (1180.494, 118049), (100, 10000), ("", 0), (None, 0), ("0.005", 1), ("  42.1 ", 4210),
])
def test_parse_money(raw, paise):
    assert parse_money_paise(raw) == paise


@pytest.mark.parametrize("raw", ["abc", "1.2.3", True, "NaN"])
def test_parse_money_rejects(raw):
    with pytest.raises(ValueParseError):
        parse_money_paise(raw)


@pytest.mark.parametrize("raw, expected", [
    ("05-10-2026", date(2026, 10, 5)), ("05/10/2026", date(2026, 10, 5)), ("05.10.2026", date(2026, 10, 5)),
    ("5-Oct-2026", date(2026, 10, 5)), ("05-Oct-26", date(2026, 10, 5)), ("5 October 2026", date(2026, 10, 5)),
    ("2026-10-05", date(2026, 10, 5)), ("05/10/26", date(2026, 10, 5)), ("05-10-2026 00:00:00", date(2026, 10, 5)),
    (datetime(2026, 10, 5, 13, 0), date(2026, 10, 5)), (date(2026, 10, 5), date(2026, 10, 5)),
    (46300, date(2026, 10, 5)),  # Excel serial
])
def test_parse_date_is_day_first(raw, expected):
    assert parse_date(raw) == expected


@pytest.mark.parametrize("raw", ["", None, "31-02-2026", "13/13/2026", 12, "tomorrow"])
def test_parse_date_rejects(raw):
    with pytest.raises(ValueParseError):
        parse_date(raw)


def test_yes_no_and_text():
    assert parse_yes_no("Y") and parse_yes_no("Yes") and parse_yes_no(True) and parse_yes_no("RCM")
    assert not parse_yes_no("N") and not parse_yes_no("") and not parse_yes_no(None)
    with pytest.raises(ValueParseError):
        parse_yes_no("maybe")
    assert text_or_empty(101.0) == "101" and text_or_empty(None) == "" and text_or_empty(" A/1 ") == "A/1"


# --- GSTIN ------------------------------------------------------------------

def test_gstin_checksum_matches_published_sample():
    assert gstin_checksum("27AAPFU0939F1Z") == "V"
    assert is_valid_gstin("27AAPFU0939F1ZV") and is_valid_gstin(" 27aapfu0939f1zv ")


@pytest.mark.parametrize("bad", ["27AAPFU0939F1ZW", "27AAPFU0939F1Z", "2AAPFU0939F1ZVX", "", None, "27AAPFU0939F0ZV"])
def test_gstin_rejects_bad(bad):
    assert not is_valid_gstin(bad)


# --- tables + column mapping --------------------------------------------------

TALLY = (
    "Sri Ganesh Stores\n"
    "Purchase Register\n"
    "Date,Particulars,Voucher Type,Voucher No.,Supplier Invoice No.,Supplier Invoice Date,GSTIN/UIN,Taxable Value,Integrated Tax Amount,Central Tax Amount,State Tax Amount\n"
    "03-10-2026,Sri Lakshmi Traders,Purchase,1,SLT/001,02-10-2026,29BBBBB0002B1ZN,10000,0,900,900\n"
)


def test_header_row_found_below_title_rows_and_specific_columns_win():
    table = read_table("p.csv", TALLY.encode())
    p = propose_mapping(table.rows, "purchase")
    assert p.header_row == 2
    h = p.headers
    assert h[p.mapping["doc_number"]] == "Supplier Invoice No."   # not the internal Voucher No.
    assert h[p.mapping["doc_date"]] == "Supplier Invoice Date"    # not the voucher Date
    assert h[p.mapping["party_gstin"]] == "GSTIN/UIN"
    assert not p.missing_required and not p.needs_confirmation
    assert "Voucher No." in p.unmapped_columns and "Date" in p.unmapped_columns


def test_fingerprint_ignores_case_and_punctuation():
    assert header_fingerprint(["Invoice No.", "GSTIN"]) == header_fingerprint(["invoice no", "gstin"])
    assert header_fingerprint(["Invoice No."]) != header_fingerprint(["Bill No."])


def test_missing_required_columns_need_confirmation():
    rows = [["Invoice No", "Invoice Date", "Party Name", "Amount"]]
    p = propose_mapping(rows, "purchase")
    assert set(p.missing_required) == {"party_gstin", "taxable_value", "igst|cgst|sgst"}
    assert p.needs_confirmation


def test_no_header_row_is_an_error():
    with pytest.raises(ValueError, match="header"):
        propose_mapping([["a", "b"], ["1", "2"]], "sales")


def test_validate_mapping_problems():
    assert validate_mapping("sales", {"doc_number": 0, "doc_date": 1, "taxable_value": 2, "cgst": 3}, 4) == []
    problems = validate_mapping("sales", {"doc_number": 0, "doc_date": 0, "colour": 1, "taxable_value": 9}, 4)
    assert any("Unknown field" in p for p in problems)
    assert any("out of range" in p for p in problems)
    assert any("same column" in p for p in problems)
    assert any("tax column" in p for p in problems)


def test_unsupported_file_types():
    with pytest.raises(TableReadError, match=".xls"):
        read_table("old.xls", b"")
    with pytest.raises(TableReadError):
        read_table("notes.pdf", b"")
    with pytest.raises(TableReadError, match="valid .xlsx"):
        read_table("broken.xlsx", b"not a zip")


def test_csv_semicolon_and_cp1252():
    content = "Invoice No;Invoice Date;Taxable Value;CGST;SGST\nA1;01-10-2026;100;9;9\n".encode("cp1252")
    table = read_table("s.csv", content)
    assert table.rows[1] == ["A1", "01-10-2026", "100", "9", "9"]


# --- register parsing ----------------------------------------------------------

SALES = (
    "Invoice No,Invoice Date,Party GSTIN,Type,Taxable Value,IGST,CGST,SGST,Reverse Charge\n"
    "INV-1,01-10-2026,29NNNNN0013N1ZH,Sale,1000,0,90,90,N\n"
    "CN-1,02-10-2026,29NNNNN0013N1ZH,Credit Note,100,0,9,9,N\n"
    "CN-2,02-10-2026,,,-200,0,-18,-18,\n"           # negative amounts and no type -> credit note
    "DN-1,03-10-2026,33FFFFF0006F1ZU,Debit Note,50,9,0,0,\n"
    ",,,,,,,,\n"                                     # blank
    "Total,,,,1000,9,153,153,\n"                     # total row
    "BAD-1,32-10-2026,,Sale,10,0,1,1,\n"             # bad date
    "BAD-2,03-10-2026,,Sale,10,0,-1,1,\n"            # mixed signs
    "BAD-3,03-10-2026,,Sale,-10,0,-1,-1,\n"          # negative on an invoice
    "BAD-4,03-10-2026,,Receipt,10,0,1,1,\n"          # unknown type
    "INV-2,04-10-2026,29XXXXX0000X1ZX,Sale,500,0,45,45,N\n"  # invalid GSTIN: kept with a warning
)


def test_parse_sales_register():
    table = read_table("sales.csv", SALES.encode())
    p = propose_mapping(table.rows, "sales")
    r = parse_register(table, p)
    by_no = {d.doc_number: d for d in r.documents}
    assert set(by_no) == {"INV-1", "CN-1", "CN-2", "DN-1", "INV-2"}
    assert by_no["CN-1"].doc_type is DocType.CREDIT_NOTE
    assert by_no["CN-2"].doc_type is DocType.CREDIT_NOTE and by_no["CN-2"].taxable_paise == 20000
    assert by_no["CN-2"].signed_tax == TaxAmounts(cgst=-1800, sgst=-1800)
    assert by_no["DN-1"].doc_type is DocType.DEBIT_NOTE
    assert by_no["INV-1"].source is Source.SALES_REGISTER and by_no["INV-1"].row_ref == "sales.csv:2"
    assert r.skipped_blank_or_total == 2
    assert [e.row for e in r.errors] == [8, 9, 10, 11]
    assert any("doesn't look valid" in w.message for w in r.warnings)


def test_purchase_without_gstin_is_warned_not_dropped():
    csv_text = "Supplier GSTIN,Bill No,Bill Date,Taxable Value,CGST,SGST\n,B1,01-10-2026,100,9,9\n"
    table = read_table("p.csv", csv_text.encode())
    r = parse_register(table, propose_mapping(table.rows, "purchase"))
    assert len(r.documents) == 1 and "unregistered" in r.warnings[0].message


def test_confirmed_manual_mapping_overrides_auto():
    csv_text = "No,When,Value,Tax A,Tax B\nX1,01-10-2026,100,9,9\n"
    table = read_table("s.csv", csv_text.encode())
    rows = [["Invoice No", "Invoice Date", "Taxable Value", "CGST", "SGST"]] + table.rows[1:]
    proposal = propose_mapping(rows, "sales")
    proposal.headers = table.rows[0]
    r = parse_register(table, proposal, {"doc_number": 0, "doc_date": 1, "taxable_value": 2, "cgst": 3, "sgst": 4})
    assert r.documents[0].tax == TaxAmounts(cgst=900, sgst=900)
    with pytest.raises(ValueError):
        parse_register(table, proposal, {"doc_number": 0})


def test_xlsx_register_with_numeric_cells_and_dates():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Purchase Register"])
    ws.append(["Supplier Invoice No.", "Supplier Invoice Date", "GSTIN of Supplier", "Taxable Value", "IGST", "CGST", "SGST"])
    ws.append([101, datetime(2026, 10, 5), "27CCCCC0003C1ZH", 20000.5, 3600.09, None, None])
    buf = io.BytesIO()
    wb.save(buf)
    table = read_table("p.xlsx", buf.getvalue())
    r = parse_register(table, propose_mapping(table.rows, "purchase"))
    d = r.documents[0]
    assert d.doc_number == "101" and d.doc_date == date(2026, 10, 5)
    assert d.taxable_paise == 2000050 and d.tax == TaxAmounts(igst=360009)
    assert d.row_ref == "p.xlsx:3"


# --- manual entry ------------------------------------------------------------

def test_manual_gstr3b():
    f = parse_gstr3b_manual({
        "3.1a": {"igst": "1,000.50", "cgst": 90, "sgst": "90", "cess": "0"},
        "3.1b": {"igst": "10"},
        "4A5": {"IGST": "5"},
        "4B2": {"cgst": "1"},
    })
    assert f.outward_taxable == TaxAmounts(igst=100050, cgst=9000, sgst=9000)
    assert f.outward_liability == TaxAmounts(igst=101050, cgst=9000, sgst=9000)
    assert f.itc_all_other == TaxAmounts(igst=500)
    assert f.inward_reverse_charge == TaxAmounts()
    assert f.other["4B2"] == TaxAmounts(cgst=100)


def test_manual_utgst_counts_as_sgst():
    assert parse_gstr3b_manual({"3.1a": {"utgst": "5"}}).outward_taxable == TaxAmounts(sgst=500)


@pytest.mark.parametrize("raw, message", [
    ({"9.9": {}}, "Unknown GSTR-3B tables"),
    ({"3.1a": {"vat": "1"}}, "unknown tax head"),
    ({"3.1a": {"igst": "-1"}}, "negative"),
    ({"3.1a": {"igst": "abc"}}, "Not an amount"),
    ({"3.1a": "100"}, "per tax head"),
])
def test_manual_gstr3b_rejects(raw, message):
    with pytest.raises(ManualEntryError, match=message):
        parse_gstr3b_manual(raw)


def test_manual_gstr1():
    assert parse_gstr1_manual({"outward_liability": {"igst": "10"}}).outward_liability == TaxAmounts(igst=1000)
    assert parse_gstr1_manual({"cgst": "1", "sgst": "1"}).outward_liability == TaxAmounts(cgst=100, sgst=100)
