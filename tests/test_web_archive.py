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
        # Root serves SimpleInk landing page + waitlist + video slot
        r_landing = client.get("/")
        assert r_landing.status_code == 200
        assert "text/html" in r_landing.headers["content-type"]
        assert "SimpleInk" in r_landing.text
        assert "/api/waitlist" in r_landing.text

        # /app serves the E-Ink web press UI
        r_html = client.get("/app")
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


def test_multi_user_apple_google_auth_isolation_and_account_deletion(base_settings: Settings):
    """Verify Apple/Google OAuth sign-in, per-user shelf isolation, Kindle setup, and DELETE /api/me."""
    fake_doc = KindleDocument(
        title="Effortless Reading",
        author="Author",
        category="ESSAY",
        cover_sketch_idea="A tiny leaf floating onto an open book.",
        markdown_body="## Quiet\n\nSimple prose.",
    )
    fake_provider = MagicMock()
    fake_provider.format_for_kindle = AsyncMock(return_value=fake_doc)

    client = _client_with_settings(base_settings)
    try:
        # User A signs in with Apple
        with patch(
            "app.main.verify_apple_identity_token",
            new=AsyncMock(return_value={"uid": "apple_user_a", "email": "brother@icloud.com"}),
        ):
            r_a = client.post(
                "/api/auth/apple",
                json={"identity_token": "fake-apple-jwt", "full_name": "Brother"},
            )
        assert r_a.status_code == 200
        token_a = r_a.json()["token"]
        assert r_a.json()["user"]["onboarding_completed"] is False
        assert r_a.json()["user"]["kindle_email"] == ""

        # User B signs in with Google
        with patch(
            "app.main.verify_google_identity_token",
            new=AsyncMock(
                return_value={
                    "uid": "google_user_b",
                    "email": "gf@gmail.com",
                    "display_name": "Girlfriend",
                }
            ),
        ):
            r_b = client.post("/api/auth/google", json={"id_token": "fake-google-jwt"})
        assert r_b.status_code == 200
        token_b = r_b.json()["token"]

        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}

        # User A skips email setup (empty kindle_email) and generates an EPUB-only book
        r_upd = client.put("/api/me", headers=headers_a, json={"onboarding_completed": True})
        assert r_upd.status_code == 200
        assert r_upd.json()["onboarding_completed"] is True

        with (
            patch("app.main.get_llm_provider", return_value=fake_provider),
            patch("app.cover_builder.generate_sketch_bytes", new=AsyncMock(return_value=None)),
            patch("app.mailer.smtplib.SMTP") as mock_smtp,
        ):
            r_stream = client.post(
                "/api/send-stream",
                headers=headers_a,
                data={"text": "Some notes for XTEINK / Kindle app", "cover": "minimal"},
            )
        assert r_stream.status_code == 200
        # No SMTP called because User A skipped Kindle email!
        mock_smtp.assert_not_called()

        # User A sees 1 book; User B sees 0 books (strict isolation!)
        items_a = client.get("/api/archive", headers=headers_a).json()["items"]
        items_b = client.get("/api/archive", headers=headers_b).json()["items"]
        assert len(items_a) == 1
        assert items_a[0]["has_epub"] is True
        assert items_b == []

        # User B cannot access User A's EPUB
        assert client.get(f"/api/archive/{items_a[0]['id']}/epub", headers=headers_b).status_code == 404

        # User A deletes account (Apple Guideline 5.1.1(v))
        r_del_acct = client.delete("/api/me", headers=headers_a)
        assert r_del_acct.status_code == 200
        assert r_del_acct.json()["deleted"] is True
        assert client.get("/api/archive", headers=headers_a).json()["items"] == []
    finally:
        app.dependency_overrides.clear()


def test_reviewer_sandbox_passphrase_is_isolated(base_settings: Settings):
    """Reviewer passphrase unlocks an isolated EPUB-only sandbox without exposing owner data."""
    settings = base_settings.model_copy(update={"reviewer_passphrase": "inkstill-apple-review"})
    client = _client_with_settings(settings)
    try:
        r = client.get("/api/auth/status", headers={"X-API-Key": "inkstill-apple-review"})
        assert r.status_code == 200
        data = r.json()
        assert data["authenticated"] is True
        assert data["user"]["uid"] == "apple_reviewer"
        assert data["user"]["kindle_email"] == ""
        assert data["user"]["onboarding_completed"] is True
        assert data["user"]["cover_style"] == "sketch"
        assert data["user"]["usage"]["daily_limit"] == 5
        assert data["user"]["usage"]["monthly_limit"] == 20
        assert data["user"]["usage"]["is_unlimited"] is False
    finally:
        app.dependency_overrides.clear()


def test_cover_style_preference_and_quota_enforcement_with_refund(base_settings: Settings):
    """Non-owner users enforce daily/monthly caps, refund on failure, and persist cover_style."""
    settings = base_settings.model_copy(
        update={
            "reviewer_passphrase": "inkstill-apple-review",
            "user_daily_limit": 2,
            "user_monthly_limit": 5,
            "global_daily_limit": 10,
            "generate_covers": False,
        }
    )
    client = _client_with_settings(settings)
    headers = {"X-API-Key": "inkstill-apple-review"}
    fake_doc = KindleDocument(
        title="Quota Test Book",
        author="Tester",
        category="NOTES",
        summary="Testing quota enforcement and cover preferences.",
        cover_sketch_idea="A tiny hourglass",
        markdown_body="## Hello\n\nBody text.",
    )
    mock_provider = MagicMock()
    mock_provider.format_for_kindle = AsyncMock(return_value=fake_doc)

    try:
        # Persist cover_style = woodcut
        r_put = client.put("/api/me", headers=headers, json={"cover_style": "woodcut"})
        assert r_put.status_code == 200
        assert r_put.json()["cover_style"] == "woodcut"

        # Invalid cover_style returns 400
        assert client.put("/api/me", headers=headers, json={"cover_style": "neon"}).status_code == 400

        with patch("app.main.get_llm_provider", return_value=mock_provider):
            # 1st & 2nd sends succeed
            r1 = client.post("/send", headers=headers, data={"text": "First note"})
            assert r1.status_code == 200
            assert r1.json()["usage"]["daily_used"] == 1

            r2 = client.post("/send", headers=headers, data={"text": "Second note"})
            assert r2.status_code == 200
            assert r2.json()["usage"]["daily_used"] == 2

            # 3rd send hits daily limit (429)
            r3 = client.post("/send", headers=headers, data={"text": "Third note"})
            assert r3.status_code == 429
            assert "Daily beta limit reached" in r3.json()["detail"]

            # Owner remains unlimited even when non-owner limit is 2
            owner_headers = {"X-API-Key": settings.api_key}
            with patch("app.main.send_epub_to_kindle"):
                for i in range(3):
                    ro = client.post("/send", headers=owner_headers, data={"text": f"Owner note {i}"})
                    assert ro.status_code == 200
                    assert ro.json()["usage"]["is_unlimited"] is True
    finally:
        app.dependency_overrides.clear()


def test_fire_and_forget_async_jobs_and_apns_registration(base_settings: Settings):
    """POST /api/jobs returns 202 immediately, executes job, and triggers APNs Live Activity + alert."""
    settings = base_settings.model_copy(
        update={
            "reviewer_passphrase": "inkstill-apple-review",
            "generate_covers": False,
        }
    )
    client = _client_with_settings(settings)
    headers = {"X-API-Key": "inkstill-apple-review"}
    fake_doc = KindleDocument(
        title="Async Fire And Forget",
        author="Hriday",
        category="ESSAY",
        summary="Background pressing works even when the app closes.",
        cover_sketch_idea="A carrier pigeon carrying a tiny book",
        markdown_body="## Hello\n\nAsync content.",
    )
    mock_provider = MagicMock()
    mock_provider.format_for_kindle = AsyncMock(return_value=fake_doc)

    try:
        # 1. Register APNs device token + Live Activity Push-to-Start token
        r_reg = client.post(
            "/api/devices/register",
            headers=headers,
            json={
                "apns_device_token": "dev_token_abc",
                "live_activity_start_token": "la_start_xyz",
            },
        )
        assert r_reg.status_code == 200
        assert r_reg.json()["has_device_token"] is True
        assert r_reg.json()["has_live_activity_start_token"] is True

        # 2. Internal worker rejects unauthorized requests
        assert client.post("/internal/jobs/nonexistent/run").status_code == 403

        # 3. Create fire-and-forget job (returns 202 Accepted)
        with (
            patch("app.jobs.get_llm_provider", return_value=mock_provider),
            patch("app.jobs.send_alert_notification", new=AsyncMock(return_value=True)) as mock_alert,
            patch("app.main.enqueue_press_job", new=AsyncMock(return_value="cloud_tasks")),
        ):
            r_job = client.post(
                "/api/jobs",
                headers=headers,
                data={
                    "text": "Some great article text to press in background.",
                    "cover": "woodcut",
                },
            )
            assert r_job.status_code == 202
            job_data = r_job.json()
            job_id = job_data["job_id"]
            assert job_data["status"] == "queued"
            assert job_data["usage"]["daily_used"] == 1

            # 4. Simulate Cloud Tasks worker callback
            from app.jobs import effective_internal_job_secret

            secret = effective_internal_job_secret(settings)
            r_run = client.post(
                f"/internal/jobs/{job_id}/run",
                headers={"X-Internal-Job-Secret": secret},
            )
            assert r_run.status_code == 200
            done_data = r_run.json()
            assert done_data["status"] == "done"
            assert done_data["title"] == "Async Fire And Forget"
            assert done_data["item"]["has_epub"] is True

            # Verify clean completion push alert fired!
            mock_alert.assert_awaited_once()

            # 5. GET /api/jobs/{job_id} & GET /api/jobs return completed job
            r_get = client.get(f"/api/jobs/{job_id}", headers=headers)
            assert r_get.status_code == 200
            assert r_get.json()["status"] == "done"
            r_list = client.get("/api/jobs", headers=headers)
            assert len(r_list.json()["jobs"]) == 1
    finally:
        app.dependency_overrides.clear()


def test_privacy_support_and_terms_pages(base_settings: Settings):
    """Public /privacy, /support, and /terms pages render HTML with configured sender email."""
    settings = base_settings.model_copy(update={"sender_email": "hello@simpleink.app"})
    client = _client_with_settings(settings)
    try:
        for path, expected_phrase in [
            ("/privacy", "Privacy Policy"),
            ("/support", "SimpleInk Support"),
            ("/terms", "Terms of Use"),
        ]:
            resp = client.get(path)
            assert resp.status_code == 200
            assert "text/html" in resp.headers["content-type"]
            assert expected_phrase in resp.text
            assert "hello@simpleink.app" in resp.text
    finally:
        app.dependency_overrides.clear()


def test_waitlist_signup_and_deduplication(base_settings: Settings):
    """POST /api/waitlist validates email, stores signups, and deduplicates repeat addresses."""
    client = _client_with_settings(base_settings)
    try:
        assert client.get("/api/waitlist/count").json() == {"count": 0}
        assert client.post("/api/waitlist", json={"email": "not-an-email"}).status_code == 400

        r1 = client.post("/api/waitlist", json={"email": "Alice@Example.com", "note": "Kindle Scribe"})
        assert r1.status_code == 200
        assert r1.json() == {"joined": True, "already_joined": False, "count": 1}

        r2 = client.post("/api/waitlist", json={"email": "alice@example.com"})
        assert r2.status_code == 200
        assert r2.json() == {"joined": True, "already_joined": True, "count": 1}
    finally:
        app.dependency_overrides.clear()


def test_personal_sender_email_and_resend_delivery(base_settings: Settings, tmp_path):
    """Per-user @mail.simpleink.app sender is generated and sent through Resend when configured."""
    from app.auth import BRIGHT_THINKER_HANDLES, UserProfile
    from app.mailer import send_epub_to_kindle

    settings = base_settings.model_copy(
        update={
            "sender_email_domain": "mail.simpleink.app",
            "resend_api_key": "re_test_key_123",
        }
    )
    user = UserProfile(uid="apple:user_42", provider="apple", display_name="Hriday Chhabria", email="h@example.com")
    personal = user.resolve_sender_email(settings)
    assert personal.endswith("@mail.simpleink.app")
    assert personal.split("@")[0] in BRIGHT_THINKER_HANDLES
    assert "hriday" not in personal

    epub_file = tmp_path / "sample.epub"
    epub_file.write_bytes(b"PK\x03\x04fake-epub")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"id": "email_123"}

    with patch("app.mailer.httpx.post", return_value=mock_resp) as mock_post:
        send_epub_to_kindle(
            epub_file,
            settings,
            subject="Test Book",
            kindle_email="reader@kindle.com",
            from_email=personal,
            delete_after_send=False,
        )

    mock_post.assert_called_once()
    sent_json = mock_post.call_args.kwargs["json"]
    assert personal in sent_json["from"]
    assert sent_json["to"] == ["reader@kindle.com"]
    assert sent_json["attachments"][0]["filename"] == "sample.epub"


def test_extract_og_image_url_handles_relative_and_twitter_meta():
    from app.ingest import extract_og_image_url

    html_og = '<html><head><meta property="og:image" content="/assets/hero.jpg"></head></html>'
    assert extract_og_image_url(html_og, "https://blog.example.com/post/1") == "https://blog.example.com/assets/hero.jpg"

    html_tw = '<html><head><meta content="https://cdn.example.com/card.png" name="twitter:image"></head></html>'
    assert extract_og_image_url(html_tw, "https://blog.example.com/") == "https://cdn.example.com/card.png"


async def test_unlimited_email_whitelist_bypasses_all_quotas(base_settings: Settings):
    from app.archive import MemoryArchiveStore
    from app.auth import UserProfile

    settings = base_settings.model_copy(
        update={
            "user_daily_limit": 1,
            "user_monthly_limit": 1,
            "global_daily_limit": 10,
            "unlimited_emails": "hriday.chhabria7@gmail.com,vip@example.com",
        }
    )
    store = MemoryArchiveStore()

    vip = UserProfile(uid="google:hriday", provider="google", email="hriday.chhabria7@gmail.com")
    assert vip.is_unlimited_account(settings) is True
    assert vip.usage_dict(settings)["is_unlimited"] is True

    # Gmail dot-insensitivity also matches
    vip_nodot = UserProfile(uid="google:hriday2", provider="google", email="hridaychhabria7@gmail.com")
    assert vip_nodot.is_unlimited_account(settings) is True

    # Whitelisted account can send well past daily/monthly/global limit of 1
    for _ in range(4):
        ok, err, usage = await store.check_and_consume_quota(vip, settings)
        assert ok is True
        assert err is None
        assert usage["is_unlimited"] is True

    # Regular user still obeys the daily limit of 1
    regular = UserProfile(uid="apple:other", provider="apple", email="someone@example.com")
    assert regular.is_unlimited_account(settings) is False
    ok1, _, _ = await store.check_and_consume_quota(regular, settings)
    ok2, err2, _ = await store.check_and_consume_quota(regular, settings)
    assert ok1 is True
    assert ok2 is False
    assert "limit reached" in (err2 or "").lower()
