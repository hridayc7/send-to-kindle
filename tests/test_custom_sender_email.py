"""Comprehensive tests for per-user custom sender emails, multi-provider mail routing, and bounce webhooks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.archive import get_archive_store
from app.auth import (
    BRIGHT_THINKER_HANDLES,
    UserProfile,
    generate_personal_sender_email,
    validate_sender_handle,
)
from app.config import Settings, get_settings
from app.llm import KindleDocument
from app.mailer import (
    MailerError,
    active_mail_provider,
    extract_email_address,
    format_sender_header,
    send_epub_to_kindle,
)
from app.main import BOUNCE_DELIVERY_WARNING, app


def _client_with_settings(settings: Settings) -> TestClient:
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def _svix_headers(raw_body: bytes, secret: str, *, msg_id: str = "msg_test_1", ts: int | None = None) -> dict[str, str]:
    timestamp = str(int(time.time()) if ts is None else ts)
    if secret.startswith("whsec_"):
        key_bytes = base64.b64decode(secret[6:])
    else:
        key_bytes = secret.encode("utf-8")
    signed = f"{msg_id}.{timestamp}.".encode("utf-8") + raw_body
    sig = base64.b64encode(hmac.new(key_bytes, signed, hashlib.sha256).digest()).decode("ascii")
    return {
        "svix-id": msg_id,
        "svix-timestamp": timestamp,
        "svix-signature": f"v1,{sig}",
        "Content-Type": "application/json",
    }


# ---------------------------------------------------------------------------
# 1. Unique Per-User Sender Email Generation & Immediate Persistence
# ---------------------------------------------------------------------------


def test_every_auth_provider_gets_unique_persisted_personal_sender_email(base_settings: Settings):
    """Apple, Google, Owner, and Reviewer users each get a unique persisted personal_sender_email immediately."""
    settings = base_settings.model_copy(
        update={
            "sender_email_domain": "mail.simpleink.app",
            "reviewer_passphrase": "review-secret",
        }
    )
    client = _client_with_settings(settings)
    try:
        # 1. Owner login
        r_owner = client.post("/api/auth/login", json={"api_key": settings.api_key})
        assert r_owner.status_code == 200
        owner_user = r_owner.json()["user"]
        assert owner_user["sender_domain_configured"] is True
        assert owner_user["personal_sender_email"].endswith("@mail.simpleink.app")
        assert owner_user["sender_email"] == owner_user["personal_sender_email"]
        assert owner_user["sender_delivery_warning"] == ""

        # 2. Reviewer login
        r_rev = client.post("/api/auth/login", json={"api_key": "review-secret"})
        assert r_rev.status_code == 200
        rev_user = r_rev.json()["user"]
        assert rev_user["sender_domain_configured"] is True
        assert rev_user["personal_sender_email"].endswith("@mail.simpleink.app")
        assert rev_user["sender_email"] == rev_user["personal_sender_email"]

        # 3. Two Apple users with the exact same display name still get distinct bright-thinker addresses
        with patch(
            "app.main.verify_apple_identity_token",
            new=AsyncMock(return_value={"uid": "apple_u1", "email": "hriday@icloud.com"}),
        ):
            r_a1 = client.post("/api/auth/apple", json={"identity_token": "t1", "full_name": "Hriday"})
        assert r_a1.status_code == 200
        a1_user = r_a1.json()["user"]
        assert a1_user["personal_sender_email"].endswith("@mail.simpleink.app")
        assert "hriday" not in a1_user["personal_sender_email"]
        assert a1_user["personal_sender_email"].split("@")[0] in BRIGHT_THINKER_HANDLES

        with patch(
            "app.main.verify_apple_identity_token",
            new=AsyncMock(return_value={"uid": "apple_u2", "email": "hriday@icloud.com"}),
        ):
            r_a2 = client.post("/api/auth/apple", json={"identity_token": "t2", "full_name": "Hriday"})
        assert r_a2.status_code == 200
        a2_user = r_a2.json()["user"]
        assert a2_user["personal_sender_email"].endswith("@mail.simpleink.app")
        assert "hriday" not in a2_user["personal_sender_email"]
        assert a2_user["personal_sender_email"].split("@")[0] in BRIGHT_THINKER_HANDLES

        # 4. Google user
        with patch(
            "app.main.verify_google_identity_token",
            new=AsyncMock(
                return_value={
                    "uid": "google_u1",
                    "email": "ada@gmail.com",
                    "display_name": "Ada Lovelace",
                }
            ),
        ):
            r_g = client.post("/api/auth/google", json={"id_token": "g1"})
        assert r_g.status_code == 200
        g_user = r_g.json()["user"]
        assert g_user["personal_sender_email"].endswith("@mail.simpleink.app")
        assert g_user["personal_sender_email"].split("@")[0] in BRIGHT_THINKER_HANDLES
        assert g_user["sender_domain_configured"] is True

        # All 5 addresses must be strictly distinct
        all_addrs = {
            owner_user["personal_sender_email"],
            rev_user["personal_sender_email"],
            a1_user["personal_sender_email"],
            a2_user["personal_sender_email"],
            g_user["personal_sender_email"],
        }
        assert len(all_addrs) == 5

        # Verify GET /api/me returns the same persisted address for Google user
        r_me = client.get("/api/me", headers={"Authorization": f"Bearer {r_g.json()['token']}"})
        assert r_me.status_code == 200
        assert r_me.json()["personal_sender_email"] == g_user["personal_sender_email"]
        assert r_me.json()["sender_domain_configured"] is True
        assert r_me.json()["sender_delivery_warning"] == ""
    finally:
        app.dependency_overrides.clear()


async def test_collision_safe_personal_sender_generation_avoids_taken_address(base_settings: Settings):
    """If User A already claimed User B's deterministic attempt-0 address, User B automatically gets attempt-1."""
    settings = base_settings.model_copy(update={"sender_email_domain": "mail.simpleink.app"})
    store = get_archive_store(settings)

    # Pre-compute what User B's attempt-0 address would be, and assign it to User A first
    b_attempt0 = generate_personal_sender_email(
        "apple_user_b",
        display_name="Alex",
        email="alex@example.com",
        domain="mail.simpleink.app",
        attempt=0,
    )
    user_a = UserProfile(
        uid="apple_user_a",
        provider="apple",
        display_name="Other",
        personal_sender_email=b_attempt0,
    )
    await store.save_user_profile(user_a)

    client = _client_with_settings(settings)
    try:
        with patch(
            "app.main.verify_apple_identity_token",
            new=AsyncMock(return_value={"uid": "apple_user_b", "email": "alex@example.com"}),
        ):
            r_b = client.post("/api/auth/apple", json={"identity_token": "tb", "full_name": "Alex"})
        assert r_b.status_code == 200
        assigned_b = r_b.json()["user"]["personal_sender_email"]
        assert assigned_b != b_attempt0
        assert assigned_b.endswith("@mail.simpleink.app")
        assert assigned_b.split("@")[0] in BRIGHT_THINKER_HANDLES
    finally:
        app.dependency_overrides.clear()


def test_bright_thinker_pool_and_overflow_tiers():
    """All thinker handles are valid, collision fallback picks bare thinkers first, then adjective-thinker, then hex."""
    assert len(BRIGHT_THINKER_HANDLES) >= 100
    assert len(set(BRIGHT_THINKER_HANDLES)) == len(BRIGHT_THINKER_HANDLES)
    for h in BRIGHT_THINKER_HANDLES:
        assert validate_sender_handle(h) == h

    bare = {
        generate_personal_sender_email("uid_test", domain="mail.simpleink.app", attempt=i).split("@")[0]
        for i in range(8)
    }
    assert len(bare) == 8
    assert all(h in BRIGHT_THINKER_HANDLES for h in bare)

    adj_handle = generate_personal_sender_email("uid_test", domain="mail.simpleink.app", attempt=8).split("@")[0]
    assert "-" in adj_handle
    assert validate_sender_handle(adj_handle) == adj_handle

    hex_handle = generate_personal_sender_email("uid_test", domain="mail.simpleink.app", attempt=24).split("@")[0]
    assert "-" in hex_handle
    assert validate_sender_handle(hex_handle) == hex_handle


def test_public_profile_when_sender_domain_not_configured(base_settings: Settings):
    """When SENDER_EMAIL_DOMAIN is empty, sender_domain_configured is False and shared fallback is returned."""
    client = _client_with_settings(base_settings)
    try:
        r_me = client.get("/api/me", headers={"X-API-Key": base_settings.api_key})
        assert r_me.status_code == 200
        data = r_me.json()
        assert data["sender_domain_configured"] is False
        assert data["personal_sender_email"] == ""
        assert data["sender_email"] == base_settings.effective_sender_email
        assert data["sender_delivery_warning"] == ""
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 2. Custom sender_handle Validation, Updates, and 409 Conflict Check
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("hriday", "hriday"),
        ("Hriday-Reads", "hriday-reads"),
        ("a-b", "a-b"),
        ("reader-2026", "reader-2026"),
        ("a" * 24, "a" * 24),
    ],
)
def test_validate_sender_handle_accepts_valid_handles(raw: str, expected: str):
    assert validate_sender_handle(raw) == expected


@pytest.mark.parametrize(
    "bad_handle",
    [
        "",
        "ab",  # too short (< 3)
        "a" * 25,  # too long (> 24)
        "-hriday",  # leading hyphen
        "hriday-",  # trailing hyphen
        "hriday--reads",  # consecutive hyphens
        "hriday_reads",  # underscore not allowed
        "hriday.reads",  # dot not allowed
        "hriday@mail.simpleink.app",  # @ not allowed
        "postmaster",  # reserved
        "abuse",  # reserved
        "noreply",  # reserved
    ],
)
def test_validate_sender_handle_rejects_invalid_handles(bad_handle: str):
    with pytest.raises(ValueError):
        validate_sender_handle(bad_handle)


def test_custom_sender_handle_update_validation_and_409_conflict(base_settings: Settings):
    """PUT /api/me validates sender_handle, persists custom handle, allows self-update, and returns 409 if taken."""
    settings = base_settings.model_copy(update={"sender_email_domain": "mail.simpleink.app"})
    client = _client_with_settings(settings)
    try:
        # Sign in User A and User B
        with patch(
            "app.main.verify_apple_identity_token",
            new=AsyncMock(return_value={"uid": "apple_alpha", "email": "alpha@example.com"}),
        ):
            tok_a = client.post("/api/auth/apple", json={"identity_token": "ta"}).json()["token"]
        with patch(
            "app.main.verify_apple_identity_token",
            new=AsyncMock(return_value={"uid": "apple_beta", "email": "beta@example.com"}),
        ):
            tok_b = client.post("/api/auth/apple", json={"identity_token": "tb"}).json()["token"]

        headers_a = {"Authorization": f"Bearer {tok_a}"}
        headers_b = {"Authorization": f"Bearer {tok_b}"}

        # Invalid handles return 400
        assert client.put("/api/me", headers=headers_a, json={"sender_handle": "ab"}).status_code == 400
        assert client.put("/api/me", headers=headers_a, json={"sender_handle": "-bad"}).status_code == 400
        assert client.put("/api/me", headers=headers_a, json={"sender_handle": "bad_char"}).status_code == 400
        assert client.put("/api/me", headers=headers_a, json={"sender_handle": "postmaster"}).status_code == 400

        # User A claims "Hriday-Press" -> normalized to hriday-press@mail.simpleink.app
        r_a = client.put("/api/me", headers=headers_a, json={"sender_handle": "Hriday-Press"})
        assert r_a.status_code == 200
        assert r_a.json()["personal_sender_email"] == "hriday-press@mail.simpleink.app"
        assert r_a.json()["sender_email"] == "hriday-press@mail.simpleink.app"

        # User A re-submitting their own handle succeeds (idempotent)
        r_a_same = client.put("/api/me", headers=headers_a, json={"sender_handle": "hriday-press"})
        assert r_a_same.status_code == 200
        assert r_a_same.json()["personal_sender_email"] == "hriday-press@mail.simpleink.app"

        # User B trying to claim "hriday-press" gets 409 Conflict!
        r_b_conflict = client.put("/api/me", headers=headers_b, json={"sender_handle": "hriday-press"})
        assert r_b_conflict.status_code == 409
        assert "already taken" in r_b_conflict.json()["detail"].lower()

        # User B can claim a free handle
        r_b_ok = client.put("/api/me", headers=headers_b, json={"sender_handle": "beta-reader"})
        assert r_b_ok.status_code == 200
        assert r_b_ok.json()["personal_sender_email"] == "beta-reader@mail.simpleink.app"
    finally:
        app.dependency_overrides.clear()


def test_custom_sender_handle_rejected_when_domain_unconfigured(base_settings: Settings):
    client = _client_with_settings(base_settings)
    try:
        resp = client.put(
            "/api/me",
            headers={"X-API-Key": base_settings.api_key},
            json={"sender_handle": "hriday"},
        )
        assert resp.status_code == 400
        assert "SENDER_EMAIL_DOMAIN" in resp.json()["detail"]
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 3. Multi-Provider Mailer Routing: Resend -> AWS SES SMTP -> Gmail SMTP
# ---------------------------------------------------------------------------


def test_mailer_helper_functions(base_settings: Settings):
    assert extract_email_address("SimpleInk <hriday-4f2a@mail.simpleink.app>") == "hriday-4f2a@mail.simpleink.app"
    assert extract_email_address("hriday-4f2a@mail.simpleink.app") == "hriday-4f2a@mail.simpleink.app"
    assert format_sender_header("SimpleInk <a@b.com>") == "SimpleInk <a@b.com>"
    assert format_sender_header("a@b.com") == "SimpleInk <a@b.com>"

    assert active_mail_provider(base_settings) == "smtp"
    assert active_mail_provider(base_settings.model_copy(update={"ses_smtp_host": "email-smtp.us-west-2.amazonaws.com"})) == "ses"
    assert active_mail_provider(
        base_settings.model_copy(
            update={
                "resend_api_key": "re_123",
                "ses_smtp_host": "email-smtp.us-west-2.amazonaws.com",
            }
        )
    ) == "resend"


def test_mailer_routes_to_resend_with_display_name_and_reply_to(base_settings: Settings, tmp_path: Path):
    epub_file = tmp_path / "book.epub"
    epub_file.write_bytes(b"PK\x03\x04resend-epub")

    settings = base_settings.model_copy(
        update={
            "resend_api_key": "re_live_123",
            "sender_email_domain": "mail.simpleink.app",
            "support_email": "support@simpleink.app",
            "ses_smtp_host": "email-smtp.us-west-2.amazonaws.com",
        }
    )

    mock_resp = MagicMock()
    mock_resp.status_code = 200

    with (
        patch("app.mailer.httpx.post", return_value=mock_resp) as mock_post,
        patch("app.mailer.smtplib.SMTP") as mock_smtp,
    ):
        send_epub_to_kindle(
            epub_file,
            settings,
            subject="Resend Essay",
            kindle_email="reader@kindle.com",
            from_email="hriday-4f2a@mail.simpleink.app",
        )

    mock_post.assert_called_once()
    mock_smtp.assert_not_called()
    sent_json = mock_post.call_args.kwargs["json"]
    assert sent_json["from"] == "SimpleInk <hriday-4f2a@mail.simpleink.app>"
    assert sent_json["reply_to"] == "support@simpleink.app"
    assert sent_json["to"] == ["reader@kindle.com"]
    assert sent_json["subject"] == "Resend Essay"
    assert not epub_file.exists()


def test_mailer_routes_to_aws_ses_smtp_with_per_user_from_and_reply_to(base_settings: Settings, tmp_path: Path):
    epub_file = tmp_path / "ses_book.epub"
    epub_file.write_bytes(b"PK\x03\x04ses-epub")

    settings = base_settings.model_copy(
        update={
            "resend_api_key": "",
            "sender_email_domain": "mail.simpleink.app",
            "ses_smtp_host": "email-smtp.us-west-2.amazonaws.com",
            "ses_smtp_port": 2587,
            "ses_smtp_username": "AKIA_SES_USER",
            "ses_smtp_password": "ses-secret-password",
            "support_email": "help@simpleink.app",
        }
    )

    mock_smtp_instance = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    with (
        patch("app.mailer.smtplib.SMTP", return_value=mock_smtp_cm) as mock_smtp_cls,
        patch("app.mailer.httpx.post") as mock_post,
    ):
        send_epub_to_kindle(
            epub_file,
            settings,
            subject="SES Essay",
            kindle_email="reader@kindle.com",
            from_email="alice-9b1c@mail.simpleink.app",
        )

    mock_post.assert_not_called()
    mock_smtp_cls.assert_called_once_with(
        "email-smtp.us-west-2.amazonaws.com",
        2587,
        timeout=settings.http_timeout_seconds,
    )
    mock_smtp_instance.starttls.assert_called_once()
    mock_smtp_instance.login.assert_called_once_with("AKIA_SES_USER", "ses-secret-password")
    mock_smtp_instance.send_message.assert_called_once()

    sent_msg = mock_smtp_instance.send_message.call_args.args[0]
    assert sent_msg["From"] == "SimpleInk <alice-9b1c@mail.simpleink.app>"
    assert sent_msg["Reply-To"] == "help@simpleink.app"
    assert sent_msg["To"] == "reader@kindle.com"
    assert mock_smtp_instance.send_message.call_args.kwargs["from_addr"] == "alice-9b1c@mail.simpleink.app"
    assert not epub_file.exists()


def test_mailer_ses_missing_credentials_raises_and_cleans_up(base_settings: Settings, tmp_path: Path):
    epub_file = tmp_path / "broken_ses.epub"
    epub_file.write_bytes(b"PK\x03\x04")
    settings = base_settings.model_copy(
        update={
            "resend_api_key": "",
            "ses_smtp_host": "email-smtp.us-west-2.amazonaws.com",
            "ses_smtp_username": "",
            "ses_smtp_password": "",
        }
    )

    with pytest.raises(MailerError, match="SES_SMTP_USERNAME and SES_SMTP_PASSWORD"):
        send_epub_to_kindle(epub_file, settings, from_email="u@mail.simpleink.app")
    assert not epub_file.exists()


def test_mailer_falls_back_to_gmail_smtp_when_resend_and_ses_unset(base_settings: Settings, tmp_path: Path):
    epub_file = tmp_path / "fallback.epub"
    epub_file.write_bytes(b"PK\x03\x04fallback")
    settings = base_settings.model_copy(
        update={
            "resend_api_key": "",
            "ses_smtp_host": "",
            "support_email": "hello@simpleink.app",
        }
    )

    mock_smtp_instance = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    with patch("app.mailer.smtplib.SMTP", return_value=mock_smtp_cm) as mock_smtp_cls:
        send_epub_to_kindle(epub_file, settings, subject="Fallback Book")

    mock_smtp_cls.assert_called_once_with(
        "smtp.example.com",
        587,
        timeout=settings.http_timeout_seconds,
    )
    sent_msg = mock_smtp_instance.send_message.call_args.args[0]
    assert sent_msg["From"] == "SimpleInk <sender@example.com>"
    assert sent_msg["Reply-To"] == "hello@simpleink.app"
    assert not epub_file.exists()


# ---------------------------------------------------------------------------
# 4. Resend Bounce Webhook, Signature Verification, and Warning Clearing
# ---------------------------------------------------------------------------


def test_resend_bounce_webhook_flags_warning_and_clears_on_kindle_update_and_delivery(base_settings: Settings):
    """Bounce/complaint webhook sets sender_delivery_warning; updating kindle_email or successful send clears it."""
    wh_secret = "whsec_" + base64.b64encode(b"super-secret-svix-key-bytes").decode("ascii")
    settings = base_settings.model_copy(
        update={
            "sender_email_domain": "mail.simpleink.app",
            "resend_webhook_secret": wh_secret,
            "generate_covers": False,
        }
    )
    client = _client_with_settings(settings)
    try:
        # 1. User signs in and sets Kindle email
        with patch(
            "app.main.verify_apple_identity_token",
            new=AsyncMock(return_value={"uid": "apple_bouncer", "email": "reader@icloud.com"}),
        ):
            r_auth = client.post("/api/auth/apple", json={"identity_token": "tb", "full_name": "Hriday"})
        token = r_auth.json()["token"]
        personal_sender = r_auth.json()["user"]["personal_sender_email"]
        headers = {"Authorization": f"Bearer {token}"}

        client.put("/api/me", headers=headers, json={"kindle_email": "hriday@kindle.com"})

        # 2. Unsigned or invalid webhook request is rejected with 401
        bounce_payload = {
            "type": "email.bounced",
            "data": {
                "from": f"SimpleInk <{personal_sender}>",
                "to": ["hriday@kindle.com"],
                "subject": "Test",
            },
        }
        raw_bounce = json.dumps(bounce_payload).encode("utf-8")

        assert client.post("/api/webhooks/resend", content=raw_bounce).status_code == 401
        assert (
            client.post(
                "/api/webhooks/resend",
                content=raw_bounce,
                headers={"X-Webhook-Secret": "wrong"},
            ).status_code
            == 401
        )
        # Tampered body fails Svix verification
        bad_svix = _svix_headers(b'{"tampered":true}', wh_secret)
        assert client.post("/api/webhooks/resend", content=raw_bounce, headers=bad_svix).status_code == 401
        # Expired timestamp fails Svix verification
        old_svix = _svix_headers(raw_bounce, wh_secret, ts=int(time.time()) - 1000)
        assert client.post("/api/webhooks/resend", content=raw_bounce, headers=old_svix).status_code == 401

        # 3. Valid Svix-signed bounce webhook flags sender_delivery_warning
        good_svix = _svix_headers(raw_bounce, wh_secret)
        r_wh = client.post("/api/webhooks/resend", content=raw_bounce, headers=good_svix)
        assert r_wh.status_code == 200
        assert r_wh.json()["handled"] is True
        assert r_wh.json()["uid"] == "apple_bouncer"

        r_me = client.get("/api/me", headers=headers)
        assert r_me.json()["sender_delivery_warning"] == BOUNCE_DELIVERY_WARNING
        assert "Approved List" in r_me.json()["sender_delivery_warning"]

        # 4. Updating kindle_email via PUT /api/me clears sender_delivery_warning
        r_upd = client.put("/api/me", headers=headers, json={"kindle_email": "hriday_new@kindle.com"})
        assert r_upd.status_code == 200
        assert r_upd.json()["sender_delivery_warning"] == ""

        # 5. email.complained via X-Webhook-Secret fallback also flags warning
        complained_payload = json.dumps(
            {
                "type": "email.complained",
                "data": {"from": personal_sender, "to": ["hriday_new@kindle.com"]},
            }
        ).encode("utf-8")
        r_comp = client.post(
            "/api/webhooks/resend",
            content=complained_payload,
            headers={"X-Webhook-Secret": wh_secret, "Content-Type": "application/json"},
        )
        assert r_comp.status_code == 200
        assert r_comp.json()["handled"] is True
        assert client.get("/api/me", headers=headers).json()["sender_delivery_warning"] == BOUNCE_DELIVERY_WARNING

        # 6. Subsequent successful delivery clears sender_delivery_warning
        fake_doc = KindleDocument(
            title="Clear Warning Essay",
            author="Tester",
            category="ESSAY",
            markdown_body="Hello Kindle.",
        )
        fake_provider = MagicMock()
        fake_provider.format_for_kindle = AsyncMock(return_value=fake_doc)

        with (
            patch("app.main.get_llm_provider", return_value=fake_provider),
            patch("app.main.send_epub_to_kindle") as mock_send,
        ):
            r_send = client.post("/send", headers=headers, data={"text": "Fresh essay text."})
        assert r_send.status_code == 200
        mock_send.assert_called_once()
        assert mock_send.call_args.kwargs["from_email"] == personal_sender
        assert client.get("/api/me", headers=headers).json()["sender_delivery_warning"] == ""

        # 7. Flag again and verify email.delivered webhook also clears warning
        r_comp2 = client.post(
            "/api/webhooks/resend",
            content=complained_payload,
            headers={"X-Webhook-Secret": wh_secret, "Content-Type": "application/json"},
        )
        assert r_comp2.status_code == 200
        assert client.get("/api/me", headers=headers).json()["sender_delivery_warning"] == BOUNCE_DELIVERY_WARNING

        delivered_payload = json.dumps(
            {
                "type": "email.delivered",
                "data": {"from": f"SimpleInk <{personal_sender}>"},
            }
        ).encode("utf-8")
        r_deliv = client.post(
            "/api/webhooks/resend",
            content=delivered_payload,
            headers=_svix_headers(delivered_payload, wh_secret, msg_id="msg_deliv_1"),
        )
        assert r_deliv.status_code == 200
        assert r_deliv.json()["handled"] is True
        assert client.get("/api/me", headers=headers).json()["sender_delivery_warning"] == ""
    finally:
        app.dependency_overrides.clear()


def test_resend_webhook_works_without_secret_and_handles_unknown_events(base_settings: Settings):
    """When RESEND_WEBHOOK_SECRET is unset, webhook accepts requests and ignores unknown users/events gracefully."""
    settings = base_settings.model_copy(
        update={
            "sender_email_domain": "mail.simpleink.app",
            "resend_webhook_secret": "",
        }
    )
    client = _client_with_settings(settings)
    try:
        # Unknown user returns 200 handled=False
        r_unknown = client.post(
            "/api/webhooks/resend",
            json={"type": "email.bounced", "data": {"from": "nobody@mail.simpleink.app"}},
        )
        assert r_unknown.status_code == 200
        assert r_unknown.json()["handled"] is False

        # Non-bounce event returns 200 handled=False
        r_open = client.post(
            "/api/webhooks/resend",
            json={"type": "email.opened", "data": {"from": "nobody@mail.simpleink.app"}},
        )
        assert r_open.status_code == 200
        assert r_open.json()["handled"] is False

        # Malformed JSON returns 400
        r_bad = client.post("/api/webhooks/resend", content=b"not-json")
        assert r_bad.status_code == 400
    finally:
        app.dependency_overrides.clear()
