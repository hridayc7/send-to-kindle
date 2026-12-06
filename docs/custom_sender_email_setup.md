# Per-User Custom Sender Email Setup Runbook (`mail.simpleink.app`)

SimpleInk assigns every user a unique, collision-safe sender address (e.g. `hriday-4f2a@mail.simpleink.app`, customizable via `PUT /api/me` with `sender_handle`) so each reader adds their own personal address to Amazon's **Approved Personal Document E-mail List**.

## Outbound Provider Priority

SimpleInk automatically routes outbound Kindle emails in this order (all with `From: SimpleInk <user@mail.simpleink.app>` and `Reply-To: <SUPPORT_EMAIL>`):

1. **Resend HTTP API** — active whenever `RESEND_API_KEY` is set (free up to 3,000 emails/month; recommended for launch).
2. **AWS SES SMTP** — active whenever `RESEND_API_KEY` is empty and `SES_SMTP_HOST` is set (~$0.10 per 1,000 emails; 1-env-var switch when scaling past Resend's free tier).
3. **Gmail / Generic SMTP Fallback** — unchanged default whenever neither Resend nor SES is configured.

---

## Option A: Launch with Resend (Recommended)

### 1. Add `mail.simpleink.app` in Resend
1. Go to **Resend Dashboard → Domains → Add Domain**.
2. Enter `mail.simpleink.app` (using a dedicated subdomain protects your root `simpleink.app` domain reputation).
3. Choose the region closest to your Cloud Run service (e.g. `us-east-1` or `us-west-2`).

### 2. Add DNS Records in Cloudflare
In **Cloudflare Dashboard → simpleink.app → DNS → Records**, add the following records with **Proxy status = DNS only (gray cloud)**:

| Purpose | Type | Name | Content / Value | Priority / TTL |
| --- | --- | --- | --- | --- |
| **DKIM** | `TXT` | `resend._domainkey.mail` | `p=MIGfMA0GCSqGSIb3...` *(copy exact value from Resend)* | Auto |
| **SPF (MAIL FROM)** | `TXT` | `send.mail` | `v=spf1 include:amazonses.com ~all` | Auto |
| **MX (Bounces)** | `MX` | `send.mail` | `feedback-smtp.<region>.amazonses.com` *(copy exact host from Resend)* | Priority `10` |
| **DMARC** | `TXT` | `_dmarc.mail` | `v=DMARC1; p=none; rua=mailto:dmarc@simpleink.app` | Auto |

> After 1–2 weeks of clean delivery, tighten DMARC to `v=DMARC1; p=quarantine; adkim=r; aspf=r; rua=mailto:dmarc@simpleink.app`.

Click **Verify DNS Records** in Resend until status shows **Verified**.

### 3. Configure Bounce Detection Webhook in Resend
1. Go to **Resend Dashboard → Webhooks → Add Webhook**.
2. **Endpoint URL:** `https://<YOUR_CLOUD_RUN_URL>/api/webhooks/resend`
3. **Events to subscribe:**
   - `email.bounced`
   - `email.complained`
   - `email.delivered` *(auto-clears warnings once delivery succeeds)*
4. Copy the generated **Signing Secret** (`whsec_...`).

### 4. Enable on Google Cloud Run
```bash
gcloud run services update send-to-kindle \
  --region us-west1 \
  --update-env-vars "\
SENDER_EMAIL_DOMAIN=mail.simpleink.app,\
RESEND_API_KEY=re_xxxxxxxxxxxxxxxxx,\
RESEND_WEBHOOK_SECRET=whsec_xxxxxxxxxxxxxxxxx,\
SUPPORT_EMAIL=hello@simpleink.app"
```

---

## Option B: Scaling to AWS SES SMTP (1-Env-Var Switch)

When monthly volume outgrows Resend's 3k free tier, switch to AWS SES without changing code or users' approved addresses (`@mail.simpleink.app` stays identical!).

### 1. Verify Domain Identity in AWS SES
1. Open **AWS SES Console → Verified identities → Create identity → Domain**.
2. Enter `mail.simpleink.app` and enable **Easy DKIM (RSA_2048_BIT)**.
3. Under **Custom MAIL FROM domain**, set `send.mail.simpleink.app`.
4. Request **Production Access** in SES (outside the SES Sandbox) so you can deliver to any `@kindle.com` address.

### 2. Add DNS Records in Cloudflare (DNS only / gray cloud)

| Purpose | Type | Name | Content / Value | Priority / TTL |
| --- | --- | --- | --- | --- |
| **DKIM #1** | `CNAME` | `<token1>._domainkey.mail` | `<token1>.dkim.amazonses.com` | Auto |
| **DKIM #2** | `CNAME` | `<token2>._domainkey.mail` | `<token2>.dkim.amazonses.com` | Auto |
| **DKIM #3** | `CNAME` | `<token3>._domainkey.mail` | `<token3>.dkim.amazonses.com` | Auto |
| **SPF (MAIL FROM)** | `TXT` | `send.mail` | `v=spf1 include:amazonses.com ~all` | Auto |
| **MX (Bounces)** | `MX` | `send.mail` | `feedback-smtp.<aws-region>.amazonses.com` | Priority `10` |
| **DMARC** | `TXT` | `_dmarc.mail` | `v=DMARC1; p=quarantine; rua=mailto:dmarc@simpleink.app` | Auto |

### 3. Create SMTP Credentials & Switch Cloud Run
1. Go to **AWS SES → SMTP settings → Create SMTP credentials** (save the generated SMTP username & password).
2. Clear `RESEND_API_KEY` and set the `SES_SMTP_*` vars on Cloud Run:

```bash
gcloud run services update send-to-kindle \
  --region us-west1 \
  --update-env-vars "\
SENDER_EMAIL_DOMAIN=mail.simpleink.app,\
RESEND_API_KEY=,\
SES_SMTP_HOST=email-smtp.us-west-2.amazonaws.com,\
SES_SMTP_PORT=587,\
SES_SMTP_USERNAME=AKIAXXXXXXXXXXXXXXXX,\
SES_SMTP_PASSWORD=YOUR_SES_SMTP_PASSWORD,\
SUPPORT_EMAIL=hello@simpleink.app"
```

---

## Verification & Rollback Checklist

1. **Verify DNS propagation:**
   ```bash
   dig TXT send.mail.simpleink.app +short
   dig TXT _dmarc.mail.simpleink.app +short
   dig TXT resend._domainkey.mail.simpleink.app +short
   ```
2. **Verify API profile response:**
   ```bash
   curl -sS -H "X-API-Key: $API_KEY" https://<YOUR_CLOUD_RUN_URL>/api/me | jq '{sender_domain_configured, personal_sender_email, sender_email, sender_delivery_warning}'
   ```
   Confirm `"sender_domain_configured": true` and `"personal_sender_email": "<handle>@mail.simpleink.app"`.
3. **Test custom handle update (optional):**
   ```bash
   curl -sS -X PUT -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
     -d '{"sender_handle":"hriday"}' https://<YOUR_CLOUD_RUN_URL>/api/me | jq '.personal_sender_email'
   ```
4. **Instant rollback to legacy Gmail SMTP:**
   ```bash
   gcloud run services update send-to-kindle \
     --region us-west1 \
     --update-env-vars "RESEND_API_KEY=,SES_SMTP_HOST=,SENDER_EMAIL_DOMAIN="
   ```
