"""Separating an IGST <-> CGST+SGST head mismatch from a real gap in return-level totals."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from gst.model import TaxAmounts


@dataclass(frozen=True)
class HeadSplit:
    residual: TaxAmounts          # gap left after removing the head mismatch
    shifted_paise: int            # amount that sits under the wrong head (0 = none)
    positive_side: Optional[str]  # "IGST" or "CGST+SGST": the side where the gap is positive


def _sign(v: int) -> int:
    return (v > 0) - (v < 0)


def split_head_mismatch(gap: TaxAmounts, tolerance_paise: int) -> HeadSplit:
    """Per-head differences within `tolerance_paise` are rounding and become zero. If IGST and
    CGST+SGST then move in opposite directions, the overlapping amount is a head mismatch
    (tax reported under the wrong head); only what remains is a real gap.
    """
    g = {h: (v if abs(v) > tolerance_paise else 0) for h, v in gap.heads().items()}
    inter = g["IGST"]
    intra = g["CGST"] + g["SGST"]
    if not inter or not intra or _sign(inter) == _sign(intra):
        return HeadSplit(TaxAmounts.from_heads(g), 0, None)

    shifted = min(abs(inter), abs(intra))
    inter_res = inter - _sign(inter) * shifted
    # Take the shifted amount out of CGST and SGST in proportion to their gaps.
    c_abs, s_abs = abs(g["CGST"]), abs(g["SGST"])
    c_take = shifted * c_abs // (c_abs + s_abs)
    s_take = shifted - c_take
    residual = TaxAmounts.from_heads({
        "IGST": inter_res,
        "CGST": g["CGST"] - _sign(intra) * c_take,
        "SGST": g["SGST"] - _sign(intra) * s_take,
        "CESS": g["CESS"],
    })
    return HeadSplit(residual, shifted, "IGST" if inter > 0 else "CGST+SGST")
