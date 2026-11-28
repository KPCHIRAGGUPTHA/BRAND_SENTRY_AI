# Golden month: October 2026, sales side (no GSTR-2B)

Sri Ganesh Stores, as of 18-11-2026. GSTR-1 filed one day late (12-11-2026); GSTR-3B due 20-11-2026, not filed. No GSTR-2B uploaded, so C2, C3 and C4 are skipped; no GSTR-1 figures, so C1 uses the sales register.

**Outward liability from the sales register** (invoices + debit notes − credit notes, reverse-charge supplies excluded):

| Doc | IGST | CGST | SGST | Note |
|---|---|---|---|---|
| INV-001 | | 4,500 | 4,500 | |
| INV-002 | 7,200 | | | |
| INV-003 | | 900 | 900 | B2C, no GSTIN |
| CN-01 | | −450 | −450 | credit note |
| DN-01 | 180 | | | debit note |
| INV-004 | (1,000) | | | **reverse charge: recipient pays, excluded** |
| INV-005 | 4,500 | | | interstate sale the CA put in 3B as CGST+SGST |
| **Total** | **11,880** | **4,950** | **4,950** | ₹21,780 |

**GSTR-3B 3.1(a)** planted as IGST ₹6,380, CGST ₹7,200, SGST ₹7,200: INV-005's ₹4,500 moved to CGST+SGST (₹2,250 each), plus ₹1,000 IGST not reported.

Gap (books − 3B): IGST +₹5,500, CGST −₹2,250, SGST −₹2,250
→ C7_OUTWARD_HEAD_MISMATCH ₹4,500 (20.66%), C1_OUTWARD_GAP IGST ₹1,000 (4.59%), and C5 because the 3B Table 3 hard-lock applies and 3B isn't filed yet.

**Reverse charge on purchases** (LS/20 legal services, GT/5 transport): books IGST ₹500, CGST ₹1,800, SGST ₹1,800 (₹4,100). 3B 3.1(d): IGST ₹500, CGST ₹900, SGST ₹900.
→ C1_RCM_LIABILITY_GAP ₹900 + ₹900 (43.90%). Not auto-populated from GSTR-1, so it does **not** trigger C5.

C6: GSTR-1 FILED_LATE (green, fee ₹50 shown); GSTR-3B DUE_SOON (2 days).
