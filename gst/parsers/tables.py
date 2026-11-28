"""Reads CSV or XLSX bytes into rows of cell values. No interpretation."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any, List, Optional

MAX_ROWS = 50000


class TableReadError(ValueError):
    pass


@dataclass(frozen=True)
class RawTable:
    name: str
    rows: List[List[Any]]


def _decode(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise TableReadError("Could not read the file's text encoding")


def read_csv(name: str, content: bytes) -> RawTable:
    text = _decode(content)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [row for row in csv.reader(io.StringIO(text), dialect)]
    if len(rows) > MAX_ROWS:
        raise TableReadError(f"Too many rows (max {MAX_ROWS})")
    return RawTable(name, rows)


def read_xlsx(name: str, content: bytes, sheet: Optional[str] = None) -> RawTable:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise TableReadError("Excel support needs openpyxl") from exc
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise TableReadError("This doesn't look like a valid .xlsx file") from exc
    try:
        ws = wb[sheet] if sheet else wb.worksheets[0]
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append(list(row))
            if len(rows) > MAX_ROWS:
                raise TableReadError(f"Too many rows (max {MAX_ROWS})")
    finally:
        wb.close()
    return RawTable(name, rows)


def read_table(name: str, content: bytes, sheet: Optional[str] = None) -> RawTable:
    lower = name.lower()
    if lower.endswith(".csv") or lower.endswith(".txt"):
        return read_csv(name, content)
    if lower.endswith(".xlsx"):
        return read_xlsx(name, content, sheet)
    if lower.endswith(".xls"):
        raise TableReadError("Old .xls files aren't supported yet. Please save as .xlsx or .csv.")
    raise TableReadError("Please upload a .csv or .xlsx file")
