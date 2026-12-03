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

## D20. A loose internal model that every source maps into (M2)
`gst/model/` holds `Document` (invoices, credit and debit notes from any source), `Gstr2b`, `Gstr3bFigures` and `Gstr1Figures`. Checks only ever see this model. Amounts are positive paise and the document type carries the sign. For GSTR-2B rows the adapter sets `ims_status` (IMS "no action" is deemed accepted → `accepted`), `itc` (the ITC this row makes available in this 2B, already signed; for an amendment the adapter decides whether that is the full revised tax or only the difference), and amendment fields (`original_doc_number`, `original_period`). Anything else from the source goes untouched into `extra`. Real 2B JSON/Excel adapters will be written against your samples; until then golden months use the internal JSON form.

## D21. C2 compares 3B Table 4A(5) with accepted, non-RCM 2B ITC — TODO-VERIFY
Rule 88D compares ITC claimed in GSTR-3B with ITC available in GSTR-2B. v1 compares Table 4A(5) "all other ITC" only, against 2B rows that are not reverse-charge and are accepted in IMS. Pending and rejected rows are excluded from "available". Imports (4A1/4A2), inward RCM (4A3) and ISD (4A4) are not compared yet. **Needs CA confirmation of which 3B tables the DRC-01C comparison uses.**

## D22. Invoice matching
Key: supplier GSTIN + document type + normalized number + date ±3 days + taxable value and total tax ±₹1 (all in `product:` config). Numbers are compared ignoring case, spaces and separators, with leading zeros dropped from each number part (`INV/001` = `inv-1`). The three passes are one-to-one and run in a fixed sort order, so results don't depend on file row order:
1. **exact**: same number, close date and amounts;
2. **probable by number**: the same number (or an amendment's original number) but a different date or amount;
3. **probable by amounts**: same date and amounts with a different number, only when there's a single candidate both ways.

The GSTIN is always part of the key, so the same invoice number from two suppliers never cross-matches.

## D23. Reverse charge
RCM documents are left out of invoice matching (C3/C4) and of 4A(5) available ITC. Reverse-charge tax in the purchase register is compared with 3B Table 3.1(d) as `C1_RCM_LIABILITY_GAP`. That table isn't auto-populated from GSTR-1, so this gap **never** triggers the hard-lock warning (C5). Outward supplies where the recipient pays are excluded from the seller's C1 liability.

## D24. Tax-head mismatch is its own finding (C7)
- **Return level (C1 outward, C2 ITC):** per-head differences up to ₹1 are treated as rounding. If IGST moves one way and CGST+SGST the other, the overlapping amount is reported as `C7_OUTWARD_HEAD_MISMATCH` / `C7_ITC_HEAD_MISMATCH`. Only what remains counts as a C1/C2 gap, so a wrong head is never double-counted as both a shortfall and an excess.
- **Invoice level:** a matched invoice whose total tax agrees but whose heads differ (e.g. supplier charged IGST, books show CGST+SGST) is `C7_INVOICE_HEAD_MISMATCH`.
- **Limitation:** when a real under-report happens on the same side as a head shift, return-level totals can't separate them. The invoice-level C7 still shows the cause.

## D25. Severity
- **Gap-graded findings (C1, C2, C3 missing-from-2B, return-level C7):** every positive gap above rounding is at least 🟡. It turns 🔴 from ₹1,000 **or** 1% of the base (configurable). The % comparison uses the exact ratio; the 2-decimal `pct` is for display only.
- **Fixed colours:** IMS rejected 🔴 ("don't claim"). Yellow: IMS pending, probable matches, 2B-not-in-books (C4), invoice-level C7, "3B higher than GSTR-1" (`C1_3B_HIGHER`), unclaimed ITC (`C2_ITC_NOT_CLAIMED`).

## D26. What C3 and C4 leave out
C3 (books not in 2B) lists invoices and debit notes only. A credit note in your books reduces ITC whatever the supplier reports, so it never puts ITC at risk. C4 (2B not in books) leaves out rows you already rejected in IMS. Purchases with no supplier GSTIN are treated as unregistered and kept out of matching, with a parser warning.

## D27. C1 source and C5 timing
C1 uses GSTR-1 figures when given, else the sales register, and compares them with 3B 3.1(a)+(b). C5 fires only when the hard-lock applies to the period, C1 found an outward gap or head mismatch, **and 3B is not yet filed**. After filing, the GSTR-1A-before-3B route is gone and the C1 finding stands on its own.

## D28. Graceful degradation
Any subset of inputs works. A check whose inputs are missing is listed under `skipped` with what to upload. If both notice-risk checks (C1 and C2) are skipped, the month is at least 🟡, even if C6 is green: "we couldn't check" is never shown as safe.

## D29. Return PDFs wait for samples, like GSTR-2B
Parsing a GSTR-3B or GSTR-1 PDF is deferred until real portal PDFs arrive. Manual entry of 3.1(a), 3.1(b), 3.1(d) and 4A(5) always works (other tables are accepted and stored but not yet used).

## D30. Open: how Tally books a supplier's credit note — TODO-VERIFY with samples
`doc_type` describes the **supplier's** document, matching GSTR-2B. In Tally a supplier's credit note is often entered by the buyer as a "Debit Note" voucher (purchase return), which our type detection would read as a debit note. The golden fixtures use the supplier's terms. The real Tally/Vyapar/Busy samples decide whether purchase-register voucher types need inverting.

## D31. Supplier credit notes missing from the books (M2 review, 2026-11-28)
`C4_CREDIT_NOTE_NOT_IN_BOOKS`: a credit note in GSTR-2B (not rejected in IMS) that the books don't have. The supplier reduced tax, so ITC must come down. If 3B claims ITC from the books, it will exceed 2B (DRC-01C risk). It is graded by the same bands against books ITC, and credit notes are no longer listed under `C4_NOT_IN_BOOKS`.

## D32. Every report says what was NOT checked
`not_checked` replaces `skipped` in the report. It lists each check that couldn't run, with the inputs to upload, plus the GSTR-3B parts v1 never compares: imports 4A(1)/(2), inward-RCM ITC 4A(3) and ISD 4A(4). The UI shows it under every report, so 🟢 always reads as "safe in what we could check". `C1_RCM` is added when 3B has reverse-charge tax but no purchase register was uploaded.

## D33. One service, same origin (M3)
FastAPI serves the API under `/api/v1` and the built web app from `gst/web/dist`. The session cookie is then first-party on phones (no third-party-cookie problems in Safari/Chrome), and it is one Render service instead of two. In development, Vite proxies `/api` to the API.

## D34. Sign-in details
- **Codes:** 6 digits, 10 minutes, 5 tries. A new request cancels older codes.
- **Rate limits:** 5 code requests per email per hour, 20 per IP per hour, and 30 verifies per IP per hour (settings, not law).
- **Storage:** codes and session tokens are stored only as HMAC-SHA256 hashes.
- **Session cookie:** httpOnly, `SameSite=Lax` (which also blocks cross-site form posts, so no CSRF token is needed in v1), Secure in production, 30 days.
- **Email:** console backend until Resend is set up.

## D35. Encryption at rest from M3
Uploaded files are Fernet-encrypted before they reach the database. The key comes from `GST_FERNET_KEY`. In development a key is generated into `gst/.secrets/` (gitignored), and production refuses to start without it. Manual return figures are not encrypted (small summary numbers, not registers); M5 may revisit this.

## D36. Demo shop is a separate business
"Try with demo data" creates a per-user demo business (`is_demo`) loaded from the purchase-side golden month, which stays the single source of truth. Demo data never mixes with the user's real months (the demo month is October 2026, which is also a new user's first real month). Demo shops get no reminders, and their column mappings aren't remembered. The UI shows a "Demo shop" banner with a way back.

## D37. The board starts at the month due now
A new business's board starts at the month whose returns are due this month (`first_period`). Earlier months are not shown as 🔴 overdue just because they were never marked filed. Months with data (and the last 6 due months) appear after that.

## D38. One upload per kind per month; mappings remembered by header layout
A new purchase register for a month replaces the old one. The first upload of a given export layout shows the column-mapping step. After confirmation the mapping is saved by header fingerprint, so the same Tally/Vyapar/Busy export maps itself next time.

## D39. GSTR-2B upload stays "coming soon" for real users
Until real 2B adapters exist (waiting for samples), the GSTR-2B upload accepts only the internal JSON test format, and only when `GST_ALLOW_TEST_2B` is on (default on in development, off in production). Real users see "coming soon"; manual 3B entry and registers still work.

## D40. Status rules in the UI
- **Status card:** 🔴 "Fix now before filing", 🟡 "Check these with your CA", 🟢 "Looks safe", plus counts and the late fee so far.
- **Findings order:** 🔴 first, then 🟡, each in check order. Routine green filing lines are left out of the problem list.
- **"Send to my CA"** is always visible; until M4 it explains what's coming.
- **Text:** every user-facing sentence lives in `gst/web/src/strings/en.json` (kn/hi fall back to English). A test fails if any finding in a golden month renders with a missing string or an unfilled placeholder.

## D41. Playwright smoke test moves to M4
The end-to-end smoke test is defined as upload → report → CA bundle, so it lands with the bundle in M4. M3 is covered by API tests (the full upload → mapping → figures → check flow through HTTP equals the golden report), web unit tests, and manual checks at 360px.

## D42. Finding sentences are backend-owned (M4)
The web app, PDF, Excel, emails and (M4b) WhatsApp all need the same sentences, so they live in `gst/text/findings.py` + `gst/text/strings/en.json`. Reports carry `text` per finding, per not-checked item and per filing line; the web app displays them. The "every golden finding renders completely" test moved to pytest.

## D43. The rules corpus contains only pasted official text
`rules_corpus/manifest.yaml` lists the documents (Rules 88C/88D, Sections 16/47/50, the two GSTN advisories). Their text goes in `rules_corpus/texts/<id>.txt`, pasted by Chirag from the official source and verified. Nothing is written from memory. Until a file is present, findings that rely on it say "Ask your CA about this". `python -m gst.explain.corpus` shows which documents are present and which explanations resolve. Tests use a separate corpus of invented sentences, clearly labelled "TEST FIXTURE — not the text of any law".

## D44. Explanations fail closed
- Each explainable finding names one document and the key phrases that must all appear (ignoring case and spacing) in one sentence or paragraph of it.
- **SUPPORTED:** found → a plain-language template explanation plus the character-exact quote (offsets stored and re-verified).
- **CONTRADICTED:** the passage says the provision was omitted, rescinded or deleted → "Ask your CA", with the citation kept for review.
- **INSUFFICIENT_EVIDENCE:** no document or no passage → "Ask your CA about this".
- Only 🔴/🟡 findings are explained. The CA-facing PDF shows SUPPORTED explanations only (the CA is the reader, so "ask your CA" lines would be noise).

## D45. AI rewording is opt-in and checked
Gemini (configurable via `GST_LLM_MODEL`, default `gemini-2.5-flash` — TODO-VERIFY the model name at setup) can reword a SUPPORTED explanation and translate it to Kannada or Hindi. It runs only if the key is set **and** the owner turns it on in Settings, where the UI says exactly what is sent.
- **Sent:** the finding sentence (amounts and counts only), the template explanation, and the quoted rule text. Never names, GSTINs, invoice lists or registers.
- **Rejected (falls back to the template):** output with any number not present in the input, any link, an empty reply, or anything over 700 characters.

## D46. Bundle and share links
- **ZIP (owner or linked CA):** PDF summary, Excel workbook (summary, all findings, one sheet per check C1–C7, supplier chase list, not checked), the report JSON, the original uploads and the typed figures.
- **Share links:** expiring (7 days by default, at most 30) and revocable, stored as hashes, with opens counted and audited. They show the report plus PDF/Excel only, **never the raw registers**, so a forwarded link exposes as little as possible.

## D47. CA access
- **Invites:** "Invite your CA" makes a single-use link valid for 14 days and emails it to the CA address from onboarding (the owner can also copy it). A new invite cancels the previous pending one. One active CA per business; accepting a new invite replaces the old CA. Owners can remove access in Settings.
- **Access:** a CA reaches a client's data only through an active link (`?client=<id>`). Everything is read-only except marking returns filed. CAs can download the full ZIP, because the owner chose to trust them.
- **Accounts:** a CA account can also own a business; that's normal for small practices.

## D48. WhatsApp in M4 is a wa.me link, not the API
"Send on WhatsApp" opens WhatsApp with the share link pre-filled, addressed to the CA's phone from onboarding (10-digit numbers get +91). No API call, no consent needed. M4b adds the WhatsApp Cloud API for reminders.

## D49. Playwright smoke test in CI
`gst/tests/e2e/test_smoke.py` runs a real server (API + built web app) and Chromium at 360px. It covers sign-in, onboarding, upload + column mapping, the 2B test file, typed figures, marking filed, the check, the share link and wa.me link, the ZIP download, and the CA opening the link signed-out and downloading the PDF. It runs as its own CI job; locally it skips unless Playwright and the web build are present.

## D50. Share links hide the GSTIN and ask not to be indexed (M4 review, 2026-12-01)
Through a share link, the business GSTIN shows only its last 4 characters (page, PDF, Excel) and file names don't contain it. Every response carries `X-Robots-Tag: noindex, nofollow, noarchive` and `Referrer-Policy: no-referrer`, and the web app has matching meta tags. Supplier GSTINs in the findings stay visible, because the CA needs them to act.

## D51. WhatsApp via the Cloud API directly, dry-run first (M4b)
`GST_WA_MODE=dry_run` (default) logs every message and records it as `dry_run`. It **never counts as delivered**, so email still goes out and nobody misses a reminder before the Meta credentials exist. `live` posts to the Graph API and refuses to start without the token, phone number ID, app secret and verify token. The Graph API version is one setting, TODO-VERIFY at setup.

## D52. Consent is per person, explicit, and recorded
WhatsApp messages go only to users who ticked the consent box: owners at onboarding or in Settings, CAs on their client list. We store the number (India mobiles only in v1, with country code), the opt-in time and the consent-text version. A number entered without ticking the box sends nothing. A CA phone typed by the owner is **not** consent from the CA, so CAs get WhatsApp copies only after opting in themselves.

## D53. Channel choice and fallback
- In-app reminders always.
- The **owner** gets WhatsApp if opted in. If not opted in, or the send fails (including dry-run), they get email.
- On overdue reminders the **CA** gets WhatsApp if the CA opted in, otherwise email.
- The in-app record marks a reminder as sent, so the daily job stays idempotent whatever channels were used.

## D54. "Report ready" is WhatsApp-only
After an owner runs a check on their real business, opted-in owners get the `report_ready` template with an **Open report** button (`/r/<period>`, which redirects to the sign-in-protected month screen), at most once per month per day. There's no email fallback: the owner is already looking at the report, so email would be noise.

## D55. Templates live in config and stay in sync with the setup doc
`gst/notify/whatsapp_templates.yaml` holds the four utility templates (`due_reminder`, `overdue_reminder`, `report_ready`, `ca_overdue_copy`), footers, samples, session replies and the consent text. English is complete; Kannada and Hindi are placeholders that fall back to English until approved. Loading validates Meta's rules: utility category, variables numbered 1..n with samples, the body not starting or ending with a variable, no adjacent variables, ≤1024 characters. A test checks that `docs/WHATSAPP_SETUP.md` contains every template exactly as the code sends it.

## D56. Webhook: signed, idempotent, minimal, ready to grow
- `GET /api/v1/webhooks/whatsapp` answers Meta's verify-token handshake. `POST` rejects unsigned or wrongly signed calls (401) and is disabled without an app secret (503).
- **Delivery statuses** update the message log and never go backwards (delivered after read is ignored); failures keep Meta's error code.
- **Inbound messages** are de-duplicated by WhatsApp message ID and routed by type through `InboundRouter`.
  - v1 handles text only: `STOP` and its synonyms opt out every account with that number (with one confirmation), and `START` opts back in.
  - Anything else gets one "this number only sends reminders" reply per day. Other message types are recorded as unsupported.
- **No message text is stored in v1.** v1.5 adds handlers (a 2B document, a conversational bot) without touching signature checks, de-duplication or statuses.

## D57. The CA client card shows the month that sets its colour
A CA's client card is coloured by the client's worst month, so it now lists that month's returns (worst first, then most recent) rather than always the newest month.

## D58. Typed figures are encrypted at rest (M5)
Typed GSTR-3B/GSTR-1 figures are stored as a Fernet token inside the existing JSON columns (`{"enc": …}`), with the same key as uploads, so no schema change was needed. An idempotent startup task encrypts any older plaintext rows. A test checks the raw database holds no figures in plain text.

## D59. Production refuses to start with bad configuration and lists every problem
In production the service checks every required setting before starting, then prints one list of everything that's wrong:
- `GST_DATABASE_URL` must be Postgres (a SQLite file on Render's disk would vanish on restart).
- `GST_FERNET_KEY` must be a valid Fernet key.
- `GST_SECRET_KEY` must be at least 32 characters.
- `GST_INTERNAL_SECRET` must be set (the reminder cron needs it).
- `GST_PUBLIC_BASE_URL` must be HTTPS.
- In live mode, the Meta credentials and the Resend key/sender must be present.

Neon/Render `postgres://` URLs are rewritten to SQLAlchemy's `postgresql+psycopg://`. The connection pool checks connections before use and recycles them every 5 minutes, because Neon suspends idle compute.

## D60. One Render service from a Docker image
`gst/Dockerfile` builds the web app with Node 22, then runs Python 3.11-slim with DejaVu fonts (₹ in the PDF), as a non-root user. Alembic migrations run at startup: single instance, and Render's free tier has no pre-deploy hook. Region: Singapore, the closest to India. The image is built and booted against Postgres in CI on every push.

## D61. CSRF: SameSite=Lax cookie + a required custom header + Origin check
Every state-changing `/api` call must send `X-Requested-With: notice-shield` (the web app always does). Browsers can't add it to cross-site form posts, and we allow no cross-origin requests. A present `Origin` header must be our own. Exempt: the signed Meta webhook and the secret-protected cron endpoint. Downloads are GET links and need no token.

## D62. Security headers, body limits and rate limits
- **Headers on every response:** a strict CSP (`default-src 'self'`, `frame-ancestors 'none'`, `base-uri 'none'`, `object-src 'none'`), `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, a Permissions-Policy, and HSTS (one year) in production.
- **Body limits:** 6 MB on upload routes and 256 KB elsewhere, enforced even without Content-Length.
- **Rate limits:** sign-in already had per-email/per-IP limits in the database. Uploads, mapping, checks, figures, share links, ZIPs, CA invites/accepts, WhatsApp settings, the demo, the waitlist, GSTIN checks and public share views now have per-session or per-IP hourly limits. These are kept in memory, which is fine for one instance; they'd move to the database if we ever run more.

## D63. Delete-my-data and data persistence
`DELETE /api/v1/me` (the UI asks the person to type DELETE) removes:
- the person's businesses (real and demo), and through them months, figures, uploads, mappings, check runs, share links, CA links, reminders and notifications;
- CA links where they are the CA;
- WhatsApp message logs and inbound receipts for their number (if no one else uses it);
- sign-in codes and attempts, sessions, waitlist entries, product events, and audit entries about them.

It keeps one audit entry `account_deleted` with no user, business, IP or target. A test dumps every row of every table after deletion and checks that no email, GSTIN, phone, business or supplier name remains. Copies persist in Neon's history window and any `pg_dump` files (`docs/DEPLOY.md` §7). The shared demo account can't be deleted.

## D64. Error monitoring without personal data
Sentry runs only if `GST_SENTRY_DSN` is set. `send_default_pii` is off; local variables, request bodies, cookies, headers and query strings are never sent. Every event and breadcrumb is scrubbed of GSTINs, emails, Indian phone numbers and secret URL tokens (share, invite, demo, deep-link). The scrubber is unit-tested. The web app sends nothing to Sentry in v1.

## D65. Shared demo account
`GST_SEED_DEMO=1` (re)creates `demo@demo.noticeshield.invalid` (role `demo`) at every start with "Sri Ganesh Stores (Demo)": October 2026 from the purchase golden month (🔴) and September 2026 from the clean one (🟢, filed).
- **Sign-in:** visitors use `/demo-login/<GST_DEMO_LOGIN_TOKEN>`, which is disabled without the token. Changing the token invalidates old links.
- **Read-only:** the demo account can run checks and create share links, but not upload, edit figures, change its business, invite a CA, opt in to WhatsApp or delete itself.
- **Refresh:** its data resets on every restart.

## D66. Email: Resend backend, console until the domain exists
The Resend HTTP API is implemented. With `GST_EMAIL_BACKEND=console` in production, the app logs a warning at startup: sign-in codes appear only in Render's logs, so real users need Resend first. If the provider fails, sign-in returns "We couldn't send the email just now" (503) instead of an error page, and the email body (which may hold a code) is never logged.

## D67. Privacy Policy and Terms are DRAFTS
Plain-English pages at `#/privacy` and `#/terms`, linked from every page's footer next to the "Estimates to help you and your CA. Not tax advice." disclaimer (which is also in the PDF). They're marked DRAFT, with `[placeholders]` for the legal entity, address, grievance contact, backup window, price, liability cap and jurisdiction. They need Chirag's (and ideally a lawyer's) review before launch.

## D68. Feature freeze after M5
Next changes come from real user feedback. Still open and not features: the real GSTR-2B adapters (waiting for samples), the rules-corpus texts, verification of the legal values, the Kannada/Hindi translations, and live WhatsApp/Resend credentials.
