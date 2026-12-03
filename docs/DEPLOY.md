# Deploying Notice Shield (Render + Neon)

One Render web service runs everything: the API under `/api/v1` and the built web app at `/`, on the same origin (sign-in cookies work on phones). Data lives in Neon Postgres. GitHub Actions run the daily reminder job and an uptime ping. Database migrations run automatically when the service starts.

```
GitHub (gst-v1) ──build──▶ Render "notice-shield" (Docker: gst/Dockerfile) ──▶ Neon Postgres
        ▲                         ▲  /api/v1/health                ▲
        └── Actions: reminders cron (08:00 IST), uptime ping (every 10 min, 07:30–00:30 IST)
```

---

## 1. Environment variables

Set these in **Render → notice-shield → Environment**. The service **refuses to start** in production if a required one is missing or invalid, and prints the complete list of problems in the deploy log.

| Variable | Required | What to put |
|---|---|---|
| `GST_ENV` | yes | `production` (already set by the Dockerfile and render.yaml) |
| `GST_PUBLIC_BASE_URL` | yes | `https://<your-domain>`; until the domain exists, the `https://notice-shield-xxxx.onrender.com` URL. **The only place the site's address lives**: links in emails, WhatsApp, share links and CA invites all use it. Must start with `https://`. |
| `GST_DATABASE_URL` | yes | Neon **direct** connection string (not the `-pooler` one), e.g. `postgresql://user:pass@ep-xxx.ap-southeast-1.aws.neon.tech/neondb?sslmode=require` |
| `GST_FERNET_KEY` | yes | Encryption key for uploaded files and typed figures. Generate once (command below). **Back it up (§7) and never change it.** |
| `GST_SECRET_KEY` | yes | ≥32 random characters; signs session tokens, sign-in codes and share links. Changing it signs everyone out and breaks existing share/invite links. |
| `GST_INTERNAL_SECRET` | yes | ≥32 random characters; the reminder cron sends it. Same value as the GitHub secret of the same name. |
| `GST_EMAIL_BACKEND` | yes | `console` until Resend is ready (codes appear only in Render logs!), then `resend` |
| `GST_RESEND_API_KEY` | with resend | Resend API key |
| `GST_EMAIL_FROM` | with resend | e.g. `Notice Shield <no-reply@yourdomain.in>`, on a domain verified in Resend |
| `GST_WA_MODE` | yes | `dry_run` until WhatsApp is set up (§5), then `live` |
| `GST_WA_TOKEN`, `GST_WA_PHONE_NUMBER_ID`, `GST_WA_APP_SECRET`, `GST_WA_VERIFY_TOKEN`, `GST_WA_API_VERSION` | when live | see `docs/WHATSAPP_SETUP.md` |
| `GST_SEED_DEMO` | optional | `1` refreshes the shared demo account at every start (synthetic data only) |
| `GST_DEMO_LOGIN_TOKEN` | optional | random string; the demo link is `https://<domain>/demo-login/<token>`. Leave empty to disable. |
| `GST_SENTRY_DSN` | optional | Sentry project DSN (free tier). Events are scrubbed of emails, phones, GSTINs, tokens, request bodies and cookies. |
| `GST_LLM_API_KEY`, `GST_LLM_MODEL` | optional | Gemini key and current model name (TODO-VERIFY) for the opt-in "simpler wording" feature |
| `GST_ALLOW_TEST_2B` | no | leave unset (off in production) |

Generate secrets (run locally, paste into Render):

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

**GitHub → repo → Settings → Secrets and variables → Actions:**

| Secret | Value |
|---|---|
| `GST_API_URL` | same as `GST_PUBLIC_BASE_URL` |
| `GST_INTERNAL_SECRET` | same as in Render |

## 2. First deploy (about 20 minutes)

1. **Neon:** create a project (region: **AWS Asia Pacific (Singapore)** is closest to Render Singapore). Copy the **direct** connection string from *Connection details* (untick "pooled"). The app uses prepared statements, which the pooled endpoint doesn't support.
2. **Render:** *New → Web Service → Build and deploy from a Git repository →* this repo.
   - Branch **`gst-v1`**, Runtime **Docker**, Dockerfile path **`gst/Dockerfile`**, Docker build context **`.`** (repo root)
   - Region **Singapore**, Instance type **Free**
   - Health check path **`/api/v1/health`**
   - Add the environment variables from §1. Use `GST_PUBLIC_BASE_URL=https://notice-shield.onrender.com` (or whatever name Render gives) for now.

   (Alternatively use the `notice-shield` entry in `render.yaml` with *New → Blueprint*. Render will prompt for every `sync: false` secret.)
3. **Deploy.** Watch the log: you should see Alembic `Running upgrade -> 0001 … 0003` and `Application startup complete`. If it prints "Notice Shield cannot start…", fix the listed variables.
4. Open `https://<service>.onrender.com/api/v1/health`: you should get `{"status":"ok",…}`.
5. Add the two **GitHub secrets** (§1), then run the *GST daily reminders* and *GST uptime ping* workflows once by hand (*Actions → workflow → Run workflow*) to check they're green.
6. **Sign in yourself.** With `GST_EMAIL_BACKEND=console`, the code appears in *Render → Logs* (search "Your Notice Shield code"). Real users can't sign in this way, so set up Resend (§4) before inviting anyone.
7. **Demo link:** with `GST_SEED_DEMO=1` and `GST_DEMO_LOGIN_TOKEN` set, open `https://<service>/demo-login/<token>`. You land on the demo shop: October 🔴, September 🟢.
8. **Retire the old BrandSentry pinger:** delete the UptimeRobot (or other) monitor for `brandsentry-api.onrender.com/health`, and **suspend** the `brandsentry-api` and `brandsentry-web` services in Render. The free plan's 750 instance-hours per month cover only one always-on service.

## 3. Your own domain

1. Buy the domain. In **Render → notice-shield → Settings → Custom Domains**, add `yourdomain.in` (and `www` if wanted), create the DNS records Render shows, and wait for the certificate.
2. Change `GST_PUBLIC_BASE_URL` to `https://yourdomain.in` (Render redeploys) and the GitHub secret `GST_API_URL` to match.
3. Update anything outside the app that has the old address: the Meta webhook URL and the report-ready button URL (if WhatsApp is set up), and Resend's sending domain.
4. Share links and CA invites created before the switch still work on the old onrender.com address.

## 4. Email (Resend)

1. Create a Resend account, **add your domain**, and create the DNS records it shows (SPF/DKIM). Wait for "Verified".
2. Create an API key with sending access only.
3. Set `GST_EMAIL_BACKEND=resend`, `GST_RESEND_API_KEY`, `GST_EMAIL_FROM="Notice Shield <no-reply@yourdomain.in>"`, and redeploy.
4. Sign in with your real email to confirm the code arrives. If the provider fails, users see "We couldn't send the email just now" and nothing else breaks.

## 5. Going live with WhatsApp

Follow `docs/WHATSAPP_SETUP.md` (Meta business setup, number, token, templates). Then:

1. With `GST_WA_MODE=dry_run`, set `GST_WA_APP_SECRET` and `GST_WA_VERIFY_TOKEN`, deploy, and connect the webhook in Meta: `https://<domain>/api/v1/webhooks/whatsapp`.
2. When the four templates are approved, set `GST_WA_TOKEN`, `GST_WA_PHONE_NUMBER_ID`, `GST_WA_API_VERSION`, and `GST_WA_MODE=live`. The service won't start in live mode if any of the four credentials is missing.
3. Test with your own number (opt in, run a check, reply STOP/START) as described in the setup doc.

## 6. Rollback

- **Bad release:** *Render → notice-shield → Events*, pick the last good deploy, then **Rollback**. Takes about a minute and needs no database change.
- **Migrations:** after launch, migrations must be **additive only** (new tables/columns with defaults), so an older release still runs against a newer schema. If a migration ever must be undone, run locally against Neon:
  ```powershell
  $env:GST_DATABASE_URL = "<neon url>"; gst/.venv/Scripts/python -m alembic -c gst/alembic.ini downgrade -1
  ```
  Take a Neon restore point or branch first (§7).
- **Bad configuration** (service won't start): the deploy log lists exactly which variables to fix. The previous instance keeps serving until a new one is healthy.

## 7. Backups, restore and the encryption key

### Neon backups
- Neon keeps a **history (restore) window** and can restore the database, or create a branch, at any point inside it. Check your plan's window in *Neon → Settings*; the free plan's is short (hours to about a day), paid plans keep days to weeks. **TODO-VERIFY your plan's current window.**
- **Restore:** *Neon → Branches → Restore* (to a timestamp), or create a branch "as of" a timestamp and point `GST_DATABASE_URL` at that branch's connection string, then redeploy. Point it back (or promote the branch) when done.
- **Extra safety (recommended monthly, and before risky changes):**
  ```powershell
  pg_dump "<neon direct url>" -Fc -f notice-shield-YYYY-MM-DD.dump
  ```
  Store the file somewhere private. Uploads and typed figures stay encrypted inside the dump; you need the Fernet key to read them.
- **Restore from a dump:** `pg_restore --clean --no-owner -d "<neon url>" notice-shield-YYYY-MM-DD.dump`

### How long deleted data persists
"Delete all my data" removes the person's rows from the live database immediately, leaving one anonymous `account_deleted` audit entry. Copies still exist in **Neon's history window** until it rolls past (see above), and in any `pg_dump` files you keep. Delete old dump files on a schedule (for example, keep the last 3), and say the retention in the Privacy Policy (it has an `[N days]` placeholder).

### The Fernet key (`GST_FERNET_KEY`)
- Every uploaded file and every set of typed figures is encrypted with it. **If it's lost, that data can never be read again. If it's changed, the app can't decrypt old data.**
- **Back it up the day you create it:** keep it in a password manager **and** an offline copy (printed or on an encrypted USB) somewhere safe. Never commit it, email it, or paste it into chat.
- **Rotation** needs a planned migration (v2): add the new key alongside the old (MultiFernet), re-encrypt every row, then remove the old key. Don't just replace the value in Render.
- `GST_SECRET_KEY` is different: losing it only signs everyone out and breaks existing share/invite links. No data is lost.

## 8. What runs where

| Thing | Where | Schedule |
|---|---|---|
| App + API | Render `notice-shield` | always (sleeps when idle on the free plan; the first request wakes it in ~30–60 s) |
| Database | Neon | compute suspends when idle, wakes in about a second |
| Reminders | GitHub Actions *GST daily reminders* → `POST /api/v1/internal/reminders/run` | 08:00 IST daily (retries through cold starts) |
| Uptime ping | GitHub Actions *GST uptime ping* → `/api/v1/health` | every 10 min, about 07:30–00:30 IST |
| Demo account refresh | app startup when `GST_SEED_DEMO=1` | every start |
| Error reports | Sentry (if `GST_SENTRY_DSN` set) | on errors, with personal data scrubbed |
| CI | GitHub Actions *GST tests* | every push: backend, web, e2e (Playwright), dependency audit (pip-audit, npm audit), Docker image booted against Postgres |
