"""Return figures the user (or a PDF parser, later) supplies. Paise by head."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict

from gst.model.money import TaxAmounts


@dataclass(frozen=True)
class Gstr3bFigures:
    """Key GSTR-3B tables. Only the tables the checks use are required; others may be kept in `other`.

    3.1(a) outward taxable supplies (other than zero-rated, nil, exempted)
    3.1(b) outward zero-rated supplies
    3.1(d) inward supplies liable to reverse charge
    4A(5)  ITC: all other ITC (B2B purchases reflected in GSTR-2B)
    """

    outward_taxable: TaxAmounts = TaxAmounts()       # 3.1(a)
    outward_zero_rated: TaxAmounts = TaxAmounts()    # 3.1(b)
    inward_reverse_charge: TaxAmounts = TaxAmounts() # 3.1(d)
    itc_all_other: TaxAmounts = TaxAmounts()         # 4A(5)
    other: Dict[str, TaxAmounts] = field(default_factory=dict)

    @property
    def outward_liability(self) -> TaxAmounts:
        """Outward tax that GSTR-1 auto-populates: 3.1(a) + 3.1(b)."""
        return self.outward_taxable + self.outward_zero_rated


@dataclass(frozen=True)
class Gstr1Figures:
    """Total outward tax liability reported in GSTR-1, by head, excluding supplies where the recipient pays (RCM)."""

    outward_liability: TaxAmounts = TaxAmounts()
