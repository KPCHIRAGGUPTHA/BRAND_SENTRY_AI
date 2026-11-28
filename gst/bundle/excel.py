"""Excel workbook for the CA: summary, every finding, one sheet per check, supplier chase list, not checked."""
from __future__ import annotations

import io
from decimal import Decimal
from typing import Any, Dict, List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from gst.model.money import HEADS
from gst.text.i18n import t

CHECK_TITLES = {
    "C1": "C1 Sales tax vs 3B", "C2": "C2 ITC vs 2B", "C3": "C3 Bills vs 2B", "C4": "C4 2B vs books",
    "C5": "C5 GSTR-1A warning", "C6": "C6 Filing", "C7": "C7 Tax type",
}
_FILL = {"red": "FDECEC", "yellow": "FFF4DC", "green": "E5F5EA"}
RUPEES = "#,##0.00"


def _rs(paise) -> Decimal:
    return (Decimal(paise or 0) / 100).quantize(Decimal("0.01"))


def _header(ws, cols: List[str]) -> None:
    ws.append(cols)
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EEF2EF")


def _doc_row(d: Dict[str, Any], prefix: str = "") -> List[Any]:
    tax = d.get("tax", {})
    return [prefix, d.get("party_gstin", ""), d.get("doc_type", ""), d.get("doc_number", ""), d.get("doc_date", ""),
            _rs(d.get("taxable_paise")), *[_rs(tax.get(h, 0)) for h in HEADS], d.get("ims_status", ""), d.get("row_ref", "")]


DOC_COLS = ["Side", "Party GSTIN", "Type", "Number", "Date", "Taxable (Rs)", "IGST", "CGST", "SGST", "Cess", "IMS", "Source row"]


def render_xlsx(view: Dict[str, Any], *, business_name: str, gstin: str, period_label: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    s = view["summary"]
    for row in [
        ["Business", business_name], ["GSTIN", gstin], ["Month", period_label],
        ["Status", t(f"status.{view['overall']}")], ["To fix", s["red"]], ["To check", s["yellow"]],
        ["Late fee so far (Rs)", _rs(s["late_fee_paise"])], ["Checked on", view["as_of"]],
        ["Rules version", view["rules_version"]], ["Note", view["disclaimer"]],
    ]:
        ws.append(row)
    ws["B7"].number_format = RUPEES
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 22, 60

    fs = wb.create_sheet("Findings")
    _header(fs, ["Colour", "Check", "Code", "What we found", "Amount (Rs)", "Why", "Source"])
    for f in view["findings"]:
        e = f.get("explanation") or {}
        cite = (e.get("citations") or [{}])[0]
        fs.append([f["light"], f["check_id"], f["code"], f["text"], _rs(f["amount_paise"]), e.get("text", ""), cite.get("title", "")])
        for cell in fs[fs.max_row]:
            cell.fill = PatternFill("solid", fgColor=_FILL[f["light"]])
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        fs.cell(fs.max_row, 5).number_format = RUPEES
    for col, width in zip("ABCDEFG", (8, 7, 28, 70, 14, 60, 40)):
        fs.column_dimensions[col].width = width

    for check, title in CHECK_TITLES.items():
        cs = wb.create_sheet(title)
        found = [f for f in view["findings"] if f["check_id"] == check]
        skipped = next((n for n in view["not_checked"] if n["id"] == check), None)
        if skipped:
            cs.append([skipped["text"]])
            continue
        if not found:
            cs.append(["Nothing found."])
            continue
        _header(cs, ["Code", "What we found", *DOC_COLS, "Notes"])
        for f in found:
            items = f.get("items") or []
            if not items:
                cs.append([f["code"], f["text"]])
            for item in items:
                if "docs" in item:  # supplier group (C3 missing)
                    for d in item["docs"]:
                        cs.append([f["code"], f["text"], *_doc_row(d, "books"), item.get("supplier_name", "")])
                elif "books" in item:  # matched pair
                    note = ", ".join(item.get("reasons", []))
                    cs.append([f["code"], f["text"], *_doc_row(item["books"], "books"), note])
                    cs.append([f["code"], "", *_doc_row(item["gstr2b"], "GSTR-2B"), note])
                else:  # 2B document
                    cs.append([f["code"], f["text"], *_doc_row(item, "GSTR-2B"), ""])
        for row in cs.iter_rows(min_row=2):
            for cell in row[7:12]:
                cell.number_format = RUPEES

    chase = next((f for f in view["findings"] if f["code"] == "C3_MISSING_IN_2B"), None)
    sc = wb.create_sheet("Supplier chase list")
    _header(sc, ["Supplier", "GSTIN", "Bills", "Tax (Rs)", "Message to send"])
    for i in (chase or {}).get("items", []):
        sc.append([i["supplier_name"], i["supplier_gstin"], ", ".join(d["doc_number"] for d in i["docs"]), _rs(i["tax_paise"]), i["chase_text"]])
        sc.cell(sc.max_row, 4).number_format = RUPEES
    sc.column_dimensions["E"].width = 90

    nc = wb.create_sheet("Not checked")
    for n in view["not_checked"]:
        nc.append([n["text"]])
    nc.column_dimensions["A"].width = 100

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
