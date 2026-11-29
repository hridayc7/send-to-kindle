"""Shared pytest fixtures for send-to-kindle tests."""

from __future__ import annotations

import pytest

from app.archive import reset_archive_store_cache
from app.config import Settings, get_settings


@pytest.fixture
def base_settings() -> Settings:
    """Return an isolated Settings object suitable for unit & API tests."""
    return Settings(
        api_key="test-secret-key",
        sync_mode=True,
        llm_provider="google-genai",
        gemini_api_key="fake-gemini-key",
        gemini_model="gemini-3.5-flash-lite",
        openai_api_key="fake-openai-key",
        openai_model="gpt-4o-mini",
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="sender@example.com",
        smtp_password="app-password",
        sender_email="sender@example.com",
        kindle_email="hridayc_KDCMPX@kindle.com",
        x_cookies_path="/nonexistent/cookies.json",
        x_cookies_b64="",
        archive_backend="memory",
    )


@pytest.fixture(autouse=True)
def clear_settings_cache():
    """Ensure cached settings and archive store do not leak between tests."""
    get_settings.cache_clear()
    reset_archive_store_cache()
    yield
    get_settings.cache_clear()
    reset_archive_store_cache()
