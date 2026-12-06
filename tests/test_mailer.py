"""Unit tests for SMTP TLS (:587) Kindle mailer and guaranteed temp file cleanup."""

from __future__ import annotations

import smtplib
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.config import Settings
from app.epub_builder import build_epub
from app.llm import KindleDocument
from app.mailer import MailerError, send_epub_to_kindle


def test_send_epub_to_kindle_tls_587_and_deletes_temp_file(base_settings: Settings):
    doc = KindleDocument(
        title="Kindle Delivery Test",
        author="Tester",
        markdown_body="Hello Kindle!",
    )
    epub_path = build_epub(doc)
    temp_dir = epub_path.parent
    assert epub_path.is_file()
    assert temp_dir.name.startswith("stk_epub_")

    mock_smtp_instance = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    with patch("app.mailer.smtplib.SMTP", return_value=mock_smtp_cm) as mock_smtp_cls:
        send_epub_to_kindle(epub_path, base_settings, subject=doc.title)

    mock_smtp_cls.assert_called_once_with(
        "smtp.example.com",
        587,
        timeout=base_settings.http_timeout_seconds,
    )
    assert mock_smtp_instance.ehlo.call_count == 2
    mock_smtp_instance.starttls.assert_called_once()
    mock_smtp_instance.login.assert_called_once_with("sender@example.com", "app-password")
    mock_smtp_instance.send_message.assert_called_once()

    sent_msg = mock_smtp_instance.send_message.call_args.args[0]
    assert sent_msg["To"] == "hridayc_KDCMPX@kindle.com"
    assert sent_msg["From"] == "SimpleInk <sender@example.com>"
    assert sent_msg["Reply-To"] == "sender@example.com"
    assert sent_msg["Subject"] == "Kindle Delivery Test"

    attachments = list(sent_msg.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_content_type() == "application/epub+zip"
    assert attachments[0].get_filename() == "Kindle Delivery Test.epub"

    # Temp file and isolated stk_epub_ directory must be deleted
    assert not epub_path.exists()
    assert not temp_dir.exists()


def test_send_epub_deletes_temp_file_even_on_smtp_error(base_settings: Settings):
    doc = KindleDocument(
        title="Failure Cleanup Test",
        author="Tester",
        markdown_body="Body",
    )
    epub_path = build_epub(doc)
    temp_dir = epub_path.parent
    assert epub_path.is_file()

    mock_smtp_instance = MagicMock()
    mock_smtp_instance.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Bad credentials")
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    with patch("app.mailer.smtplib.SMTP", return_value=mock_smtp_cm):
        with pytest.raises(MailerError, match="Failed to send EPUB"):
            send_epub_to_kindle(epub_path, base_settings)

    # Temp files must STILL be deleted on failure
    assert not epub_path.exists()
    assert not temp_dir.exists()


def test_send_epub_missing_credentials_raises_and_cleans_up(tmp_path: Path, base_settings: Settings):
    epub_path = tmp_path / "sample.epub"
    epub_path.write_bytes(b"fake-epub")
    bad_settings = base_settings.model_copy(update={"smtp_password": ""})

    with pytest.raises(MailerError, match="SMTP_USERNAME and SMTP_PASSWORD"):
        send_epub_to_kindle(epub_path, bad_settings)

    assert not epub_path.exists()
