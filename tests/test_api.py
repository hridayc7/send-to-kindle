"""API and end-to-end pipeline tests for FastAPI endpoints (/health, /send)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.llm import KindleDocument
from app.main import app


def _client_with_settings(settings: Settings) -> TestClient:
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_health_endpoint(base_settings: Settings):
    client = _client_with_settings(base_settings)
    try:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {
            "status": "ok",
            "llm_provider": "google-genai",
            "sync_mode": True,
            "generate_covers": True,
        }
    finally:
        app.dependency_overrides.clear()


def test_send_requires_valid_api_key(base_settings: Settings):
    client = _client_with_settings(base_settings)
    try:
        r_missing = client.post("/send", data={"text": "hello"})
        assert r_missing.status_code == 401

        r_wrong = client.post(
            "/send",
            headers={"X-API-Key": "wrong-key"},
            data={"text": "hello"},
        )
        assert r_wrong.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_send_rejects_empty_payload(base_settings: Settings):
    client = _client_with_settings(base_settings)
    try:
        resp = client.post(
            "/send",
            headers={"X-API-Key": base_settings.api_key},
            data={},
        )
        assert resp.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_send_sync_mode_end_to_end_url(base_settings: Settings):
    """End-to-end test in SYNC_MODE=true: Jina -> LLM -> Cover -> real EPUB -> mocked SMTP."""
    import io
    import zipfile

    fake_doc = KindleDocument(
        title="Cloud Run Deep Dive",
        author="Cloud Architect",
        category="GUIDE",
        cover_sketch_idea="A stick figure launching tiny paper airplanes from a cloud.",
        markdown_body="## Intro\n\nCloud Run scales cleanly.\n\n```python\nprint('hi')\n```",
    )
    fake_provider = MagicMock()
    fake_provider.format_for_kindle = AsyncMock(return_value=fake_doc)

    mock_smtp_instance = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    long_jina_text = "Title: Cloud Run\n\n" + ("Detailed cloud architecture article content. " * 20)

    client = _client_with_settings(base_settings)
    try:
        with (
            patch("app.ingest.fetch_via_jina", new=AsyncMock(return_value=long_jina_text)),
            patch("app.main.get_llm_provider", return_value=fake_provider),
            patch("app.cover_builder.generate_sketch_bytes", new=AsyncMock(return_value=None)),
            patch("app.mailer.smtplib.SMTP", return_value=mock_smtp_cm),
        ):
            resp = client.post(
                "/send",
                headers={"X-API-Key": base_settings.api_key},
                data={"url": "https://example.com/cloud-run"},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "sent"
        assert body["title"] == "Cloud Run Deep Dive"
        assert body["author"] == "Cloud Architect"
        assert body["category"] == "GUIDE"
        assert body["cover_embedded"] is True
        assert body["extraction_method"] == "jina_reader"
        assert body["kindle_email"] == "hridayc_KDCMPX@kindle.com"

        mock_smtp_instance.send_message.assert_called_once()
        sent_msg = mock_smtp_instance.send_message.call_args.args[0]
        attachments = list(sent_msg.iter_attachments())
        assert len(attachments) == 1
        assert attachments[0].get_filename() == "Cloud Run Deep Dive.epub"
        epub_bytes = attachments[0].get_payload(decode=True)
        assert epub_bytes.startswith(b"PK\x03\x04")
        with zipfile.ZipFile(io.BytesIO(epub_bytes)) as zf:
            assert "EPUB/cover.jpg" in zf.namelist()
    finally:
        app.dependency_overrides.clear()


def test_send_sync_mode_multimodal_image(base_settings: Settings):
    fake_doc = KindleDocument(
        title="Book Page Scan",
        author="Unknown",
        category="NOTES",
        markdown_body="Transcribed book page text.",
    )
    fake_provider = MagicMock()
    fake_provider.format_for_kindle = AsyncMock(return_value=fake_doc)

    client = _client_with_settings(base_settings)
    try:
        with (
            patch("app.main.get_llm_provider", return_value=fake_provider),
            patch("app.cover_builder.generate_sketch_bytes", new=AsyncMock(return_value=None)),
            patch("app.main.send_epub_to_kindle") as mock_send,
        ):
            resp = client.post(
                "/send",
                headers={"X-API-Key": base_settings.api_key},
                files={"image": ("page.png", b"\x89PNG\r\n\x1a\nfake-image-bytes", "image/png")},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["source_type"] == "image"
        assert data["extraction_method"] == "image_bytes"
        assert data["title"] == "Book Page Scan"
        assert data["cover_embedded"] is True
        mock_send.assert_called_once()
        # Verify the provider received raw image bytes
        ingested_arg = fake_provider.format_for_kindle.await_args.args[0]
        assert ingested_arg.image_bytes == b"\x89PNG\r\n\x1a\nfake-image-bytes"
        assert ingested_arg.image_mime_type == "image/png"
    finally:
        app.dependency_overrides.clear()


def test_send_cover_none_and_invalid_cover_mode(base_settings: Settings):
    fake_doc = KindleDocument(
        title="No Cover Doc",
        author="Author",
        markdown_body="Body text.",
    )
    fake_provider = MagicMock()
    fake_provider.format_for_kindle = AsyncMock(return_value=fake_doc)

    client = _client_with_settings(base_settings)
    try:
        with (
            patch("app.main.get_llm_provider", return_value=fake_provider),
            patch("app.main.send_epub_to_kindle"),
        ):
            resp_none = client.post(
                "/send",
                headers={"X-API-Key": base_settings.api_key},
                data={"text": "Hello", "cover": "none"},
            )
            assert resp_none.status_code == 200
            assert resp_none.json()["cover_embedded"] is False

        resp_invalid = client.post(
            "/send",
            headers={"X-API-Key": base_settings.api_key},
            data={"text": "Hello", "cover": "rainbow"},
        )
        assert resp_invalid.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_send_async_background_mode_returns_202(base_settings: Settings):
    async_settings = base_settings.model_copy(update={"sync_mode": False})
    mock_pipeline = AsyncMock(return_value={"status": "sent"})

    client = _client_with_settings(async_settings)
    try:
        with patch("app.main.run_pipeline", new=mock_pipeline):
            resp = client.post(
                "/send",
                headers={"X-API-Key": async_settings.api_key},
                data={"text": "Send this asynchronously.", "cover": "minimal"},
            )

        assert resp.status_code == 202
        assert resp.json()["status"] == "accepted"
        mock_pipeline.assert_awaited_once()
        assert mock_pipeline.await_args.kwargs["text"] == "Send this asynchronously."
        assert mock_pipeline.await_args.kwargs["cover_mode"] == "minimal"
    finally:
        app.dependency_overrides.clear()


def test_send_unconfigured_server_api_key_returns_500(base_settings: Settings):
    unconfigured = base_settings.model_copy(update={"api_key": ""})
    client = _client_with_settings(unconfigured)
    try:
        resp = client.post(
            "/send",
            headers={"X-API-Key": "anything"},
            data={"text": "hello"},
        )
        assert resp.status_code == 500
    finally:
        app.dependency_overrides.clear()


def test_send_sync_mode_maps_ingestion_error_to_422(base_settings: Settings):
    client = _client_with_settings(base_settings)
    try:
        resp = client.post(
            "/send",
            headers={"X-API-Key": base_settings.api_key},
            data={"url": "not-a-valid-url"},
        )
        assert resp.status_code == 422
    finally:
        app.dependency_overrides.clear()
