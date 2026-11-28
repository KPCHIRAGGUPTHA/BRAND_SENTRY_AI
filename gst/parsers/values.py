"""Cell value parsing for Indian accounting exports: money -> paise, day-first dates, yes/no."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Optional

_PAISE = Decimal("0.01")
_EXCEL_EPOCH = date(1899, 12, 30)
_EXCEL_SERIAL_MIN, _EXCEL_SERIAL_MAX = 20000, 80000  # roughly 1954..2119; outside this it isn't a date

_DATE_FORMATS = (
    "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y",
    "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y",
    "%Y-%m-%d", "%Y/%m/%d",
)


class ValueParseError(ValueError):
    pass


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def parse_money_paise(value: Any) -> int:
    """'1,18,000.50' / '₹ 500' / '(250.00)' / 1180.4999999 -> paise. Blank -> 0. Rounds half-up to paise."""
    if is_blank(value):
        return 0
    if isinstance(value, bool):
        raise ValueParseError(f"Not an amount: {value!r}")
    if isinstance(value, (int, Decimal)):
        amount = Decimal(value)
    elif isinstance(value, float):
        amount = Decimal(repr(value))
    else:
        text = str(value).strip()
        negative = text.startswith("(") and text.endswith(")")
        text = re.sub(r"(?i)(₹|rs\.?|inr)", "", text.strip("()"))
        text = text.replace(",", "").replace(" ", "")
        if text.endswith("-"):  # some exports write 250.00-
            negative, text = True, text[:-1]
        try:
            amount = Decimal(text)
        except InvalidOperation as exc:
            raise ValueParseError(f"Not an amount: {value!r}") from exc
        if negative:
            amount = -amount
    if not amount.is_finite():
        raise ValueParseError(f"Not an amount: {value!r}")
    return int((amount.quantize(_PAISE, rounding=ROUND_HALF_UP) * 100).to_integral_value())


def parse_date(value: Any) -> date:
    """Day-first dates as Indian exports write them, datetime cells, or Excel serial numbers."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if _EXCEL_SERIAL_MIN <= value <= _EXCEL_SERIAL_MAX:
            return _EXCEL_EPOCH + timedelta(days=int(value))
        raise ValueParseError(f"Not a date: {value!r}")
    text = str(value or "").strip()
    if not text:
        raise ValueParseError("Date is empty")
    text = re.sub(r"\s+00:00(:00)?$", "", text)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueParseError(f"Not a date: {value!r}")


_YES = {"y", "yes", "true", "1", "rcm", "reverse charge"}
_NO = {"", "n", "no", "false", "0", "-"}


def parse_yes_no(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _YES:
        return True
    if text in _NO:
        return False
    raise ValueParseError(f"Expected yes/no, got {value!r}")


def text_or_empty(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # Excel stores invoice "101" as 101.0
    return str(value).strip()


def optional(value: Any) -> Optional[Any]:
    return None if is_blank(value) else value
