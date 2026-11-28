"""One-page-ish PDF summary for the CA (ReportLab)."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from gst.branding import PRODUCT_NAME
from gst.text.findings import problem_findings
from gst.text.format import format_inr
from gst.text.i18n import t

# A font with the rupee sign (₹). Bundled fonts in ReportLab lack it; fall back to "Rs." if none is found.
_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/Nirmala.ttf",
]
_LIGHT_COLOR = {"red": colors.HexColor("#c0262d"), "yellow": colors.HexColor("#a15c00"), "green": colors.HexColor("#1b7a3d")}


def _font() -> Optional[str]:
    if "NSBody" in pdfmetrics.getRegisteredFontNames():
        return "NSBody"
    for path in _FONT_CANDIDATES:
        if Path(path).exists():
            try:
                pdfmetrics.registerFont(TTFont("NSBody", path))
                return "NSBody"
            except Exception:  # pragma: no cover - broken font file
                continue
    return None


def _txt(s: str, unicode_font: bool) -> str:
    s = s if unicode_font else s.replace("₹", "Rs. ")
    return escape(s)


def render_pdf(view: Dict[str, Any], *, business_name: str, gstin: str, period_label: str, generated_at: str) -> bytes:
    font = _font()
    uni = font is not None
    base = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=base["BodyText"], fontName=font or "Helvetica", fontSize=10, leading=13)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#5b6660"))
    h1 = ParagraphStyle("h1", parent=body, fontSize=16, leading=20, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=body, fontSize=12, leading=16, spaceBefore=10, spaceAfter=4)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=14 * mm, title=f"{PRODUCT_NAME} — {business_name} — {period_label}")
    s = view["summary"]
    status = t(f"status.{view['overall']}")
    story: List = [
        Paragraph(_txt(f"{PRODUCT_NAME}: GST check for {period_label}", uni), h1),
        Paragraph(_txt(f"{business_name} · GSTIN {gstin}", uni), body),
        Spacer(1, 4),
        Paragraph(f'<font color="{_LIGHT_COLOR[view["overall"]].hexval()}"><b>{_txt(status, uni)}</b></font> · '
                  + _txt(f"{s['red']} to fix · {s['yellow']} to check · late fee so far {format_inr(s['late_fee_paise'])}", uni), body),
        Paragraph(_txt(f"Checked on {view['as_of']} · rules version {view['rules_version']}", uni), small),
    ]

    problems = problem_findings(view["findings"])
    story.append(Paragraph("What we found", h2))
    if not problems:
        story.append(Paragraph("Nothing to fix in what we could check.", body))
    for f in problems:
        mark = {"red": "FIX NOW", "yellow": "CHECK"}.get(f["light"], "OK")
        story.append(Paragraph(f'<font color="{_LIGHT_COLOR[f["light"]].hexval()}"><b>{mark}</b></font> '
                               f'[{f["check_id"]}] {_txt(f["text"], uni)}', body))
        e = f.get("explanation")
        if e and e.get("status") == "SUPPORTED":  # the CA is the reader: no "ask your CA" filler
            line = e["text"]
            if e.get("citations"):
                c = e["citations"][0]
                line += f" (Source: {c['title']})"
            story.append(Paragraph(_txt(line, uni), small))
        story.append(Spacer(1, 3))

    chase = next((f for f in view["findings"] if f["code"] == "C3_MISSING_IN_2B"), None)
    if chase:
        story.append(Paragraph("Suppliers to chase (bills missing from GSTR-2B)", h2))
        rows = [["Supplier", "GSTIN", "Bills", "Tax"]]
        for i in chase["items"]:
            rows.append([_txt(i["supplier_name"] or "—", uni), i["supplier_gstin"],
                         ", ".join(d["doc_number"] for d in i["docs"]), _txt(format_inr(i["tax_paise"]), uni)])
        table = Table(rows, repeatRows=1, colWidths=[55 * mm, 40 * mm, 50 * mm, 25 * mm])
        table.setStyle(TableStyle([
            ("FONT", (0, 0), (-1, -1), font or "Helvetica", 8),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ef")),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d1cc")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(table)

    story.append(Paragraph("Filing", h2))
    for f in view["findings"]:
        if f["code"] in ("C6_FILING_STATUS", "C6_TIME_BAR"):
            story.append(Paragraph(_txt(f["text"], uni), body))

    story.append(Paragraph("Not checked", h2))
    for n in view["not_checked"]:
        story.append(Paragraph(_txt("• " + n["text"], uni), body))

    story += [Spacer(1, 10), Paragraph(_txt(f"{view['disclaimer']} Generated {generated_at}. The Excel file has every invoice.", uni), small)]
    doc.build(story)
    return buf.getvalue()
