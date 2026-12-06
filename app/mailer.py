"""Kindle EPUB email delivery via Resend HTTP API, AWS SES SMTP, or Gmail/generic SMTP TLS (:587)."""

from __future__ import annotations

import base64
import logging
import shutil
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

RESEND_EMAILS_URL = "https://api.resend.com/emails"
DEFAULT_SENDER_DISPLAY_NAME = "SimpleInk"


class MailerError(RuntimeError):
    """Raised when sending the EPUB email to Kindle fails."""


def extract_email_address(raw: str | None) -> str:
    """Extract a bare email address from either 'Name <a@b.com>' or 'a@b.com'."""
    text = (raw or "").strip()
    if not text:
        return ""
    _, addr = parseaddr(text)
    addr = addr.strip()
    if addr and "@" in addr:
        return addr
    return text if "@" in text else ""


def format_sender_header(sender: str, display_name: str = DEFAULT_SENDER_DISPLAY_NAME) -> str:
    """Format a clean From header like 'SimpleInk <hriday-4f2a@mail.simpleink.app>'."""
    bare = extract_email_address(sender)
    if not bare:
        return ""
    clean_name = (display_name or DEFAULT_SENDER_DISPLAY_NAME).replace("\r", "").replace("\n", "").strip()
    return f"{clean_name} <{bare}>" if clean_name else bare


def active_mail_provider(settings: Settings) -> str:
    """Return the active outbound mail provider: 'resend', 'ses', or 'smtp'."""
    if settings.resend_api_key.strip():
        return "resend"
    if settings.ses_smtp_host.strip():
        return "ses"
    return "smtp"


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
    reply_to: str,
    subject: str,
    epub_name: str,
    epub_bytes: bytes,
    timeout: float,
) -> None:
    """Send an EPUB attachment through Resend's REST API using any verified domain address."""
    payload: dict[str, object] = {
        "from": format_sender_header(sender),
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
    if reply_to:
        payload["reply_to"] = reply_to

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


def _send_via_smtp(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    sender: str,
    recipient: str,
    reply_to: str,
    subject: str,
    epub_name: str,
    epub_bytes: bytes,
    timeout: float,
) -> None:
    """Send an EPUB attachment over STARTTLS SMTP (AWS SES SMTP or Gmail/generic SMTP)."""
    bare_sender = extract_email_address(sender)
    msg = EmailMessage()
    msg["From"] = format_sender_header(bare_sender)
    msg["To"] = recipient
    msg["Subject"] = subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content("Sent via SimpleInk.")
    msg.add_attachment(
        epub_bytes,
        maintype="application",
        subtype="epub+zip",
        filename=epub_name,
    )

    tls_context = ssl.create_default_context()
    with smtplib.SMTP(host, port, timeout=timeout) as smtp:
        smtp.ehlo()
        smtp.starttls(context=tls_context)
        smtp.ehlo()
        smtp.login(username, password)
        smtp.send_message(msg, from_addr=bare_sender, to_addrs=[recipient])


def send_epub_to_kindle(
    epub_path: Path,
    settings: Settings,
    *,
    subject: str | None = None,
    kindle_email: str | None = None,
    from_email: str | None = None,
    delete_after_send: bool = True,
) -> None:
    """Send an EPUB attachment via Resend, AWS SES SMTP, or SMTP STARTTLS (:587), always cleaning up temp files."""
    recipient = (kindle_email or settings.kindle_email).strip()
    sender = extract_email_address(from_email) or extract_email_address(settings.effective_sender_email)
    reply_to = extract_email_address(settings.effective_reply_to_email)
    final_subject = subject or epub_path.stem
    provider = active_mail_provider(settings)
    provider_label = (
        "Resend"
        if provider == "resend"
        else (
            f"AWS SES ({settings.ses_smtp_host.strip()}:{settings.ses_smtp_port})"
            if provider == "ses"
            else f"{settings.smtp_host}:{settings.smtp_port}"
        )
    )

    try:
        if not recipient:
            raise MailerError("KINDLE_EMAIL is not configured.")
        if not epub_path.is_file():
            raise MailerError(f"EPUB file not found: {epub_path}")

        epub_bytes = epub_path.read_bytes()

        # 1. Resend HTTP API (supports dynamic per-user @mail.simpleink.app senders)
        if provider == "resend":
            if not sender:
                domain = settings.sender_email_domain.strip().lstrip("@")
                sender = f"press@{domain}" if domain else ""
            if not sender:
                raise MailerError("SENDER_EMAIL or SENDER_EMAIL_DOMAIN must be configured for Resend.")
            _send_via_resend(
                api_key=settings.resend_api_key.strip(),
                sender=sender,
                recipient=recipient,
                reply_to=reply_to,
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

        # 2. AWS SES SMTP (1-env-var switch for scaling past Resend free tier)
        if provider == "ses":
            ses_host = settings.ses_smtp_host.strip()
            ses_user = settings.ses_smtp_username.strip()
            ses_pass = settings.ses_smtp_password.strip()
            if not ses_user or not ses_pass:
                raise MailerError(
                    "SES_SMTP_USERNAME and SES_SMTP_PASSWORD must be configured when SES_SMTP_HOST is set."
                )
            if not sender:
                domain = settings.sender_email_domain.strip().lstrip("@")
                sender = f"press@{domain}" if domain else ""
            if not sender:
                raise MailerError("SENDER_EMAIL or SENDER_EMAIL_DOMAIN must be configured for AWS SES.")
            _send_via_smtp(
                host=ses_host,
                port=settings.ses_smtp_port,
                username=ses_user,
                password=ses_pass,
                sender=sender,
                recipient=recipient,
                reply_to=reply_to,
                subject=final_subject,
                epub_name=epub_path.name,
                epub_bytes=epub_bytes,
                timeout=settings.http_timeout_seconds,
            )
            logger.info(
                "Sent EPUB %s (%d bytes) from %s to %s via AWS SES SMTP (%s:%d).",
                epub_path.name,
                len(epub_bytes),
                sender,
                recipient,
                ses_host,
                settings.ses_smtp_port,
            )
            return

        # 3. Fallback: standard Gmail / generic SMTP STARTTLS (:587)
        if not sender:
            raise MailerError("SENDER_EMAIL or SMTP_USERNAME must be configured.")
        if not settings.smtp_username or not settings.smtp_password:
            raise MailerError("SMTP_USERNAME and SMTP_PASSWORD must be configured.")

        _send_via_smtp(
            host=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username,
            password=settings.smtp_password,
            sender=sender,
            recipient=recipient,
            reply_to=reply_to,
            subject=final_subject,
            epub_name=epub_path.name,
            epub_bytes=epub_bytes,
            timeout=settings.http_timeout_seconds,
        )
        logger.info(
            "Sent EPUB %s (%d bytes) from %s to %s via SMTP.",
            epub_path.name,
            len(epub_bytes),
            sender,
            recipient,
        )
    except MailerError:
        raise
    except Exception as exc:
        raise MailerError(
            f"Failed to send EPUB to {recipient} via {provider_label}: {exc}"
        ) from exc
    finally:
        if delete_after_send:
            cleanup_temp_epub(epub_path)
