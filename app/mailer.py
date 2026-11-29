"""SMTP TLS (:587) mailer that emails generated EPUBs to Kindle and cleans up temp files."""

from __future__ import annotations

import logging
import shutil
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from app.config import Settings

logger = logging.getLogger(__name__)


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


def send_epub_to_kindle(
    epub_path: Path,
    settings: Settings,
    *,
    subject: str | None = None,
    kindle_email: str | None = None,
    delete_after_send: bool = True,
) -> None:
    """Send an EPUB attachment over SMTP STARTTLS (:587) and always delete temp files."""
    recipient = (kindle_email or settings.kindle_email).strip()
    sender = settings.effective_sender_email.strip()

    try:
        if not recipient:
            raise MailerError("KINDLE_EMAIL is not configured.")
        if not sender:
            raise MailerError("SENDER_EMAIL or SMTP_USERNAME must be configured.")
        if not settings.smtp_username or not settings.smtp_password:
            raise MailerError("SMTP_USERNAME and SMTP_PASSWORD must be configured.")
        if not epub_path.is_file():
            raise MailerError(f"EPUB file not found: {epub_path}")

        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = recipient
        msg["Subject"] = subject or epub_path.stem
        msg.set_content("Sent via send-to-kindle.")

        epub_bytes = epub_path.read_bytes()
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

        logger.info("Sent EPUB %s (%d bytes) to %s.", epub_path.name, len(epub_bytes), recipient)
    except MailerError:
        raise
    except Exception as exc:
        raise MailerError(
            f"Failed to send EPUB to {recipient} via {settings.smtp_host}:{settings.smtp_port}: {exc}"
        ) from exc
    finally:
        if delete_after_send:
            cleanup_temp_epub(epub_path)
