"""Tests for the E-Ink web app UI, cookie auth, SSE streaming send, and archive API."""

from __future__ import annotations

import io
import json
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings, get_settings
from app.llm import KindleDocument
from app.main import app


def _client_with_settings(settings: Settings) -> TestClient:
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_web_ui_serves_html_and_static_assets(base_settings: Settings):
    client = _client_with_settings(base_settings)
    try:
        r_html = client.get("/")
        assert r_html.status_code == 200
        assert "text/html" in r_html.headers["content-type"]
        assert "Send to Kindle" in r_html.text

        r_css = client.get("/static/styles.css")
        assert r_css.status_code == 200
        assert "--paper" in r_css.text

        r_js = client.get("/static/app.js")
        assert r_js.status_code == 200
        assert "/api/send-stream" in r_js.text
    finally:
        app.dependency_overrides.clear()


def test_cookie_auth_login_status_and_logout(base_settings: Settings):
    client = _client_with_settings(base_settings)
    try:
        # Initially unauthenticated
        r0 = client.get("/api/auth/status")
        assert r0.status_code == 200
        assert r0.json()["authenticated"] is False
        assert "kindle_email" not in r0.json()

        # Archive is protected
        assert client.get("/api/archive").status_code == 401

        # Wrong passphrase rejected
        r_bad = client.post("/api/auth/login", json={"api_key": "wrong"})
        assert r_bad.status_code == 401

        # Correct passphrase sets HttpOnly cookie
        r_ok = client.post("/api/auth/login", json={"api_key": base_settings.api_key})
        assert r_ok.status_code == 200
        assert r_ok.json()["authenticated"] is True
        assert r_ok.json()["kindle_email"] == base_settings.kindle_email

        # Status & archive now succeed via session cookie (no X-API-Key header needed)
        r1 = client.get("/api/auth/status")
        assert r1.json()["authenticated"] is True
        assert r1.json()["kindle_email"] == base_settings.kindle_email

        r_arch = client.get("/api/archive")
        assert r_arch.status_code == 200
        assert r_arch.json() == {"items": []}

        # Logout clears cookie
        r_out = client.post("/api/auth/logout")
        assert r_out.status_code == 200
        assert client.get("/api/auth/status").json()["authenticated"] is False
        assert client.get("/api/archive").status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_send_stream_emits_stages_cover_and_persists_archive(base_settings: Settings):
    fake_doc = KindleDocument(
        title="How to think clearly",
        author="Ada Lovelace",
        category="ESSAY",
        cover_sketch_idea="A stick figure polishing a magnifying glass while standing on a stack of notebooks.",
        markdown_body="## Clarity\n\n" + ("Thoughtful prose. " * 220),
    )
    fake_provider = MagicMock()
    fake_provider.format_for_kindle = AsyncMock(return_value=fake_doc)

    mock_smtp_instance = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    client = _client_with_settings(base_settings)
    try:
        # Unlock via cookie
        assert client.post("/api/auth/login", json={"api_key": base_settings.api_key}).status_code == 200

        with (
            patch("app.main.get_llm_provider", return_value=fake_provider),
            patch("app.cover_builder.generate_sketch_bytes", new=AsyncMock(return_value=None)),
            patch("app.mailer.smtplib.SMTP", return_value=mock_smtp_cm),
        ):
            resp = client.post(
                "/api/send-stream",
                data={"text": "Some thoughtful essay notes to send.", "cover": "minimal"},
            )

        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]

        # Parse SSE frames
        events: list[tuple[str, dict]] = []
        for frame in resp.text.strip().split("\n\n"):
            ev_name = ""
            ev_data = ""
            for line in frame.splitlines():
                if line.startswith("event:"):
                    ev_name = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    ev_data = line.split(":", 1)[1].strip()
            if ev_name and ev_data:
                events.append((ev_name, json.loads(ev_data)))

        names = [e[0] for e in events]
        assert "stage" in names
        assert "metadata" in names
        assert "cover" in names
        assert names[-1] == "done"

        meta_event = next(d for n, d in events if n == "metadata")
        assert meta_event["title"] == "How to Think Clearly"
        assert meta_event["author"] == "Ada Lovelace"
        assert meta_event["category"] == "ESSAY"

        cover_event = next(d for n, d in events if n == "cover")
        assert cover_event["cover_embedded"] is True
        assert cover_event["cover_data_url"].startswith("data:image/jpeg;base64,")

        done_event = events[-1][1]
        assert done_event["status"] == "sent"
        item_id = done_event["item"]["id"]

        # Verify archive listing & cover endpoint
        r_list = client.get("/api/archive")
        assert r_list.status_code == 200
        items = r_list.json()["items"]
        assert len(items) == 1
        assert items[0]["id"] == item_id
        assert items[0]["title"] == "How to Think Clearly"
        assert items[0]["has_cover"] is True
        assert items[0]["has_epub"] is True
        assert items[0]["epub_url"] == f"/api/archive/{item_id}/epub"

        r_cov = client.get(f"/api/archive/{item_id}/cover")
        assert r_cov.status_code == 200
        assert r_cov.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(r_cov.content)) as img:
            assert img.width == 600
            assert img.height == 800

        # Verify EPUB download endpoint
        r_epub = client.get(f"/api/archive/{item_id}/epub")
        assert r_epub.status_code == 200
        assert r_epub.headers["content-type"] == "application/epub+zip"
        assert r_epub.content.startswith(b"PK\x03\x04")
        assert "How to Think Clearly.epub" in r_epub.headers["content-disposition"]

        # Delete from archive (also cleans up EPUB)
        r_del = client.delete(f"/api/archive/{item_id}")
        assert r_del.status_code == 200
        assert r_del.json()["deleted"] is True
        assert client.get("/api/archive").json()["items"] == []
        assert client.get(f"/api/archive/{item_id}/epub").status_code == 404
        assert client.delete(f"/api/archive/{item_id}").status_code == 404
    finally:
        app.dependency_overrides.clear()
