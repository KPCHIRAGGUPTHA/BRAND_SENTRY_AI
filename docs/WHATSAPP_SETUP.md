# WhatsApp setup (Meta Cloud API, direct — no BSP)

This is everything you need to do on Meta's side so Notice Shield can send WhatsApp reminders. The code already works in **dry-run mode** (messages are logged, and everyone still gets email), so nothing breaks while you do this. Do the steps in order. Do the webhook (step 7) **after** the M5 deploy, because Meta needs a public HTTPS URL.

> Meta changes its dashboards often. Menu names below match what we expect; if a label differs, search Meta's "WhatsApp Cloud API — Get started" docs for the same step.

---

## What you need first

- A **Meta Business portfolio** (business.facebook.com) for your company, with **Business Verification** started (GST certificate or other registration documents).
- A **phone number for sending** that is **not** currently registered on the WhatsApp or WhatsApp Business app (a new SIM is easiest). It must receive an SMS or voice call once for verification.
- A **display name** for that number. "Notice Shield" must follow Meta's display-name rules (it should match your brand/website); Meta reviews it.
- A **payment method** for WhatsApp in the portfolio. Utility templates are charged per message; check Meta's current India pricing.

## 1. Create the app and WhatsApp Business Account

1. Go to **developers.facebook.com → My Apps → Create app**, choose the **Business** type, and link it to your Business portfolio.
2. In the app, **add the WhatsApp product**. This creates a **WhatsApp Business Account (WABA)** and gives you a free test number you can use before your real number is approved.

## 2. Add your real phone number

1. In **WhatsApp Manager → Phone numbers → Add phone number**, enter the display name and number, then verify it by SMS or voice.
2. Note the **Phone number ID** (a long number, not the phone number itself). This is `GST_WA_PHONE_NUMBER_ID`.

## 3. Create a permanent access token

Temporary tokens from the app dashboard expire in about a day, so use a System User:

1. **Business settings → Users → System users → Add**, role **Admin**.
2. **Assign assets**: the app (full control) and the WhatsApp Business Account (full control).
3. **Generate new token** for the app with permissions **`whatsapp_business_messaging`** and **`whatsapp_business_management`**, and no expiry.
4. Store it as `GST_WA_TOKEN`. Never commit it; it goes only into Render's environment variables.

## 4. App secret (used to check webhook signatures)

**App dashboard → App settings → Basic → App secret → Show**. Store it as `GST_WA_APP_SECRET`. Meta signs every webhook call with it (`X-Hub-Signature-256`), and the server rejects anything unsigned or wrongly signed.

## 5. Verify token (your own random string)

Make one and keep it; you'll paste the same value into Render and into Meta:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Store it as `GST_WA_VERIFY_TOKEN`.

## 6. Submit the message templates

**WhatsApp Manager → Message templates → Create template.** Create these **four** templates, each with:

- **Category:** Utility
- **Language:** English (Kannada and Hindi come later, after translation)
- **Name, body, footer and samples:** exactly as below. The server sends parameters in this order; if the text changes, `gst/notify/whatsapp_templates.yaml` must change too (a test keeps this file and that YAML in sync).

### `notice_shield_due_reminder`

Body:

```
Hello {{1}}, this is a reminder from Notice Shield. Your {{2}} for {{3}} is due on {{4}}. Please check with your CA that it is ready to file.
```

Footer: `Reply STOP to stop WhatsApp reminders`

Samples: {{1}} `Sri Ganesh Stores` · {{2}} `GSTR-3B` · {{3}} `October 2026` · {{4}} `20-11-2026`

### `notice_shield_overdue_reminder`

Body:

```
Hello {{1}}, your {{2}} for {{3}} was due on {{4}} and is not yet marked as filed in Notice Shield. Estimated late fee so far: {{5}}. Please ask your CA to file it soon, or mark it as filed if it is already done.
```

Footer: `Reply STOP to stop WhatsApp reminders`

Samples: {{1}} `Sri Ganesh Stores` · {{2}} `GSTR-3B` · {{3}} `October 2026` · {{4}} `20-11-2026` · {{5}} `₹400`

### `notice_shield_report_ready`

Body:

```
Hello {{1}}, your Notice Shield GST check for {{2}} is ready: {{3}} item(s) to fix and {{4}} to check with your CA. Tap the button below to open it.
```

Footer: `Reply STOP to stop WhatsApp messages`

Samples: {{1}} `Sri Ganesh Stores` · {{2}} `October 2026` · {{3}} `5` · {{4}} `4`

Button: **Call to action → Visit website**, text `Open report`, URL type **Dynamic**, URL `https://<your-domain>/r/{{1}}`, sample `2026-10`.
(`/r/2026-10` just redirects to the month screen, which needs sign-in, so the link reveals nothing on its own.)

### `notice_shield_ca_overdue_copy`

Body:

```
Hello, this is Notice Shield writing on behalf of your client {{1}}. Their {{2}} for {{3}} is {{4}} day(s) late and not yet marked as filed. Estimated late fee so far: {{5}}. You can see the details in your Notice Shield client list.
```

Footer: `Reply STOP to stop WhatsApp messages`

Samples: {{1}} `Sri Ganesh Stores` · {{2}} `GSTR-3B` · {{3}} `October 2026` · {{4}} `8` · {{5}} `₹400`

Approval usually takes minutes to a day. If Meta re-categorises a template as Marketing, don't accept that: edit it to stay transactional, or tell me and we'll adjust the text.

## 7. Connect the webhook (after the M5 deploy)

1. In **Render**, set the environment variables below with `GST_WA_MODE=dry_run` and deploy.
2. **App dashboard → WhatsApp → Configuration → Webhook → Edit:**
   - **Callback URL:** `https://<your-domain>/api/v1/webhooks/whatsapp`
   - **Verify token:** the value of `GST_WA_VERIFY_TOKEN`
   - Click **Verify and save**. Meta calls `GET /api/v1/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=…&hub.challenge=…`, and the server echoes the challenge only if the token matches.
3. Under **Webhook fields**, **subscribe to `messages`**. That one field carries both incoming messages (STOP/START) and delivery statuses (sent/delivered/read/failed).

## 8. Go live

1. Set `GST_WA_MODE=live` and `GST_WA_API_VERSION` to the current Graph API version shown in the app dashboard (the default `v21.0` is a placeholder, TODO-VERIFY). Redeploy. In live mode the server refuses to start if any of the four credentials is missing.
2. **Test with your own number:**
   - In the app's **Settings → WhatsApp reminders**, enter your number, tick the box and turn it on.
   - Run a check on a month: you should get `notice_shield_report_ready` with an **Open report** button.
   - Trigger the reminder job (`POST /api/v1/internal/reminders/run` with `X-Internal-Secret`, or wait for the daily cron) on a day a reminder is due: you should get a WhatsApp message **instead of** email.
   - Reply `STOP`: you get a confirmation, Settings shows reminders off, and the next reminder comes by email. Reply `START` to turn them back on.
3. Watch **WhatsApp Manager → Insights / quality rating** for the first weeks.

## Environment variables (Render)

| Variable | Value | Needed |
|---|---|---|
| `GST_WA_MODE` | `dry_run` until step 8, then `live` | always |
| `GST_WA_TOKEN` | System User token (step 3) | live |
| `GST_WA_PHONE_NUMBER_ID` | Phone number ID (step 2) | live |
| `GST_WA_APP_SECRET` | App secret (step 4) | live, and for the webhook |
| `GST_WA_VERIFY_TOKEN` | your random string (step 5) | live, and for the webhook |
| `GST_WA_API_VERSION` | current Graph API version, e.g. `v21.0` | live |
| `GST_PUBLIC_BASE_URL` | `https://<your-domain>` | always (links in messages) |

## How the app uses WhatsApp (for your reference)

- **Who gets messages:** only people who ticked the WhatsApp box (owners at onboarding or in Settings; CAs on their client list). We store the time, the number and the consent-text version. Entering a number without ticking the box sends nothing.
- **Which channel:**
  - In-app reminders always.
  - The owner gets WhatsApp if opted in; otherwise, or if WhatsApp fails (dry-run counts as not sent), email.
  - Overdue reminders also go to the CA: by WhatsApp if the CA opted in, otherwise by email.
  - "Report ready" is WhatsApp-only and at most once per month per day. There's no email for it, because the owner is already looking at the report.
- **STOP:** replying `STOP` (also `UNSUBSCRIBE`, `CANCEL`, `OPT OUT`) turns WhatsApp off for every account using that number, and the person gets one confirmation. `START` turns it back on. People can also switch it off in Settings.
- **Other messages:** people get one automatic "this number only sends reminders" reply per day. We store no message text in v1, only what we did with it.
- **v1.5 (two-way bot):** incoming messages go through `InboundRouter` in `gst/notify/whatsapp_webhook.py`, keyed by message type. Adding a `document` handler (send your GSTR-2B on WhatsApp) or a conversational `text` handler doesn't touch signature checking, de-duplication or status handling.

## Troubleshooting

| What you see | Likely cause |
|---|---|
| "Verify and save" fails | `GST_WA_VERIFY_TOKEN` in Render differs from what you typed in Meta, or the app isn't deployed / is asleep (open the site once, then retry) |
| Webhook calls get 401 | `GST_WA_APP_SECRET` is wrong (it must be the secret of the same app) |
| Webhook calls get 503 | `GST_WA_APP_SECRET` isn't set |
| Message log shows `failed` with 132001 | Template name/language not approved yet or misspelled |
| `failed` with 131047 | A free-form reply was sent outside the 24-hour window (only STOP/START/help replies are free-form, sent right after the person writes) |
| `failed` with 131026 | Number isn't on WhatsApp or can't receive messages; email fallback was used |
| `failed` with 190 | Access token expired or revoked: generate a new System User token |

Exact error-code meanings are in Meta's Cloud API error-code reference; the server stores the code and title for each failed message.
