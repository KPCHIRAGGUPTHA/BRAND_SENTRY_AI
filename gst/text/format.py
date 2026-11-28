"""Formatting for Indian users: rupees with lakh/crore grouping, DD-MM-YYYY dates, month names."""
from __future__ import annotations

from datetime import date

from gst.rules.period import Period

_MONTHS_EN = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)


def _group_indian(whole: int) -> str:
    """1234567 -> '12,34,567' (last three digits, then groups of two)."""
    digits = str(whole)
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups) + "," + tail


def format_inr(paise: int) -> str:
    """72000 -> '₹720'; 45004 -> '₹450.04'; 12345678 -> '₹1,23,456.78'; negatives get a leading minus."""
    sign = "-" if paise < 0 else ""
    rupees, rem = divmod(abs(paise), 100)
    text = _group_indian(rupees)
    if rem:
        text += f".{rem:02d}"
    return f"{sign}₹{text}"


def format_date(day: date) -> str:
    return day.strftime("%d-%m-%Y")


def period_label(period: Period) -> str:
    return f"{_MONTHS_EN[period.month - 1]} {period.year}"
