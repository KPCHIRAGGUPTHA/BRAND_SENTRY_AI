"""Shared enums for the rules engine."""
from __future__ import annotations

from enum import Enum


class ReturnType(str, Enum):
    GSTR1 = "GSTR1"
    GSTR3B = "GSTR3B"


class Light(str, Enum):
    """Traffic-light status shown to the owner."""

    GREEN = "green"    # safe
    YELLOW = "yellow"  # check
    RED = "red"        # fix now


class TurnoverBand(str, Enum):
    """Aggregate turnover band chosen at onboarding (used for late-fee caps)."""

    UPTO_1_5CR = "upto_1_5cr"
    FROM_1_5CR_TO_5CR = "1_5cr_to_5cr"
    ABOVE_5CR = "above_5cr"


DUE_DAY_KEY = {ReturnType.GSTR1: "gstr1_due_day", ReturnType.GSTR3B: "gstr3b_due_day"}
LATE_FEE_KEY = {ReturnType.GSTR1: "gstr1_late_fee", ReturnType.GSTR3B: "gstr3b_late_fee"}
