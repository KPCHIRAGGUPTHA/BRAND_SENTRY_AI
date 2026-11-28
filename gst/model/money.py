"""Tax amounts by head, in integer paise."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Mapping

HEADS = ("IGST", "CGST", "SGST", "CESS")
INTRA_HEADS = ("CGST", "SGST")


@dataclass(frozen=True)
class TaxAmounts:
    """IGST / CGST / SGST (incl. UTGST) / cess in paise. Values may be negative only as results of arithmetic."""

    igst: int = 0
    cgst: int = 0
    sgst: int = 0
    cess: int = 0

    def __post_init__(self) -> None:
        for name in ("igst", "cgst", "sgst", "cess"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool):
                raise TypeError(f"{name} must be integer paise, got {value!r}")

    @classmethod
    def from_heads(cls, heads: Mapping[str, int]) -> "TaxAmounts":
        unknown = set(heads) - set(HEADS)
        if unknown:
            raise ValueError(f"Unknown tax heads: {sorted(unknown)}")
        return cls(*(int(heads.get(h, 0)) for h in HEADS))

    def heads(self) -> Dict[str, int]:
        return {"IGST": self.igst, "CGST": self.cgst, "SGST": self.sgst, "CESS": self.cess}

    def nonzero(self) -> Dict[str, int]:
        return {h: v for h, v in self.heads().items() if v}

    @property
    def total(self) -> int:
        return self.igst + self.cgst + self.sgst + self.cess

    def __add__(self, other: "TaxAmounts") -> "TaxAmounts":
        return TaxAmounts(self.igst + other.igst, self.cgst + other.cgst, self.sgst + other.sgst, self.cess + other.cess)

    def __sub__(self, other: "TaxAmounts") -> "TaxAmounts":
        return self + other.scaled(-1)

    def scaled(self, factor: int) -> "TaxAmounts":
        return TaxAmounts(self.igst * factor, self.cgst * factor, self.sgst * factor, self.cess * factor)

    @classmethod
    def sum(cls, items) -> "TaxAmounts":
        total = cls()
        for item in items:
            total = total + item
        return total


ZERO = TaxAmounts()
