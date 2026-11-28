# Decisions — Notice Shield (GST v1)

Newest last. Each entry: what we chose, and why.

## D1. Keep the legacy app; build GST in `gst/` (2026-11-28)
`backend/` and `frontend/` stay untouched and are tagged `brandsentry-v0.3`. The GST product is a new top-level package with its own requirements, Dockerfile and Render services. Moving the old code would break its `backend.app.*` imports and the live demo for no gain. Once GST deploys, the legacy API's pinger is removed and the old demo is allowed to sleep (Render free tier gives 750 instance-hours per workspace).

## D2. Email OTP, not magic links
On phones, magic links open in the mail app's in-app browser and sign the user in to the wrong browser. A 6-digit code is just as passwordless and works everywhere.

## D3. No vector store or embeddings in v1
The rules corpus is about six documents and every finding (C1–C6) already knows which rule explains it. Findings map to fixed passages, and a startup check proves every cited span exists verbatim in the stored source. This keeps exact citations, drops ChromaDB/ONNX, and fits Render free's 512 MB. The 3-way verdict (SUPPORTED / CONTRADICTED / INSUFFICIENT_EVIDENCE) and exact-substring citation check are reused as small copies, not by importing the 1,900-line marketing verdict engine.

## D4. Minimal dependencies
Added: `sqlalchemy`, `alembic`, `openpyxl`, `pyyaml`, `cryptography`, `psycopg[binary]` (production), `reportlab` (already used). No pandas.

## D5. Frontend
New Vite + React + TS PWA in `gst/web/`. A tiny `t()` helper over `en.json` / `kn.json` / `hi.json` instead of an i18n library; hash routes instead of a router package.

## D6. Money and dates
Money is stored as integer paise; the rules engine uses `Decimal` internally and rounds half-up to whole paise. Dates are IST calendar dates; a tax period is `YYYY-MM`. Rule functions never read the clock: callers pass `as_of`.

## D7. Interest on excess ITC is 18%, only if utilised (2026-11-28)
The draft spec said 24%. Section 50(3) as amended charges 18% and only on ITC wrongly availed **and utilised**. The 24% figure is removed. C2 is presented primarily as a DRC-01C notice risk; interest is shown only as an "if utilised" estimate. Marked TODO-VERIFY until Chirag's CA confirms.

## D8. Storage and hosting
Neon free Postgres in production (Render free Postgres expires and Render disks are ephemeral). Uploaded files are Fernet-encrypted and stored in the database, capped at 5 MB each. SQLite locally.

## D9. Email and reminders
Resend in production; a console/log email backend until the domain exists. Reminders run from a daily GitHub Actions cron that calls `POST /internal/reminders/run` with a shared secret (Render cron jobs are paid).

## D10. LLM
Gemini stays the optional provider for rewording explanations. Templates are the default and the only path when no key is set. The LLM never computes or changes numbers.

## D11. Naming and languages
"Notice Shield" is the working name, held in one constant. Kannada and Hindi strings will be machine-translated later and reviewed by Chirag; only English is complete in v1.

## D12. Encryption key
One Fernet key in an environment variable for v1. **v2:** key rotation (MultiFernet with a key id per blob, re-encrypt job).

## D13. IMS buckets
GSTR-2B invoices are bucketed by IMS action: accepted → normal, pending → 🟡, rejected → 🔴 "don't claim".

## D14. Rule values are versioned by effective date, and older periods are refused (M1)
Each value in `gst_rules.yaml` is a list of versions with `effective_from`; the engine picks the latest version in force for the tax period. Late-fee rules are only encoded from the June 2021 tax period (the current reduced-fee regime). For an earlier period the engine raises `RuleNotAvailable` and the UI says "ask your CA". Those periods are past the 3-year time bar anyway, so this costs nothing real.

## D15. Unverified values are explicit, never hidden (M1)
Every rule value carries `source_ref`, `source_url` and `verified_on`. Nothing is marked verified until Chirag or the CA checks it against the source; `verified_on: null` means unverified and a `todo` note says what to check. A test fails if a rule module contains a numeric literal outside a tiny allow-list, so legal numbers can't leak into code.

## D16. Due dates don't move for weekends or holidays (M1) — TODO-VERIFY
GST due dates only change by government notification, so the engine applies no automatic weekend/holiday shift. Changes come in as admin due-date overrides with a source URL. This is an assumption, recorded as `due_date_weekend_holiday_shift: false` (unverified) in `gst_rules.yaml`; if it is ever set to true the engine refuses to compute due dates rather than silently ignoring it.

## D17. Product thresholds live beside legal values but are labelled as product choices (M1)
Reminder offsets (T-5/T-2/T-0), "due soon" window and time-bar warning windows are in the `product:` section of the YAML. They need no legal source and are tuned for the user, not the law.

## D18. Overdue reminders continue until filed (M1 review, 2026-11-28)
Reverses the M1 "nothing after the due date" rule. Reminders go out at T-5, T-2, T-0, then overdue at T+1, T+3, T+7 and every 7 days after that until the return is marked filed (all in `product:` config). Each overdue reminder shows the running late-fee estimate and whether it is still growing or has hit the cap. Choices made:
- **The linked CA is copied on overdue reminders only.** Before the due date the owner alone is reminded, so the CA's inbox isn't flooded across all their clients.
- **Reminders stop once the 3-year time bar passes**, because the return can no longer be filed; the time-bar warning takes over.
- **A missed cron day never causes a burst**: only the most recent unsent reminder goes out.

## D19. CI
`.github/workflows/gst-tests.yml` runs the full `gst/tests` suite on Python 3.11 (the production Docker version) on every push to any branch.
