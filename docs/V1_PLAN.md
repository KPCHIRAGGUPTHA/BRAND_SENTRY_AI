# Notice Shield (BrandSentry GST v1) — Plan

**Status:** M0–M4b approved. M5 complete 2026-12-01 (deploy-ready; first deploy is Chirag's — see docs/DEPLOY.md). **Feature freeze** after M5: further changes come from real user feedback. Still waiting on: real GSTR-2B samples, rules-corpus texts, legal-value verification, Resend/Meta credentials, legal review of Privacy/Terms.
**Decisions:** see [`DECISIONS.md`](DECISIONS.md).

## Who it's for

Small Indian businesses that file **GSTR-1 and GSTR-3B monthly**, whose **CA keeps the books and usually files**. The owner is not an accountant, is often on a phone, and may prefer Kannada or Hindi.

**The one job:** *"Tell me, before I file, whether something will get me a GST notice or a late fee, and what to send my CA to fix it."*

Strategy constraints: do less on purpose; work with the CA, never against them; one 10x feature (pre-filing mismatch checks); phone-first and low-literacy friendly; distribution through "Invite your CA".

## Features (v1)

| ID | Feature | Milestone |
|----|---------|-----------|
| F1 | Onboarding ≤ 2 min: email OTP, GSTIN (format + checksum), state from GSTIN, business type, turnover band, CA contact. Quarterly/composition → waitlist | M3 |
| F2 | Calendar + reminders (GSTR-1 on the 11th, GSTR-3B on the 20th; T-5/T-2/T-0; in-app + email; admin due-date overrides with source URL; "Filed?" toggle) | M1 (rules), M3 (app) |
| F3 | Late fee + interest estimator + 3-year time-bar warning | M1 |
| F4 | Pre-filing checks C1–C6 (deterministic, no LLM) | M2 |
| F5 | Plain-language cited explanations (templates by default; Gemini optional) | M4 |
| F6 | Send-to-CA bundle (PDF + Excel + uploads ZIP, expiring share link) + read-only CA view | M4 |
| F7 | Trust: encryption at rest, `business_id` scoping, delete-my-data, audit log, disclaimer | M5 (scoping from M3) |

### Checks (F4)

| ID | Check | Risk |
|----|-------|------|
| C1 | GSTR-1 / sales register outward tax vs 3B Table 3.1, per head | Rule 88C → DRC-01B |
| C2 | 3B Table 4 ITC vs GSTR-2B available ITC, per head | Rule 88D → DRC-01C (primary). Interest shown only as an "if utilised" estimate under s.50(3) |
| C3 | Books purchases missing from 2B | ITC not safe to claim; supplier chase list + copyable WhatsApp text |
| C4 | 2B invoices missing from books | Missed ITC / possible misuse of GSTIN |
| C5 | Hard-lock warning: if C1 shows a gap, ask CA about GSTR-1A **before** filing 3B | Locked 3B Table 3 |
| C6 | Due date / late fee / time bar | Late fees, permanent bar |
| C7 | Tax-head mismatch (IGST vs CGST+SGST), at return and invoice level | Tax under the wrong head |

IMS buckets for 2B invoices: **accepted** → normal; **pending** → 🟡; **rejected** → 🔴 "don't claim".

No fixed "safe" threshold for C1/C2. Flag every positive gap; grade severity by configurable amount and % bands.

### Non-goals (v1)

Filing returns, GSP/ASP/GSTN APIs, e-invoice / e-way bill, ledgers, payments, QRMP / composition / GSTR-9, fraud scoring, invoice OCR, WhatsApp API, native apps, multi-GSTIN businesses.

## Architecture

The legacy brand-compliance app (`backend/`, `frontend/`) is left untouched and tagged `brandsentry-v0.3`. The new product lives in `gst/`:

```
gst/
  rules/        pure functions, no I/O; gst_rules.yaml holds every legal value
  parsers/      one adapter per input format (2B adapters wait for real samples)
  checks/       C1–C6, invoice normaliser + matcher, severity bands
  explain/      rules_corpus loader, finding→passage map, cited templates, optional LLM
  bundle/       PDF, Excel, ZIP, share links
  notify/       Notifier interface: console (dev), Resend email, in-app, WhatsApp stub
  db/           SQLAlchemy models + Alembic
  api/          FastAPI routers
  web/          React + TS + Vite PWA (en / kn / hi)
  tests/        pytest, golden months, e2e (Playwright)
rules_corpus/   source texts + metadata (URL, retrieved date)
```

**Stack:** FastAPI, SQLAlchemy + Alembic, SQLite locally, Neon Postgres in production, encrypted blobs in the database (5 MB cap per upload), Resend for email (console backend until the domain is ready), GitHub Actions daily cron → `POST /internal/reminders/run`, Render free tier. Product name lives in one constant (`gst/branding.py`).

### Data model

User, LoginCode, Business, CALink, Month, ReturnStatus, DueDateOverride, Upload, ColumnMapping, ReturnFigures, CheckRun, Finding, Reminder, ShareLink, AuditLog, Event, Waitlist. Every business-owned table carries `business_id`, and all access goes through repositories that require it.

### API (`/api/v1`)

- Auth: `POST /auth/otp/request`, `POST /auth/otp/verify`, `POST /auth/logout`
- Business: `POST/GET/PATCH/DELETE /business`, `POST /waitlist`
- Months: `GET /months`, `GET /months/{period}`, `PATCH /months/{period}/returns/{type}`, `GET /months/{period}/fees`
- Uploads: `POST /months/{period}/uploads`, `POST /uploads/{id}/mapping`, `DELETE /uploads/{id}`, `PUT /months/{period}/figures`
- Checks: `POST /months/{period}/check`, `GET /months/{period}/report`
- Bundle: `GET /reports/{run_id}/bundle.zip`, `POST /reports/{run_id}/share`, `GET /share/{token}`
- CA: `POST /ca/invite`, `POST /ca/accept/{token}`, `GET /ca/clients`, `GET /ca/clients/{business_id}/months`, `PATCH .../returns/{type}`
- Admin: `POST/GET /admin/due-date-overrides`
- Internal: `POST /internal/reminders/run`, `GET /health`

## Milestones

- [x] **M0** Recon & plan
- [x] **M1** Rules engine + `gst_rules.yaml` + tests (due dates, overrides, reminders, return status, late fee, interest, time bar)
- [x] **M2** Internal model (documents, GSTR-2B with IMS buckets, 3B/GSTR-1 figures), register parsers (CSV/XLSX) with column auto-mapping, manual 3B/GSTR-1 entry, invoice matcher, checks C1–C7, four golden months
  - [ ] Real GSTR-2B JSON/Excel adapters — **waiting for samples**
  - [ ] GSTR-3B / GSTR-1 PDF parsing — **waiting for samples** (manual entry covers it)
  - [ ] `.xls` support — decide after samples
- [x] **M3** Email-code sign-in (rate limited), onboarding, monthly board, encrypted uploads with column mapping, manual 3B/GSTR-1 figures, traffic-light report with "not checked" list, demo shop, daily reminders (console email + in-app), phone-first web app at 360px. Screenshots: `docs/screenshots/m3/`
  - [ ] Resend email — when the domain is ready
- [x] **M4** Rules corpus (manifest; official texts to paste), cited explanations with fail-closed fallback and opt-in AI rewording, PDF/Excel/ZIP bundle, expiring share links, Invite-your-CA, read-only CA view, settings, Playwright smoke test
  - [ ] Paste official texts into `rules_corpus/texts/` (Chirag + CA)
- [x] **M4b** WhatsApp Cloud API in dry-run: four utility templates in config (en; kn/hi ready), explicit opt-in with consent timestamp/version (owners and CAs), STOP/START + settings opt-out, signed webhook (verify handshake, delivery statuses, extensible inbound router), email fallback, report-ready alert with `/r/<period>` deep link, `docs/WHATSAPP_SETUP.md`
  - [ ] Meta setup + live credentials after M5 deploy (Chirag, following `docs/WHATSAPP_SETUP.md`)
- [x] **M5** Production config check, Docker image (CI-booted against Postgres), Render + Neon deploy guide, encrypted typed figures, CSRF + security headers + body/rate limits, pip-audit/npm audit in CI, delete-my-data (full-database test), Sentry with PII scrubbing, Resend email, Privacy/Terms (DRAFT), shared read-only demo account + demo link, uptime ping; `docs/DEPLOY.md`
  - [ ] First deploy, domain, Resend, Meta — Chirag (checklist in docs/DEPLOY.md)

**Done when:** a shop owner can sign up, upload one month's 2B + purchase register (or type 3B values), and within 2 minutes see 🟢/🟡/🔴, understand why in plain words, and send a bundle to their CA, all on a phone.

## Legal values awaiting verification

Every value in `gst/rules/gst_rules.yaml` with `verified_on: null` is unverified. `python -m gst.rules.cli --unverified` prints the list. Items Chirag is sourcing:

- GSTR-1 late fee rates and caps (assumed same as 3B)
- March 2026 GSTR-3B due-date extension (20 → 21 April): notification URL
- GSTN advisories: 3B Table 3 hard-lock and 3-year time bar (URLs and exact counting rule)
- s.50(3) interest: 18%, only on ITC wrongly availed **and utilised** (CA to confirm)
