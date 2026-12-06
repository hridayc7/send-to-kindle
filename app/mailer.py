"""Kindle EPUB email delivery via Resend HTTP API (per-user domain senders) or SMTP TLS (:587)."""

from __future__ import annotations

import base64
import logging
import shutil
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

RESEND_EMAILS_URL = "https://api.resend.com/emails"


class MailerError(RuntimeError):
    """Raised when sending the EPUB email to Kindle fails."""


def cleanup_temp_epub(epub_path: Path) -> None:
    """Delete the temporary EPUB file and its dedicated temp parent directory if applicable."""
    try:
        epub_path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Failed to delete temp EPUB %s: %s", epub_path, exc)

    parent = epub_path.parent
    if parent.name.startswith("stk_epub_"):
        shutil.rmtree(parent, ignore_errors=True)


def _send_via_resend(
    *,
    api_key: str,
    sender: str,
    recipient: str,
    subject: str,
    epub_name: str,
    epub_bytes: bytes,
    timeout: float,
) -> None:
    """Send an EPUB attachment through Resend's REST API using any verified domain address."""
    payload = {
        "from": f"SimpleInk <{sender}>",
        "to": [recipient],
        "subject": subject,
        "text": "Sent to your Kindle via SimpleInk.",
        "attachments": [
            {
                "filename": epub_name,
                "content": base64.b64encode(epub_bytes).decode("ascii"),
            }
        ],
    }
    response = httpx.post(
        RESEND_EMAILS_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout,
    )
    if response.status_code >= 400:
        raise MailerError(f"Resend API error ({response.status_code}): {response.text[:240]}")


def send_epub_to_kindle(
    epub_path: Path,
    settings: Settings,
    *,
    subject: str | None = None,
    kindle_email: str | None = None,
    from_email: str | None = None,
    delete_after_send: bool = True,
) -> None:
    """Send an EPUB attachment via Resend (if configured) or SMTP STARTTLS (:587), always cleaning up temp files."""
    recipient = (kindle_email or settings.kindle_email).strip()
    sender = (from_email or settings.effective_sender_email).strip()
    final_subject = subject or epub_path.stem

    try:
        if not recipient:
            raise MailerError("KINDLE_EMAIL is not configured.")
        if not epub_path.is_file():
            raise MailerError(f"EPUB file not found: {epub_path}")

        epub_bytes = epub_path.read_bytes()

        # Prefer Resend HTTP API when RESEND_API_KEY is configured (enables dynamic per-user @mail.simpleink.app senders)
        if settings.resend_api_key.strip():
            if not sender:
                domain = settings.sender_email_domain.strip()
                sender = f"press@{domain}" if domain else ""
            if not sender:
                raise MailerError("SENDER_EMAIL or SENDER_EMAIL_DOMAIN must be configured for Resend.")
            _send_via_resend(
                api_key=settings.resend_api_key.strip(),
                sender=sender,
                recipient=recipient,
                subject=final_subject,
                epub_name=epub_path.name,
                epub_bytes=epub_bytes,
                timeout=settings.http_timeout_seconds,
            )
            logger.info(
                "Sent EPUB %s (%d bytes) from %s to %s via Resend.",
                epub_path.name,
                len(epub_bytes),
                sender,
                recipient,
            )
            return

        # Fallback: standard SMTP STARTTLS (:587)
        if not sender:
            raise MailerError("SENDER_EMAIL or SMTP_USERNAME must be configured.")
        if not settings.smtp_username or not settings.smtp_password:
            raise MailerError("SMTP_USERNAME and SMTP_PASSWORD must be configured.")

        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = recipient
        msg["Subject"] = final_subject
        msg.set_content("Sent via SimpleInk.")
        msg.add_attachment(
            epub_bytes,
            maintype="application",
            subtype="epub+zip",
            filename=epub_path.name,
        )

        tls_context = ssl.create_default_context()
        with smtplib.SMTP(
            settings.smtp_host,
            settings.smtp_port,
            timeout=settings.http_timeout_seconds,
        ) as smtp:
            smtp.ehlo()
            smtp.starttls(context=tls_context)
            smtp.ehlo()
            smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(msg)

        logger.info("Sent EPUB %s (%d bytes) from %s to %s via SMTP.", epub_path.name, len(epub_bytes), sender, recipient)
    except MailerError:
        raise
    except Exception as exc:
        raise MailerError(
            f"Failed to send EPUB to {recipient} via {settings.smtp_host}:{settings.smtp_port}: {exc}"
        ) from exc
    finally:
        if delete_after_send:
            cleanup_temp_epub(epub_path)
