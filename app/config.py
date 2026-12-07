"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed configuration for the send-to-kindle FastAPI service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # API security and execution mode
    api_key: str = Field(default="", description="Required X-API-Key header secret.")
    sync_mode: bool = Field(
        default=True,
        description=(
            "When True (recommended for Cloud Run), process requests inline before "
            "returning 200 OK. When False, return 202 Accepted and run via BackgroundTasks."
        ),
    )
    log_level: str = Field(default="INFO", description="Python logging level.")

    # LLM provider configuration
    llm_provider: str = Field(
        default="google-genai",
        description="LLM backend: 'google-genai' (default, alias 'gemini'), 'litert_lm', or 'openai'.",
    )
    gemini_api_key: str = Field(default="", description="Google AI Studio / Gemini API key.")
    google_api_key: str = Field(
        default="",
        description="Fallback environment variable name for Gemini API key.",
    )
    gemini_model: str = Field(
        default="gemini-3.5-flash-lite",
        description="Gemini model identifier for google-genai.",
    )
    generate_covers: bool = Field(
        default=True,
        description=(
            "Generate AI monochrome editorial illustrations on Kindle EPUB covers when True. "
            "When False (or if image generation fails), falls back to typography-only covers."
        ),
    )
    cover_image_model: str = Field(
        default="gemini-nano-banana-2.1",
        description="Google Gen AI image model used for wordless monochrome editorial cover art.",
    )

    openai_api_key: str = Field(default="", description="OpenAI API key.")
    openai_model: str = Field(default="gpt-4o-mini", description="OpenAI chat model.")
    openai_base_url: Optional[str] = Field(
        default=None,
        description="Optional OpenAI-compatible base URL.",
    )

    litert_model_path: str = Field(
        default="",
        description="Local path to a .litertlm model bundle for litert_lm provider.",
    )
    litert_backend: str = Field(
        default="cpu",
        description="LiteRT-LM inference backend: 'cpu', 'gpu', or 'npu'.",
    )
    litert_vision_backend: str = Field(
        default="cpu",
        description="LiteRT-LM vision encoder backend for multimodal models.",
    )
    litert_base_url: Optional[str] = Field(
        default=None,
        description="Optional base URL for a running `litert-lm serve` HTTP server.",
    )
    litert_model_name: str = Field(
        default="litert-lm",
        description="Model name sent when using `litert-lm serve` HTTP mode.",
    )

    # Content ingestion / scraping
    jina_reader_base_url: str = Field(
        default="https://r.jina.ai/",
        description="Base URL prefix for Jina Reader.",
    )
    jina_api_key: str = Field(
        default="",
        description="Optional Jina Reader API key for higher rate limits.",
    )
    http_timeout_seconds: float = Field(
        default=30.0,
        description="Timeout in seconds for outbound HTTP requests.",
    )
    min_extracted_chars: int = Field(
        default=200,
        description="Minimum character count from Jina Reader before triggering Playwright fallback.",
    )
    playwright_timeout_ms: int = Field(
        default=30000,
        description="Playwright page navigation timeout in milliseconds.",
    )
    x_cookies_path: str = Field(
        default="cookies.json",
        description="Path to saved Playwright/browser cookies JSON file.",
    )
    x_cookies_b64: str = Field(
        default="",
        description="Base64-encoded JSON cookies string (ideal for Cloud Run secrets/env vars).",
    )

    # SMTP / Kindle delivery
    smtp_host: str = Field(default="smtp.gmail.com", description="SMTP server hostname.")
    smtp_port: int = Field(default=587, description="SMTP STARTTLS port.")
    smtp_username: str = Field(default="", description="SMTP login username.")
    smtp_password: str = Field(default="", description="SMTP login password or app password.")
    sender_email: str = Field(
        default="",
        description="Approved sender address (defaults to SMTP_USERNAME if unset).",
    )
    resend_api_key: str = Field(
        default="",
        description="Optional Resend API key for transactional email via verified domain (overrides SES/SMTP when set).",
    )
    resend_webhook_secret: str = Field(
        default="",
        description="Optional Resend/Svix webhook signing secret (e.g. 'whsec_...') for bounce/complaint webhooks.",
    )
    ses_smtp_host: str = Field(
        default="",
        description="Optional AWS SES SMTP hostname (e.g. 'email-smtp.us-west-2.amazonaws.com'). Used when RESEND_API_KEY is unset.",
    )
    ses_smtp_port: int = Field(
        default=587,
        description="AWS SES SMTP STARTTLS port (587 or 2587).",
    )
    ses_smtp_username: str = Field(
        default="",
        description="AWS SES SMTP credentials username.",
    )
    ses_smtp_password: str = Field(
        default="",
        description="AWS SES SMTP credentials password.",
    )
    sender_email_domain: str = Field(
        default="",
        description="Optional verified domain (e.g. 'mail.simpleink.app') for per-user personalized sender addresses.",
    )
    support_email: str = Field(
        default="",
        description="Optional Reply-To / support contact email (defaults to SENDER_EMAIL or hello@simpleink.app).",
    )
    testflight_public_url: str = Field(
        default="",
        description="Optional TestFlight public beta invite URL displayed on the SimpleInk landing page.",
    )
    kindle_email: str = Field(
        default="hridayc_KDCMPX@kindle.com",
        description="Target Send-to-Kindle email address.",
    )

    # Persistent sent-items archive (Cloud Firestore on Cloud Run, in-memory fallback locally)
    archive_backend: str = Field(
        default="auto",
        description="Archive storage backend: 'auto', 'firestore', 'memory', or 'none'.",
    )
    firestore_collection: str = Field(
        default="kindle_archive",
        description="Cloud Firestore collection name for archived sent documents.",
    )
    gcp_project_id: str = Field(
        default="",
        description="Optional GCP project ID override for Cloud Firestore.",
    )

    # Multi-user OAuth authentication (Sign in with Apple & Sign in with Google)
    apple_bundle_id: str = Field(
        default="com.hridayc.inkpress",
        description="Expected audience (Bundle ID) for Sign in with Apple identity tokens.",
    )
    google_oauth_client_id: str = Field(
        default="581792670014-5vl81526jv24o4mf0jncn5kvsdu5dmi3.apps.googleusercontent.com",
        description="Allowed Google OAuth Client ID(s) (comma-separated) for Google Sign-In ID tokens.",
    )
    google_web_client_id: str = Field(
        default="",
        description="Google OAuth Web Application Client ID used for browser /app Sign in with Google and Android Credential Manager.",
    )
    jwt_secret: str = Field(
        default="",
        description="HMAC secret for signing InkStill session JWTs (falls back to API_KEY).",
    )
    reviewer_passphrase: str = Field(
        default="",
        description="Optional isolated sandbox passphrase for Apple App Store / TestFlight Review.",
    )

    # Token & abuse protection quotas (owner + UNLIMITED_EMAILS accounts are unlimited)
    unlimited_emails: str = Field(
        default="hriday.chhabria7@gmail.com,hridaychhabria7@gmail.com",
        description="Comma-separated list of account emails exempt from daily/monthly/global quotas.",
    )
    user_daily_limit: int = Field(
        default=5,
        description="Max books per UTC day for non-owner users (0 disables limit).",
    )
    user_monthly_limit: int = Field(
        default=20,
        description="Max books per UTC calendar month for non-owner users (0 disables limit).",
    )
    global_daily_limit: int = Field(
        default=100,
        description="Global safety cap of non-owner books per UTC day across all users.",
    )
    max_input_chars: int = Field(
        default=60_000,
        description="Maximum character length of article/text passed to the LLM.",
    )
    max_image_bytes: int = Field(
        default=8 * 1024 * 1024,
        description="Maximum uploaded image size in bytes (default 8 MiB).",
    )

    # Async fire-and-forget jobs (Google Cloud Tasks) & Apple Push Notifications (APNs)
    cloud_tasks_queue: str = Field(
        default="",
        description="Google Cloud Tasks queue ID (e.g. 'inkstill-press-jobs'). Empty runs jobs in-process.",
    )
    cloud_tasks_location: str = Field(
        default="us-west1",
        description="Google Cloud Tasks region.",
    )
    service_base_url: str = Field(
        default="",
        description="Public Cloud Run base URL used as Cloud Tasks worker callback target.",
    )
    internal_job_secret: str = Field(
        default="",
        description="Shared secret authenticating Cloud Tasks worker callbacks (falls back to HMAC of API_KEY).",
    )
    apns_key_id: str = Field(
        default="",
        description="10-character Apple APNs Auth Key ID (.p8).",
    )
    apns_team_id: str = Field(
        default="5D9A7BCSZ6",
        description="Apple Developer Team ID for APNs JWT issuer.",
    )
    apns_private_key_b64: str = Field(
        default="",
        description="Base64-encoded Apple APNs .p8 private key PEM.",
    )
    apns_use_sandbox: bool = Field(
        default=False,
        description="Prefer APNs sandbox endpoint first (auto-retries opposite environment on BadDeviceToken).",
    )

    @property
    def effective_gemini_api_key(self) -> str:
        """Return GEMINI_API_KEY or fall back to GOOGLE_API_KEY."""
        return self.gemini_api_key or self.google_api_key

    @property
    def effective_sender_email(self) -> str:
        """Return SENDER_EMAIL or fall back to SMTP_USERNAME."""
        return self.sender_email or self.smtp_username

    @property
    def effective_reply_to_email(self) -> str:
        """Return configured SUPPORT_EMAIL, falling back to SENDER_EMAIL / SMTP_USERNAME / hello@simpleink.app."""
        return (
            self.support_email.strip()
            or self.effective_sender_email.strip()
            or "hello@simpleink.app"
        )

    @property
    def sender_domain_configured(self) -> bool:
        """Return True when SENDER_EMAIL_DOMAIN is configured for per-user sender addresses."""
        return bool((self.sender_email_domain or "").strip().lstrip("@"))

    @property
    def ses_smtp_configured(self) -> bool:
        """Return True when AWS SES SMTP credentials are fully configured."""
        return bool(
            self.ses_smtp_host.strip()
            and self.ses_smtp_username.strip()
            and self.ses_smtp_password.strip()
        )

    @staticmethod
    def normalize_email_for_whitelist(email: str) -> str:
        """Normalize an email for whitelist matching (case-insensitive; ignores dots on Gmail)."""
        cleaned = (email or "").strip().lower()
        if "@" not in cleaned:
            return cleaned
        local, domain = cleaned.rsplit("@", 1)
        if domain in {"gmail.com", "googlemail.com"}:
            local = local.split("+", 1)[0].replace(".", "")
            domain = "gmail.com"
        return f"{local}@{domain}"

    @property
    def unlimited_email_set(self) -> set[str]:
        """Normalized set of whitelisted emails that bypass all send quotas."""
        raw = self.unlimited_emails or ""
        return {
            self.normalize_email_for_whitelist(part)
            for part in raw.split(",")
            if part.strip()
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
