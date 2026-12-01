"""Unit tests for content ingestion, Jina Reader, Playwright fallback, and cookie loading."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.config import Settings
from app.ingest import (
    IngestionError,
    detect_image_mime_type,
    ingest_content,
    ingest_image,
    ingest_text,
    ingest_url,
    is_x_url,
    load_cookies,
    looks_like_login_wall_or_blocked,
)


def test_is_x_url():
    assert is_x_url("https://x.com/user/status/123456")
    assert is_x_url("https://twitter.com/user/status/123456")
    assert is_x_url("https://mobile.twitter.com/user/status/123456")
    assert is_x_url("https://www.x.com/i/article/999")
    assert not is_x_url("https://example.com/x.com")
    assert not is_x_url("https://notx.com/article")


def test_looks_like_login_wall_or_blocked():
    assert looks_like_login_wall_or_blocked("")
    assert looks_like_login_wall_or_blocked("Too short")
    assert looks_like_login_wall_or_blocked(
        "Title: Login\nURL Source: https://x.com\n\nPlease log in to X to continue viewing this post." + (" " * 250),
        min_chars=10,
    )
    valid_article = (
        "Title: Deep Dive\nURL Source: https://example.com\n\nMarkdown Content:\n"
        + ("This is a detailed technical paragraph about distributed systems. " * 10)
    )
    assert not looks_like_login_wall_or_blocked(valid_article, min_chars=200)


def test_load_cookies_from_b64_and_normalization(base_settings: Settings):
    raw_cookies = [
        {
            "name": "auth_token",
            "value": "secret-token",
            "domain": ".x.com",
            "path": "/",
            "sameSite": "no_restriction",
            "expirationDate": 1999999999,
            "secure": True,
            "httpOnly": True,
            "storeId": "0",
        }
    ]
    encoded = base64.b64encode(json.dumps(raw_cookies).encode("utf-8")).decode("ascii")
    settings = base_settings.model_copy(update={"x_cookies_b64": encoded})

    loaded = load_cookies(settings)
    assert len(loaded) == 1
    assert loaded[0]["name"] == "auth_token"
    assert loaded[0]["sameSite"] == "None"
    assert loaded[0]["expires"] == 1999999999.0
    assert "storeId" not in loaded[0]


def test_load_cookies_from_file_storage_state(tmp_path: Path, base_settings: Settings):
    cookie_file = tmp_path / "cookies.json"
    storage_state = {
        "cookies": [
            {
                "name": "ct0",
                "value": "csrf-val",
                "domain": ".x.com",
                "path": "/",
                "sameSite": "Lax",
            }
        ],
        "origins": [],
    }
    cookie_file.write_text(json.dumps(storage_state), encoding="utf-8")
    settings = base_settings.model_copy(update={"x_cookies_path": str(cookie_file)})

    loaded = load_cookies(settings)
    assert len(loaded) == 1
    assert loaded[0]["name"] == "ct0"
    assert loaded[0]["value"] == "csrf-val"


def test_detect_image_mime_type():
    png_bytes = b"\x89PNG\r\n\x1a\nfake"
    jpg_bytes = b"\xff\xd8\xfffake"
    assert detect_image_mime_type(png_bytes) == "image/png"
    assert detect_image_mime_type(jpg_bytes) == "image/jpeg"
    assert detect_image_mime_type(b"other", content_type="image/webp; charset=utf-8") == "image/webp"
    assert detect_image_mime_type(b"other", filename="photo.png") == "image/png"


def test_ingest_text_and_image_validation():
    text_item = ingest_text("  Hello Kindle world!  ", title_hint="Greeting")
    assert text_item.source_type == "text"
    assert text_item.text == "Hello Kindle world!"
    assert text_item.title_hint == "Greeting"

    with pytest.raises(IngestionError):
        ingest_text("   ")

    img_item = ingest_image(b"\x89PNG\r\n\x1a\n123", filename="shot.png")
    assert img_item.source_type == "image"
    assert img_item.image_mime_type == "image/png"
    assert img_item.extraction_method == "image_bytes"

    with pytest.raises(IngestionError):
        ingest_image(b"")


async def test_ingest_url_uses_jina_when_healthy(base_settings: Settings):
    long_markdown = "# Great Article\n\n" + ("Informative content about compilers. " * 20)
    with (
        patch("app.ingest.fetch_via_jina", new=AsyncMock(return_value=long_markdown)) as mock_jina,
        patch("app.ingest.fetch_with_playwright", new=AsyncMock()) as mock_pw,
    ):
        result = await ingest_url("https://example.com/article", base_settings)

    assert result.extraction_method == "jina_reader"
    assert result.source_url == "https://example.com/article"
    assert "Great Article" in (result.text or "")
    mock_jina.assert_awaited_once()
    mock_pw.assert_not_awaited()


async def test_ingest_url_falls_back_to_playwright_on_jina_failure(base_settings: Settings):
    with (
        patch(
            "app.ingest.fetch_via_jina",
            new=AsyncMock(side_effect=httpx.ConnectError("Jina down")),
        ),
        patch(
            "app.ingest.fetch_with_playwright",
            new=AsyncMock(return_value=("Full rendered article content from Playwright.", "Rendered Title")),
        ) as mock_pw,
    ):
        result = await ingest_url("https://example.com/article", base_settings)

    assert result.extraction_method == "playwright"
    assert result.title_hint == "Rendered Title"
    assert "Playwright" in (result.text or "")
    mock_pw.assert_awaited_once()


async def test_ingest_url_falls_back_to_playwright_on_short_or_login_wall(base_settings: Settings):
    short_blocked = "Please sign in to continue reading this page."
    with (
        patch("app.ingest.fetch_via_jina", new=AsyncMock(return_value=short_blocked)),
        patch(
            "app.ingest.fetch_with_playwright",
            new=AsyncMock(return_value=("Unlocked content via browser cookies.", "Unlocked")),
        ) as mock_pw,
    ):
        result = await ingest_url("https://example.com/paywall", base_settings)

    assert result.extraction_method == "playwright"
    assert result.text == "Unlocked content via browser cookies."
    mock_pw.assert_awaited_once()


async def test_ingest_x_url_uses_fxtwitter_first(base_settings: Settings):
    with (
        patch("app.ingest.fetch_via_jina", new=AsyncMock()) as mock_jina,
        patch(
            "app.ingest.fetch_via_fxtwitter",
            new=AsyncMock(return_value=("Author: Test (@test)\n\nFull X Article body", "X Article Title")),
        ) as mock_fx,
        patch("app.ingest.fetch_with_playwright", new=AsyncMock()) as mock_pw,
    ):
        result = await ingest_url("https://x.com/someone/status/1234567890", base_settings)

    assert result.extraction_method == "fxtwitter"
    assert result.title_hint == "X Article Title"
    assert "Full X Article body" in (result.text or "")
    mock_jina.assert_not_awaited()
    mock_fx.assert_awaited_once()
    mock_pw.assert_not_awaited()


async def test_ingest_x_url_falls_back_to_playwright_when_fxtwitter_fails(base_settings: Settings):
    with (
        patch("app.ingest.fetch_via_jina", new=AsyncMock()) as mock_jina,
        patch(
            "app.ingest.fetch_via_fxtwitter",
            new=AsyncMock(side_effect=httpx.ConnectError("fxtwitter down")),
        ) as mock_fx,
        patch(
            "app.ingest.fetch_with_playwright",
            new=AsyncMock(return_value=("--- Post 1 ---\nThread text", "Author on X")),
        ) as mock_pw,
    ):
        result = await ingest_url("https://x.com/someone/status/1234567890", base_settings)

    assert result.extraction_method == "playwright"
    assert "Thread text" in (result.text or "")
    mock_jina.assert_not_awaited()
    mock_fx.assert_awaited_once()
    mock_pw.assert_awaited_once()


async def test_ingest_content_requires_at_least_one_input(base_settings: Settings):
    with pytest.raises(IngestionError):
        await ingest_content(base_settings)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/health",
        "http://localhost:8080/admin",
        "http://10.0.0.1/internal",
        "http://192.168.1.1/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://foo.local/secret",
    ],
)
def test_validate_url_blocks_ssrf_targets(bad_url: str):
    """validate_url rejects internal/private/metadata SSRF hosts and IP literals."""
    from app.ingest import validate_url

    with pytest.raises(IngestionError):
        validate_url(bad_url)
