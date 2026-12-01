"""GSTIN format and checksum validation (no external calls)."""
from __future__ import annotations

import re

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_BASE = len(_ALPHABET)
# Regular taxpayer GSTIN: 2-digit state, 10-char PAN, entity number, 'Z' (default), checksum.
_REGULAR = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def normalize_gstin(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).upper()


def gstin_checksum(first14: str) -> str:
    """Check character for the first 14 characters (alternating weights 1, 2 in base 36)."""
    total = 0
    for i, ch in enumerate(first14):
        product = _ALPHABET.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // _BASE + product % _BASE
    return _ALPHABET[(_BASE - total % _BASE) % _BASE]


def is_valid_gstin(value: object) -> bool:
    gstin = normalize_gstin(value)
    if not _REGULAR.match(gstin):
        return False
    return gstin_checksum(gstin[:14]) == gstin[14]


def state_code(gstin: str) -> str:
    return normalize_gstin(gstin)[:2]


def mask_gstin(gstin: str, visible: int = 4) -> str:
    """'29AAAAA0001A1ZX' -> '•••••••••••A1ZX' (used wherever a share link can reach)."""
    g = normalize_gstin(gstin)
    return "•" * max(len(g) - visible, 0) + g[-visible:] if g else ""
