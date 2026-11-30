# InkStill (`send-to-kindle`)

A complete **personal E-Ink reading press** — combining a **FastAPI + Cloud Run backend**, an **E-Ink web app**, and a native **iOS / macOS SwiftUI app + Share Extension** — that turns web articles, X/Twitter articles & threads, pasted text, and screenshots into crisp `.epub` books with custom 3:4 AI ink-sketch covers and emails them straight to your Kindle (or exports via **Share .epub**).

---

## Repository Map

```text
send-to-kindle/
├── app/                          # FastAPI backend + E-Ink Web App (Google Cloud Run)
│   ├── main.py                   # API routes, SSE /api/send-stream, Apple/Google/Passphrase auth, /api/me
│   ├── auth.py                   # Sign in with Apple (JWKS) + Google OIDC verification & session JWTs
│   ├── archive.py                # Per-user isolated Firestore / SQLite archive & EPUB storage
│   ├── config.py                 # Pydantic Settings loaded from environment / .env
│   ├── ingest.py                 # FixTweet (X Articles) + Jina Reader + Playwright fallback + text/image
│   ├── llm.py                    # Swappable google-genai, litert_lm, and openai structured providers
│   ├── cover_builder.py          # 2-layer 1500x2000 (3:4) xkcd-inspired monochrome cover generator
│   ├── epub_builder.py           # Pure-Python Markdown -> EPUB with full-bleed SVG cover & Kindle CSS
│   ├── mailer.py                 # SMTP STARTTLS (:587) delivery to Kindle + guaranteed temp cleanup
│   └── static/                   # Timeless E-Ink web app (HTML, CSS, vanilla JS)
├── ios/                          # InkStill native SwiftUI iOS & macOS App + iOS Share Extension
│   ├── project.yml               # XcodeGen project definition (com.hridayc.inkpress, Build 2)
│   ├── SendToKindle.xcodeproj/   # Generated Xcode project
│   ├── SendToKindle/             # Main SwiftUI app (Views, ViewModels, Services, Models, Theme, Assets)
│   └── SendToKindleShare/        # Embedded iOS Share Extension (InkStillShare.appex)
├── scripts/
│   └── save_x_cookies.py         # Local headed Chromium helper to capture X cookies & X_COOKIES_B64
├── tests/                        # Pytest unit & integration test suite (61 tests)
├── Dockerfile                    # Playwright-ready Cloud Run container binding ${PORT:-8000}
├── .env.example                  # Environment variable template
├── requirements.txt              # Runtime dependencies
└── requirements-dev.txt          # Test dependencies
```

---

## Quick Commands

### Backend (Local & Tests)
```bash
.venv/bin/pytest -v
.venv/bin/uvicorn app.main:app --reload
```

### Deploy Backend to Google Cloud Run
```bash
gcloud run deploy send-to-kindle \
  --project gen-lang-client-0352763467 \
  --source . \
  --region us-west1
```

### Native iOS / macOS App (`ios/`)
```bash
cd ios
xcodegen generate
open SendToKindle.xcodeproj
```

---

## Architecture

```text
InkStill iOS / macOS / Share Extension / Web App / curl
   │  Bearer JWT (Apple/Google Sign-In) or X-API-Key
   │  POST /api/send-stream (SSE) or POST /send
   ▼
app/main.py (FastAPI on Cloud Run)
   ├── Multi-user isolated Firestore shelves (users/{uid}/archive & users/{uid}/epubs)
   ├── SYNC_MODE=true  (Cloud Run): runs inline -> 200 OK / SSE stages
   └── SYNC_MODE=false (always-on): BackgroundTasks -> 202 Accepted
   │
   ▼
app/ingest.py
   ├── image bytes -> passed directly to multimodal LLM
   ├── raw text    -> passed directly to LLM
   └── url         -> FixTweet API (x.com / twitter.com) or https://r.jina.ai/{url}
                      └─ fallback to headless Playwright (Chromium + cookies.json / X_COOKIES_B64)
   │
   ▼
app/llm.py (Swappable via LLM_PROVIDER)
   ├── gemini (default: gemini-3.5-flash-lite, structured JSON)
   ├── litert_lm    (on-device .litertlm bundle or `litert-lm serve`)
   └── openai       (OpenAI structured outputs + vision)
   │  -> { title, author, category, cover_sketch_idea, markdown_body }
   ▼
app/cover_builder.py (2-Layer "Anti-Slop" Cover @ 1500x2000 3:4, pure #FFFFFF)
   ├── Layer 1 (AI, optional): google-genai (`COVER_IMAGE_MODEL=gemini-nano-banana-2.1`)
   │      draws ONLY a wordless xkcd-style black fine-liner spot sketch -> high-contrast ink post-process
   └── Layer 2 (Pillow): deterministic eyebrow, serif title, italic author, footer rule, monochrome source mark
       (gracefully falls back to typography-only if GENERATE_COVERS=false or image gen fails)
   │
   ▼
app/epub_builder.py
   └── markdown (fenced_code, tables, smarty) + ebooklib + full-bleed SVG cover.xhtml + Kindle CSS
   │
   ▼
app/mailer.py + app/archive.py
   ├── Saves EPUB & cover to user's Firestore shelf (available via Share .epub / download)
   └── Optional SMTP STARTTLS (:587) -> user's @kindle.com address + guaranteed temp cleanup
```

---

## API Reference

### `GET /health`

Returns service health and active runtime settings:

```bash
curl https://<your-cloud-run-url>/health
```

```json
{
  "status": "ok",
  "llm_provider": "google-genai",
  "sync_mode": true,
  "generate_covers": true
}
```

### `POST /send`

Requires header `X-API-Key: <API_KEY>` and multipart form data with at least one of `url`, `text`, or `image`.

Optional form fields:
- `title`: optional title hint.
- `kindle_email`: optional per-request Kindle email override.
- `cover`: `"ai"` (default when `GENERATE_COVERS=true`), `"minimal"` (typography-only cover, skips AI sketch), or `"none"` (omit cover).

**Send a URL:**

```bash
curl -X POST https://<your-cloud-run-url>/send \
  -H "X-API-Key: $API_KEY" \
  -F "url=https://example.com/long-essay" \
  -F "cover=ai"
```

**Send raw text (typography-only minimal cover):**

```bash
curl -X POST https://<your-cloud-run-url>/send \
  -H "X-API-Key: $API_KEY" \
  -F "title=Meeting Notes" \
  -F "cover=minimal" \
  -F "text=Paste any notes, essay draft, or excerpt here..."
```

**Send an image (screenshot, book page, slide, handwritten note):**

```bash
curl -X POST https://<your-cloud-run-url>/send \
  -H "X-API-Key: $API_KEY" \
  -F "image=@screenshot.png"
```

- When `SYNC_MODE=true` (default for Cloud Run): returns `200 OK` after the EPUB has been emailed.
- When `SYNC_MODE=false`: returns `202 Accepted` immediately and processes via FastAPI `BackgroundTasks`.

---

## Kindle EPUB Cover Generator (2-Layer "Anti-Slop" Design)

Every generated EPUB includes a crisp **1600×2560** pure `#FFFFFF` cover embedded via `book.set_cover("cover.jpg", ...)` so Amazon Send-to-Kindle displays it sharply in your Kindle Library and lock screen:

1. **Layer 1 (AI Spot Sketch — optional):** Using `google-genai` (`COVER_IMAGE_MODEL=gemini-nano-banana-2.1`), the model generates **only** a wordless, minimalist xkcd-style black fine-liner ink sketch based on the LLM's concrete `cover_sketch_idea`. Pillow then post-processes the sketch to pure `#000000` ink on pure `#FFFFFF` white for crisp E-Ink rendering.
2. **Layer 2 (Deterministic Pillow Typography & Badges):** Pillow draws all text and UI elements cleanly — uppercase `{CATEGORY} · {N} MIN READ` eyebrow, auto-wrapped editorial serif title (max 4 lines), italic serif author, centered ~960×960 spot sketch, crisp horizontal footer rule stopping left of the bottom-right logo, bottom-left domain/source label, and a 4×-supersampled monochrome source mark (`X ARTICLE`, `SUBSTACK`, `GITHUB`, `MEDIUM`, `HACKER NEWS`, `REDDIT`, `SCREENSHOT`, `WEB`).
3. **Graceful Fallback:** If `GENERATE_COVERS=false`, `cover=minimal`, or image generation fails, the service silently falls back to the typography-only cover and never blocks Kindle delivery.

---

## Local Setup & Testing

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
playwright install chromium

cp .env.example .env
# Edit .env with your API_KEY, GEMINI_API_KEY, SMTP credentials, and KINDLE_EMAIL

uvicorn app.main:app --reload --port 8000
```

Run the test suite:

```bash
pytest -v
```

---

## Amazon Kindle Setup

1. Open **Amazon → Manage Your Content and Devices → Preferences → Personal Document Settings**.
2. Note your **Send-to-Kindle E-Mail Address** (for example, `hridayc_KDCMPX@kindle.com`) and set `KINDLE_EMAIL` to it.
3. Under **Approved Personal Document E-mail List**, add your `SENDER_EMAIL` (e.g., your Gmail address).
4. If using Gmail (`SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`), create a **Google App Password** (requires 2FA enabled) and set it as `SMTP_PASSWORD`.

---

## Capturing X / Twitter Cookies (Optional)

X/Twitter aggressively blocks unauthenticated scrapes. To send X posts and threads reliably:

1. Run the helper script locally (requires a display):

   ```bash
   python scripts/save_x_cookies.py
   ```

2. Log into X in the Chromium window that opens, wait for your home feed to load, and press **ENTER** in the terminal.
3. The script writes `cookies.json` locally and prints a single-line `X_COOKIES_B64` value.
4. For **local runs**, keep `cookies.json` in the repo root (it is git-ignored).
5. For **Google Cloud Run**, store the printed base64 string in Secret Manager or the `X_COOKIES_B64` environment variable.

---

## Swapping LLM Providers

Set `LLM_PROVIDER` in your environment:

| `LLM_PROVIDER` | Required Config | Notes |
| --- | --- | --- |
| `google-genai` *(default)* | `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | Uses `GEMINI_MODEL=gemini-3.5-flash-lite`, structured JSON output, omits deprecated `temperature`. |
| `openai` | `OPENAI_API_KEY` | Uses `OPENAI_MODEL=gpt-4o-mini` (or any vision-capable model) with structured outputs. |
| `litert_lm` | `LITERT_MODEL_PATH` *(or `LITERT_BASE_URL`)* | Uses local `litert_lm.Engine` (install `litert-lm-api`) or an HTTP `litert-lm serve` endpoint. |

---

## Deploying to Google Cloud Run

> **Why `SYNC_MODE=true`?** By default Cloud Run throttles CPU immediately after returning an HTTP response, which would freeze or kill FastAPI `BackgroundTasks`. Keep `SYNC_MODE=true` on Cloud Run so the entire pipeline completes before returning `200 OK`.

### 1. Store Sensitive Values in Secret Manager

```bash
export PROJECT_ID="your-gcp-project-id"
export REGION="us-central1"
gcloud config set project "$PROJECT_ID"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com

printf '%s' "your-strong-api-key"    | gcloud secrets create stk-api-key --data-file=-
printf '%s' "your-gemini-api-key"    | gcloud secrets create stk-gemini-key --data-file=-
printf '%s' "your-smtp-app-password" | gcloud secrets create stk-smtp-password --data-file=-
# Optional X/Twitter cookies from scripts/save_x_cookies.py:
printf '%s' "$(base64 -w0 cookies.json)" | gcloud secrets create stk-x-cookies-b64 --data-file=-
```

Grant your Cloud Run runtime service account access to read secrets (`roles/secretmanager.secretAccessor`):

```bash
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

for SECRET in stk-api-key stk-gemini-key stk-smtp-password stk-x-cookies-b64; do
  gcloud secrets add-iam-policy-binding "$SECRET" \
    --member="serviceAccount:${SA}" \
    --role="roles/secretmanager.secretAccessor"
done
```

### 2. Deploy Directly From Source

Playwright's headless Chromium needs at least **1–2 GiB RAM** and a generous request timeout (e.g., `180s`):

```bash
gcloud run deploy send-to-kindle \
  --source . \
  --region "$REGION" \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 2 \
  --timeout 180 \
  --concurrency 4 \
  --min-instances 0 \
  --max-instances 3 \
  --set-env-vars "SYNC_MODE=true,LLM_PROVIDER=google-genai,GEMINI_MODEL=gemini-3.5-flash-lite,GENERATE_COVERS=true,COVER_IMAGE_MODEL=gemini-nano-banana-2.1,SMTP_HOST=smtp.gmail.com,SMTP_PORT=587,SMTP_USERNAME=your.email@gmail.com,SENDER_EMAIL=your.email@gmail.com,KINDLE_EMAIL=hridayc_KDCMPX@kindle.com" \
  --set-secrets "API_KEY=stk-api-key:latest,GEMINI_API_KEY=stk-gemini-key:latest,SMTP_PASSWORD=stk-smtp-password:latest,X_COOKIES_B64=stk-x-cookies-b64:latest"
```

*(Authentication is enforced by the `X-API-Key` header in `app/main.py`, so `--allow-unauthenticated` lets iOS Shortcuts reach the Cloud Run URL directly.)*

### 3. Verify Deployment

```bash
SERVICE_URL=$(gcloud run services describe send-to-kindle --region "$REGION" --format='value(status.url)')
curl "$SERVICE_URL/health"
```

---

## iOS Shortcut Guide (Share Sheet)

Set up a single iOS Shortcut that appears in the Share Sheet for **Safari pages, X/Twitter posts, selected text, and screenshots/photos**:

1. Open the **Shortcuts** app on your iPhone/iPad and tap **+** to create a new shortcut named **Send to Kindle**.
2. Tap the **ⓘ** (Info) icon at the bottom → enable **Show in Share Sheet**.
3. Tap the input banner at the top (**Receive Any input from Share Sheet**) and allow: **URLs, Articles, Safari web pages, Images, Text, Rich Text**. Set *If there's no input* → **Ask For Text**.
4. Add actions in order:
   1. **Get Type** of `Shortcut Input`.
   2. **If** `Type` **is** `Image` (or `Photo Media`):
      - Add **Get Contents of URL**:
        - **URL**: `https://<your-cloud-run-url>/send`
        - **Method**: `POST`
        - **Headers**:
          - `X-API-Key`: `<your API_KEY>`
        - **Request Body**: `Form`
        - Add Form Field → Type **File**, Key `image`, Value `Shortcut Input`.
   3. **Otherwise**:
      - Add **Get URLs from Input** (`Shortcut Input`).
      - **If** `URLs` **has any value**:
        - Add **Get Contents of URL**:
          - **URL**: `https://<your-cloud-run-url>/send`
          - **Method**: `POST`
          - **Headers**: `X-API-Key`: `<your API_KEY>`
          - **Request Body**: `Form`
          - Add Form Field → Type **Text**, Key `url`, Value `URLs` *(first item)*.
      - **Otherwise**:
        - Add **Get Contents of URL**:
          - **URL**: `https://<your-cloud-run-url>/send`
          - **Method**: `POST`
          - **Headers**: `X-API-Key`: `<your API_KEY>`
          - **Request Body**: `Form`
          - Add Form Field → Type **Text**, Key `text`, Value `Shortcut Input`.
   4. **End If**
5. *(Optional)* Parse confirmation feedback:
   - Add **Get Dictionary Value** → Key `title` in `Contents of URL`.
   - Add **Show Notification** → Title `Sent to Kindle`, Body `Dictionary Value`.

Now whenever you tap **Share → Send to Kindle** from Safari, X, Photos, or Notes, your document is converted into a crisp EPUB and delivered to your Kindle automatically!
