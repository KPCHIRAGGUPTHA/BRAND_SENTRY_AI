# Golden month: October 2026, purchase side

Sri Ganesh Stores (Karnataka, GSTIN 29AAAAA0001A1ZX), as of 15-11-2026. GSTR-1 filed on time; GSTR-3B not yet filed (due 20-11-2026). All GSTINs are synthetic with valid checksums.

| Planted case | Books | GSTR-2B | Expected |
|---|---|---|---|
| Number normalization | SLT/001 | SLT-1 | exact match |
| ₹1 rounding | SLT/002 ₹5,000.40, tax ₹450.04 ×2 | ₹5,000.00, ₹450.00 ×2 | exact match (within ₹1) |
| Missing from 2B | SLT/003 (Sri Lakshmi), 101 (Deepa Electricals) | — | C3_MISSING_IN_2B, grouped by supplier, with chase text |
| Same number, two suppliers | 101 from Mumbai Packaging and 101 from Deepa Electricals | only Mumbai Packaging's 101 | Mumbai's matches; Deepa's is missing (never cross-matched) |
| Credit note | SLT/CN/01 | SLT/CN/1 (credit note) | exact match; reduces available ITC |
| Debit note | DN-7 | DN7 (debit note) | exact match |
| Date outside ±3 days | 102 dated 01-10 | 102 dated 09-10 | C3_PROBABLE_MATCH (date_differs) |
| Amendment, values changed | AB/77 at revised value | amendment row, ITC = difference only | exact match; only ₹180 + ₹180 counts in 2B ITC |
| Amendment, number changed | AB/78 | AB/78A amending AB/78 | C3_PROBABLE_MATCH (number_amended) |
| IMS pending | P-900 | pending | C3_IMS_PENDING (yellow), not in available ITC |
| IMS rejected | P-901 | rejected | C3_IMS_REJECTED (red) |
| Rejected, not in books | — | X-1 rejected | nothing (consistent) |
| Not in books | — | Z/450 accepted | C4_NOT_IN_BOOKS; still counts as available ITC |
| Wrong head on invoice | K-55 CGST+SGST ₹2,700 ×2 | IGST ₹5,400 | exact match + C7_INVOICE_HEAD_MISMATCH |
| Reverse charge | LS/12 RCM | LS/12 RCM | left out of matching and 4A(5) ITC; 3.1(d) agrees, so no RCM gap |
| Supplier credit note not booked | — | SLT/CN/02 credit note, ₹180 CGST + ₹180 SGST | C4_CREDIT_NOTE_NOT_IN_BOOKS ₹360 — 🔴 because 1.83% of books ITC ≥ 1%; reduces available ITC |

**C2 arithmetic.** Available ITC (accepted, non-RCM, credit notes negative): IGST ₹13,320, CGST ₹1,440 − ₹180 = ₹1,260, SGST ₹1,260 (total ₹15,840).
GSTR-3B 4A(5) claimed (the CA worked from the books, which don't have SLT/CN/02): IGST ₹7,920, CGST ₹5,140, SGST ₹5,140 — i.e. K-55's ₹5,400 moved from IGST to CGST+SGST, ₹1,000 extra on each of CGST and SGST, and the unbooked credit note's ₹180 + ₹180 not reversed.
Gap (claimed − available): IGST −₹5,400, CGST +₹3,880, SGST +₹3,880.
→ C7_ITC_HEAD_MISMATCH ₹5,400 (34.09% of available), and C2_EXCESS_ITC ₹1,180 CGST + ₹1,180 SGST = ₹2,360 (14.90%), which is the planted ₹2,000 plus the ₹360 credit note. No interest figure, because 3B isn't filed.

Books ITC base for C3 (non-RCM, registered suppliers, credit notes negative): ₹19,710.08.
