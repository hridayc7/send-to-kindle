"""FastAPI entrypoint for SimpleInk (send-to-kindle) service, landing page, and E-Ink web app."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import (
    BackgroundTasks,
    Cookie,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.archive import (
    OWNER_UID,
    ArchiveItem,
    ArchiveStore,
    PressJob,
    create_archive_item,
    get_archive_store,
    make_cover_thumbnail_b64,
)
from app.auth import (
    VALID_USER_COVER_STYLES,
    AuthError,
    UserProfile,
    generate_personal_sender_email,
    issue_session_jwt,
    make_owner_profile,
    now_utc_iso,
    validate_sender_handle,
    verify_apple_identity_token,
    verify_google_identity_token,
    verify_session_jwt,
)
from app.config import Settings, get_settings
from app.cover_builder import (
    detect_source_badge,
    estimate_read_minutes,
    generate_cover,
    normalize_cover_mode,
)
from app.epub_builder import build_epub, format_book_title
from app.ingest import IngestionError, ingest_content, validate_url
from app.jobs import (
    effective_internal_job_secret,
    enqueue_press_job,
    execute_press_job,
)
from app.legal_pages import (
    render_landing_html,
    render_privacy_html,
    render_support_html,
    render_terms_html,
)
from app.llm import LLMError, get_llm_provider
from app.mailer import (
    MailerError,
    cleanup_temp_epub,
    extract_email_address,
    send_epub_to_kindle,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
SESSION_COOKIE_NAME = "stk_session"
SESSION_COOKIE_MAX_AGE = 60 * 60 * 24 * 90  # 90 days

app = FastAPI(
    title="SimpleInk",
    version="2.0.0",
    description=(
        "Convert URLs, X/Twitter threads, raw text, or images into Kindle-friendly "
        "EPUBs with black-and-white editorial covers and deliver them to Kindle or E-Ink readers."
    ),
)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


REVIEWER_UID = "apple_reviewer"
BOUNCE_DELIVERY_WARNING = (
    "Amazon rejected our last email — make sure your personal sender email is added "
    "to Amazon's Approved List."
)
_WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS = 300


def _make_reviewer_profile(settings: Settings) -> UserProfile:
    """Isolated EPUB-only sandbox profile for Apple App Store / TestFlight reviewers."""
    return UserProfile(
        uid=REVIEWER_UID,
        provider="reviewer",
        email="reviewer@simpleink.app",
        display_name="App Reviewer",
        kindle_email="",
        onboarding_completed=True,
        created_at="",
    )


async def _assign_collision_safe_sender(
    profile: UserProfile,
    settings: Settings,
    store: ArchiveStore,
) -> str:
    """Assign a deterministic, collision-safe personal_sender_email when SENDER_EMAIL_DOMAIN is configured."""
    domain = (settings.sender_email_domain or "").strip().lower().lstrip("@")
    if not domain:
        return settings.effective_sender_email

    existing_personal = (profile.personal_sender_email or "").strip().lower()
    if existing_personal and existing_personal.endswith(f"@{domain}"):
        profile.personal_sender_email = existing_personal
        return existing_personal

    for attempt in range(25):
        candidate = generate_personal_sender_email(
            profile.uid,
            display_name=profile.display_name,
            email=profile.email,
            domain=domain,
            attempt=attempt,
        )
        owner = await store.get_user_by_personal_sender_email(candidate)
        if owner is None or owner.uid == profile.uid:
            profile.personal_sender_email = candidate
            return candidate

    fallback_candidate = f"reader-{uuid.uuid4().hex[:8]}@{domain}"
    profile.personal_sender_email = fallback_candidate
    return fallback_candidate


async def _resolve_user_sender(
    profile: UserProfile,
    settings: Settings,
    *,
    persist_if_missing: bool = False,
) -> str:
    """Resolve (and persist if newly generated or missing) the user's personalized sender email."""
    store = get_archive_store(settings)
    before = (profile.personal_sender_email or "").strip().lower()
    sender = await _assign_collision_safe_sender(profile, settings, store)
    changed = bool(profile.personal_sender_email and profile.personal_sender_email != before)
    should_persist = changed
    if not should_persist and persist_if_missing and profile.personal_sender_email:
        try:
            should_persist = (await store.get_user_profile(profile.uid)) is None
        except Exception:
            should_persist = False
    if should_persist:
        try:
            await store.save_user_profile(profile)
        except Exception as exc:
            logger.debug("Could not persist generated personal_sender_email: %s", exc)
    return sender


async def _clear_sender_delivery_warning(
    settings: Settings,
    user_id: str,
    profile: UserProfile | None = None,
) -> None:
    """Clear any stored bounce warning once a subsequent delivery succeeds."""
    if profile is not None and profile.sender_delivery_warning:
        profile.sender_delivery_warning = ""
    try:
        store = get_archive_store(settings)
        stored = await store.get_user_profile(user_id)
        if stored is not None and stored.sender_delivery_warning:
            stored.sender_delivery_warning = ""
            await store.save_user_profile(stored)
    except Exception as exc:
        logger.debug("Could not clear sender_delivery_warning for %s: %s", user_id, exc)


def _verify_resend_webhook_signature(
    raw_body: bytes,
    headers: Any,
    secret: str,
) -> bool:
    """Verify Resend/Svix webhook signature (v1 HMAC-SHA256) or optional X-Webhook-Secret header."""
    clean_secret = (secret or "").strip()
    if not clean_secret:
        return True

    svix_id = (headers.get("svix-id") or "").strip()
    svix_ts = (headers.get("svix-timestamp") or "").strip()
    svix_sig = (headers.get("svix-signature") or "").strip()

    if svix_id and svix_ts and svix_sig:
        try:
            ts_int = int(svix_ts)
        except ValueError:
            return False
        if abs(time.time() - ts_int) > _WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS:
            return False

        if clean_secret.startswith("whsec_"):
            try:
                key_bytes = base64.b64decode(clean_secret[6:])
            except Exception:
                return False
        else:
            key_bytes = clean_secret.encode("utf-8")

        signed_payload = f"{svix_id}.{svix_ts}.".encode("utf-8") + raw_body
        expected = base64.b64encode(
            hmac.new(key_bytes, signed_payload, hashlib.sha256).digest()
        ).decode("ascii")

        for part in svix_sig.split():
            if "," not in part:
                continue
            version, sig_value = part.split(",", 1)
            if version.strip() == "v1" and hmac.compare_digest(sig_value.strip(), expected):
                return True
        return False

    shared_header = (headers.get("x-webhook-secret") or "").strip()
    if shared_header:
        return hmac.compare_digest(shared_header, clean_secret)

    return False


def _make_legacy_session_token(api_key: str) -> str:
    """Derive legacy deterministic HMAC cookie value from API_KEY for owner web sessions."""
    return hmac.new(
        api_key.encode("utf-8"),
        b"send-to-kindle-web-session-v1",
        hashlib.sha256,
    ).hexdigest()


async def _resolve_user_from_credentials(
    settings: Settings,
    *,
    authorization: str | None = None,
    x_api_key: str | None = None,
    session_cookie: str | None = None,
) -> UserProfile | None:
    """Resolve authenticated UserProfile from Bearer JWT, X-API-Key, or session cookie."""
    store = get_archive_store(settings)

    # 1. Bearer JWT (InkStill iOS / macOS / Share Extension)
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            try:
                claims = verify_session_jwt(token, settings)
                uid = str(claims["sub"])
                if uid == OWNER_UID:
                    saved = await store.get_user_profile(OWNER_UID)
                    return saved or make_owner_profile(settings)
                saved = await store.get_user_profile(uid)
                if saved is not None:
                    return saved
                return UserProfile(
                    uid=uid,
                    provider=str(claims.get("provider") or "apple"),
                    created_at=now_utc_iso(),
                )
            except AuthError:
                return None

    # 2. Legacy X-API-Key header (curl, iOS Shortcut, owner, or isolated Apple Reviewer sandbox)
    if x_api_key and settings.api_key and hmac.compare_digest(x_api_key, settings.api_key):
        saved = await store.get_user_profile(OWNER_UID)
        return saved or make_owner_profile(settings)
    if (
        x_api_key
        and settings.reviewer_passphrase
        and hmac.compare_digest(x_api_key, settings.reviewer_passphrase)
    ):
        saved = await store.get_user_profile(REVIEWER_UID)
        return saved or _make_reviewer_profile(settings)

    # 3. HttpOnly session cookie (web app)
    if session_cookie and settings.api_key:
        expected_legacy = _make_legacy_session_token(settings.api_key)
        if hmac.compare_digest(session_cookie, expected_legacy):
            saved = await store.get_user_profile(OWNER_UID)
            return saved or make_owner_profile(settings)
        try:
            claims = verify_session_jwt(session_cookie, settings)
            uid = str(claims["sub"])
            saved = await store.get_user_profile(uid)
            if saved is not None:
                return saved
            if uid == OWNER_UID:
                return make_owner_profile(settings)
            return UserProfile(uid=uid, provider=str(claims.get("provider") or "apple"))
        except AuthError:
            return None

    return None


async def get_current_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    stk_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    settings: Settings = Depends(get_settings),
) -> UserProfile:
    """FastAPI dependency requiring valid Bearer JWT, X-API-Key, or session cookie."""
    if not settings.api_key and not settings.jwt_secret:
        logger.error("Server API_KEY is not configured.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server API_KEY is not configured.",
        )

    user = await _resolve_user_from_credentials(
        settings,
        authorization=authorization,
        x_api_key=x_api_key,
        session_cookie=stk_session,
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing authentication credentials.",
        )
    return user


def _sse_event(event_name: str, payload: dict[str, Any]) -> str:
    """Format a Server-Sent Event frame."""
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def _persist_archive_safe(
    settings: Settings,
    item: ArchiveItem,
    epub_bytes: bytes | None = None,
    *,
    user_id: str = OWNER_UID,
) -> ArchiveItem:
    """Save an ArchiveItem and optional EPUB bytes without ever failing delivery."""
    try:
        store = get_archive_store(settings)
        return await store.save_item(item, epub_bytes=epub_bytes, user_id=user_id)
    except Exception as exc:
        logger.warning("Failed to persist item %s to archive: %s", item.id, exc)
        return item


async def run_pipeline(
    settings: Settings,
    *,
    url: str | None = None,
    text: str | None = None,
    image_bytes: bytes | None = None,
    image_content_type: str | None = None,
    image_filename: str | None = None,
    title_hint: str | None = None,
    kindle_email: str | None = None,
    cover_mode: str | None = None,
    user_id: str = OWNER_UID,
    allow_epub_only: bool = False,
    from_email: str | None = None,
) -> dict[str, Any]:
    """Execute the full ingest -> LLM -> cover -> EPUB -> email -> archive pipeline."""
    ingested = await ingest_content(
        settings,
        url=url,
        text=text,
        image_bytes=image_bytes,
        image_content_type=image_content_type,
        image_filename=image_filename,
        title_hint=title_hint,
    )

    provider = get_llm_provider(settings)
    doc = await provider.format_for_kindle(ingested)
    doc = doc.model_copy(update={"title": format_book_title(doc.title)})

    cover_bytes = await generate_cover(
        doc,
        settings,
        source_url=ingested.source_url,
        source_type=ingested.source_type,
        cover_mode=cover_mode,
        reference_image_bytes=ingested.reference_image_bytes,
        reference_image_mime=ingested.reference_image_mime,
    )

    epub_path: Path | None = None
    epub_bytes: bytes | None = None
    epub_filename: str | None = None
    target_email = (
        kindle_email.strip()
        if kindle_email is not None
        else (settings.kindle_email.strip() if user_id == OWNER_UID else "")
    )
    should_email = bool(target_email) or not allow_epub_only
    delivered_via_email = False

    try:
        epub_path = await asyncio.to_thread(
            build_epub,
            doc,
            source_url=ingested.source_url,
            cover_bytes=cover_bytes,
        )
        epub_bytes = await asyncio.to_thread(epub_path.read_bytes)
        epub_filename = epub_path.name
        if should_email and target_email:
            await asyncio.to_thread(
                send_epub_to_kindle,
                epub_path,
                settings,
                subject=doc.title,
                kindle_email=target_email,
                from_email=from_email,
                delete_after_send=True,
            )
            epub_path = None
            delivered_via_email = True
            await _clear_sender_delivery_warning(settings, user_id)
        else:
            cleanup_temp_epub(epub_path)
            epub_path = None
    except Exception:
        if epub_path is not None:
            cleanup_temp_epub(epub_path)
        raise

    badge = detect_source_badge(source_url=ingested.source_url, source_type=ingested.source_type)
    read_minutes = estimate_read_minutes(doc.markdown_body)
    archive_item = create_archive_item(
        title=doc.title,
        author=doc.author,
        category=doc.category,
        read_minutes=read_minutes,
        source_url=ingested.source_url,
        source_type=ingested.source_type,
        domain_label=badge.domain_label,
        badge_label=badge.badge_label,
        extraction_method=ingested.extraction_method,
        cover_embedded=cover_bytes is not None,
        cover_sketch_idea=doc.cover_sketch_idea,
        kindle_email=target_email if delivered_via_email else "",
        cover_bytes=cover_bytes,
        epub_filename=epub_filename,
        user_id=user_id,
        summary=doc.summary,
    )
    archive_item = await _persist_archive_safe(
        settings, archive_item, epub_bytes=epub_bytes, user_id=user_id
    )

    return {
        "status": "sent" if delivered_via_email else "ready",
        "id": archive_item.id,
        "title": doc.title,
        "author": doc.author,
        "category": doc.category,
        "read_minutes": read_minutes,
        "cover_embedded": cover_bytes is not None,
        "has_epub": archive_item.has_epub,
        "epub_url": f"/api/archive/{archive_item.id}/epub" if archive_item.has_epub else None,
        "source_type": ingested.source_type,
        "extraction_method": ingested.extraction_method,
        "kindle_email": target_email,
    }


async def _run_pipeline_background(
    settings: Settings,
    *,
    url: str | None = None,
    text: str | None = None,
    image_bytes: bytes | None = None,
    image_content_type: str | None = None,
    image_filename: str | None = None,
    title_hint: str | None = None,
    kindle_email: str | None = None,
    cover_mode: str | None = None,
    user_id: str = OWNER_UID,
    from_email: str | None = None,
) -> None:
    """Wrapper for BackgroundTasks execution that logs outcomes without crashing worker."""
    try:
        result = await run_pipeline(
            settings,
            url=url,
            text=text,
            image_bytes=image_bytes,
            image_content_type=image_content_type,
            image_filename=image_filename,
            title_hint=title_hint,
            kindle_email=kindle_email,
            cover_mode=cover_mode,
            user_id=user_id,
            from_email=from_email,
        )
        logger.info("Background send completed: %s", result)
    except Exception:
        logger.exception("Background send-to-kindle job failed.")


# ---------------------------------------------------------------------------
# Web App Entrypoint & Auth Endpoints
# ---------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
async def landing_page(settings: Settings = Depends(get_settings)) -> HTMLResponse:
    """Serve the SimpleInk marketing landing page with waitlist & demo video slot."""
    store = get_archive_store(settings)
    waitlist_count = await store.count_waitlist_entries()
    contact = settings.effective_sender_email or "hello@simpleink.app"
    return HTMLResponse(
        content=render_landing_html(
            contact_email=contact,
            waitlist_count=waitlist_count,
            testflight_url=settings.testflight_public_url,
        ),
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/app", include_in_schema=False)
async def web_app_index() -> Response:
    """Serve the timeless E-Ink web app."""
    index_path = STATIC_DIR / "index.html"
    if not index_path.is_file():
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": "Web UI not found."},
        )
    return FileResponse(
        str(index_path),
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/privacy", include_in_schema=False)
async def privacy_policy_page(settings: Settings = Depends(get_settings)) -> HTMLResponse:
    """Public Privacy Policy page (required for App Store Connect)."""
    contact = settings.effective_sender_email or "hello@simpleink.app"
    return HTMLResponse(content=render_privacy_html(contact))


@app.get("/support", include_in_schema=False)
async def support_page(settings: Settings = Depends(get_settings)) -> HTMLResponse:
    """Public Support & Kindle Setup page (required for App Store Connect)."""
    contact = settings.effective_sender_email or "hello@simpleink.app"
    return HTMLResponse(content=render_support_html(contact))


@app.get("/terms", include_in_schema=False)
async def terms_page(settings: Settings = Depends(get_settings)) -> HTMLResponse:
    """Public Terms of Use page."""
    contact = settings.effective_sender_email or "hello@simpleink.app"
    return HTMLResponse(content=render_terms_html(contact))


class WaitlistRequest(BaseModel):
    email: str
    note: str = ""


@app.post("/api/waitlist", tags=["waitlist"])
async def join_waitlist(
    body: WaitlistRequest,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Add an email address to the SimpleInk developer beta waitlist."""
    email = body.email.strip().lower()
    if not email or "@" not in email or "." not in email.split("@")[-1] or len(email) > 160:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid email address.",
        )
    store = get_archive_store(settings)
    count, created = await store.add_waitlist_entry(email, note=body.note.strip())
    return {
        "joined": True,
        "already_joined": not created,
        "count": count,
    }


@app.get("/api/waitlist/count", tags=["waitlist"])
async def get_waitlist_count(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Return total waitlist signups."""
    store = get_archive_store(settings)
    count = await store.count_waitlist_entries()
    return {"count": count}


class LoginRequest(BaseModel):
    api_key: str


class AppleAuthRequest(BaseModel):
    identity_token: str
    full_name: str | None = None
    email: str | None = None


class GoogleAuthRequest(BaseModel):
    id_token: str


class UpdateProfileRequest(BaseModel):
    kindle_email: str | None = None
    display_name: str | None = None
    onboarding_completed: bool | None = None
    cover_style: str | None = None
    sender_handle: str | None = None


class RegisterDeviceRequest(BaseModel):
    apns_device_token: str | None = None
    live_activity_start_token: str | None = None


class AttachActivityTokenRequest(BaseModel):
    live_activity_token: str


def _is_https_request(request: Request) -> bool:
    return (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )


@app.get("/api/auth/status", tags=["web"])
async def auth_status(
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    stk_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return whether the current client is authenticated, plus user profile if so."""
    user = await _resolve_user_from_credentials(
        settings,
        authorization=authorization,
        x_api_key=x_api_key,
        session_cookie=stk_session,
    )
    payload: dict[str, Any] = {
        "authenticated": user is not None,
        "generate_covers": settings.generate_covers,
    }
    if user is not None:
        sender = await _resolve_user_sender(user, settings, persist_if_missing=True)
        payload["kindle_email"] = user.kindle_email
        payload["sender_email"] = sender
        payload["onboarding_completed"] = user.onboarding_completed
        payload["cover_style"] = user.cover_style
        payload["usage"] = user.usage_dict(settings)
        payload["user"] = user.to_public_dict(sender_email=sender, settings=settings)
    return payload


@app.post("/api/auth/login", tags=["web"])
async def auth_login(
    body: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Validate owner API_KEY passphrase and set an HttpOnly session cookie + JWT."""
    if not settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server API_KEY is not configured.",
        )
    candidate = body.api_key.strip()
    is_owner = bool(candidate and hmac.compare_digest(candidate, settings.api_key))
    is_reviewer = bool(
        candidate
        and settings.reviewer_passphrase
        and hmac.compare_digest(candidate, settings.reviewer_passphrase)
    )
    if not (is_owner or is_reviewer):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect passphrase.",
        )

    store = get_archive_store(settings)
    if is_reviewer:
        existing = await store.get_user_profile(REVIEWER_UID)
        if existing is None:
            profile = _make_reviewer_profile(settings)
            profile.created_at = profile.created_at or now_utc_iso()
            sender = await _assign_collision_safe_sender(profile, settings, store)
            await store.save_user_profile(profile)
        else:
            profile = existing
            sender = await _resolve_user_sender(profile, settings, persist_if_missing=True)
        session_jwt = issue_session_jwt(profile, settings)
        cookie_val = session_jwt
    else:
        existing = await store.get_user_profile(OWNER_UID)
        if existing is None:
            profile = make_owner_profile(settings)
            profile.created_at = profile.created_at or now_utc_iso()
            sender = await _assign_collision_safe_sender(profile, settings, store)
            await store.save_user_profile(profile)
        else:
            profile = existing
            sender = await _resolve_user_sender(profile, settings, persist_if_missing=True)
        session_jwt = issue_session_jwt(profile, settings)
        cookie_val = _make_legacy_session_token(settings.api_key)

    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "authenticated": True,
            "token": session_jwt,
            "kindle_email": profile.kindle_email,
            "sender_email": sender,
            "generate_covers": settings.generate_covers,
            "user": profile.to_public_dict(sender_email=sender, settings=settings),
        },
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=cookie_val,
        max_age=SESSION_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return response


@app.post("/api/auth/apple", tags=["auth"])
async def auth_apple(
    body: AppleAuthRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Verify a Sign in with Apple identityToken and issue an InkStill session JWT."""
    try:
        verified = await verify_apple_identity_token(body.identity_token, settings)
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    store = get_archive_store(settings)
    uid = verified["uid"]
    existing = await store.get_user_profile(uid)
    email = verified.get("email") or (body.email or "").strip()
    full_name = (body.full_name or "").strip()

    if existing is None:
        profile = UserProfile(
            uid=uid,
            provider="apple",
            email=email,
            display_name=full_name or (email.split("@")[0] if email else "Reader"),
            kindle_email="",
            onboarding_completed=False,
            created_at=now_utc_iso(),
        )
        sender = await _assign_collision_safe_sender(profile, settings, store)
        await store.save_user_profile(profile)
    else:
        changed = False
        if email and not existing.email:
            existing.email = email
            changed = True
        if full_name and not existing.display_name:
            existing.display_name = full_name
            changed = True
        before_sender = (existing.personal_sender_email or "").strip().lower()
        sender = await _assign_collision_safe_sender(existing, settings, store)
        if existing.personal_sender_email and existing.personal_sender_email != before_sender:
            changed = True
        if changed:
            await store.save_user_profile(existing)
        profile = existing

    token = issue_session_jwt(profile, settings)
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "authenticated": True,
            "token": token,
            "sender_email": sender,
            "user": profile.to_public_dict(sender_email=sender, settings=settings),
        },
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return response


@app.post("/api/auth/google", tags=["auth"])
async def auth_google(
    body: GoogleAuthRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Verify a Google Sign-In OIDC ID token and issue an InkStill session JWT."""
    try:
        verified = await verify_google_identity_token(body.id_token, settings)
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    store = get_archive_store(settings)
    uid = verified["uid"]
    existing = await store.get_user_profile(uid)
    email = verified.get("email", "")
    display_name = verified.get("display_name", "")

    if existing is None:
        profile = UserProfile(
            uid=uid,
            provider="google",
            email=email,
            display_name=display_name or (email.split("@")[0] if email else "Reader"),
            kindle_email="",
            onboarding_completed=False,
            created_at=now_utc_iso(),
        )
        sender = await _assign_collision_safe_sender(profile, settings, store)
        await store.save_user_profile(profile)
    else:
        changed = False
        if email and not existing.email:
            existing.email = email
            changed = True
        if display_name and not existing.display_name:
            existing.display_name = display_name
            changed = True
        before_sender = (existing.personal_sender_email or "").strip().lower()
        sender = await _assign_collision_safe_sender(existing, settings, store)
        if existing.personal_sender_email and existing.personal_sender_email != before_sender:
            changed = True
        if changed:
            await store.save_user_profile(existing)
        profile = existing

    token = issue_session_jwt(profile, settings)
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "authenticated": True,
            "token": token,
            "sender_email": sender,
            "user": profile.to_public_dict(sender_email=sender, settings=settings),
        },
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return response


@app.post("/api/auth/logout", tags=["web"])
async def auth_logout() -> JSONResponse:
    """Clear the web session cookie."""
    response = JSONResponse(status_code=status.HTTP_200_OK, content={"authenticated": False})
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return response


# ---------------------------------------------------------------------------
# User Profile & Account Management Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/me", tags=["account"])
async def get_me(
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return the authenticated user's profile, cover preference, and live quota usage."""
    sender = await _resolve_user_sender(current_user, settings, persist_if_missing=True)
    return current_user.to_public_dict(sender_email=sender, settings=settings)


@app.put("/api/me", tags=["account"])
async def update_me(
    body: UpdateProfileRequest,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Update the authenticated user's @kindle.com address, custom sender handle, cover style, or onboarding state."""
    store = get_archive_store(settings)

    if body.kindle_email is not None:
        cleaned = body.kindle_email.strip()
        if cleaned and ("@" not in cleaned or "." not in cleaned.split("@")[-1]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please enter a valid email address (for example, name@kindle.com).",
            )
        current_user.kindle_email = cleaned
        current_user.sender_delivery_warning = ""

    if body.display_name is not None:
        current_user.display_name = body.display_name.strip()[:80]

    if body.onboarding_completed is not None:
        current_user.onboarding_completed = body.onboarding_completed

    if body.cover_style is not None:
        normalized_style = body.cover_style.strip().lower()
        if normalized_style == "ai":
            normalized_style = "sketch"
        if normalized_style not in VALID_USER_COVER_STYLES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid cover_style. Choose 'sketch', 'woodcut', or 'minimal'.",
            )
        current_user.cover_style = normalized_style

    if body.sender_handle is not None:
        domain = (settings.sender_email_domain or "").strip().lower().lstrip("@")
        if not domain:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Custom sender handles are not available because SENDER_EMAIL_DOMAIN is not configured.",
            )
        try:
            clean_handle = validate_sender_handle(body.sender_handle)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        candidate_email = f"{clean_handle}@{domain}"
        existing_owner = await store.get_user_by_personal_sender_email(candidate_email)
        if existing_owner is not None and existing_owner.uid != current_user.uid:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"The sender address '{candidate_email}' is already taken. Please choose another handle.",
            )
        if candidate_email != current_user.personal_sender_email:
            current_user.personal_sender_email = candidate_email
            current_user.sender_delivery_warning = ""

    sender = await _assign_collision_safe_sender(current_user, settings, store)
    await store.save_user_profile(current_user)
    return current_user.to_public_dict(sender_email=sender, settings=settings)


@app.delete("/api/me", tags=["account"])
async def delete_me(
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Permanently delete the user's InkStill account and private archive (App Store 5.1.1(v))."""
    store = get_archive_store(settings)
    await store.delete_user_account(current_user.uid)
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"deleted": True, "uid": current_user.uid},
    )
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return response


# ---------------------------------------------------------------------------
# System & Per-User Archive Endpoints
# ---------------------------------------------------------------------------


@app.get("/health", tags=["system"])
async def health(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Liveness and configuration health check endpoint."""
    return {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "sync_mode": settings.sync_mode,
        "generate_covers": settings.generate_covers,
    }


@app.get("/api/archive", tags=["archive"])
async def list_archive(
    limit: int = 100,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return newest-first list of sent documents in the current user's archive."""
    safe_limit = max(1, min(limit, 250))
    store = get_archive_store(settings)
    items = await store.list_items(limit=safe_limit, user_id=current_user.uid)
    return {"items": items}


@app.get("/api/archive/{item_id}/cover", tags=["archive"])
async def get_archive_cover(
    item_id: str,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Return the archived 3:4 JPEG cover thumbnail for the current user."""
    store = get_archive_store(settings)
    cover_bytes = await store.get_cover_bytes(item_id, user_id=current_user.uid)
    if not cover_bytes:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cover not found.")
    return Response(
        content=cover_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@app.get("/api/archive/{item_id}/epub", tags=["archive"])
async def get_archive_epub(
    item_id: str,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Download the stored DRM-free .epub file for sharing to Kindle app, XTEINK, or Files."""
    store = get_archive_store(settings)
    result = await store.get_epub(item_id, user_id=current_user.uid)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="EPUB file not available for this archive entry.",
        )
    epub_bytes, filename = result
    ascii_fallback = (
        filename.encode("ascii", "ignore").decode("ascii").replace('"', "").strip() or "book.epub"
    )
    utf8_encoded = quote(filename)
    return Response(
        content=epub_bytes,
        media_type="application/epub+zip",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_encoded}',
            "Cache-Control": "private, max-age=86400",
        },
    )


@app.delete("/api/archive/{item_id}", tags=["archive"])
async def delete_archive_item(
    item_id: str,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Remove an entry from the current user's archive."""
    store = get_archive_store(settings)
    deleted = await store.delete_item(item_id, user_id=current_user.uid)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Archive item not found.")
    return {"deleted": True, "id": item_id}


# ---------------------------------------------------------------------------
# Kindle / EPUB Send Endpoints (REST + Real-Time SSE Streaming)
# ---------------------------------------------------------------------------


@app.post("/api/send-stream", tags=["web"])
async def send_to_kindle_stream(
    url: str | None = Form(default=None),
    text: str | None = Form(default=None),
    image: UploadFile | None = File(default=None),
    title: str | None = Form(default=None),
    kindle_email: str | None = Form(default=None),
    cover: str | None = Form(default=None),
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Stream real-time progress events while ingesting, sketching the cover, and delivering."""
    image_bytes: bytes | None = None
    image_content_type: str | None = None
    image_filename: str | None = None

    if image is not None:
        image_bytes = await image.read()
        image_content_type = image.content_type
        image_filename = image.filename
        if not image_bytes:
            image_bytes = None

    clean_url = url.strip() if url and url.strip() else None
    clean_text = text.strip() if text and text.strip() else None
    clean_title = title.strip() if title and title.strip() else None
    clean_kindle_email = kindle_email.strip() if kindle_email and kindle_email.strip() else None

    try:
        clean_cover_mode = normalize_cover_mode(cover)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not any([clean_url, clean_text, image_bytes]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one non-empty field: 'url', 'text', or 'image'.",
        )

    store = get_archive_store(settings)
    allowed, quota_error, updated_usage = await store.check_and_consume_quota(current_user, settings)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=quota_error or "Usage limit reached. Please try again later.",
        )

    effective_cover_pref = clean_cover_mode or (current_user.cover_style or "sketch")
    target_email = (clean_kindle_email or current_user.kindle_email or "").strip()
    personal_sender = await _resolve_user_sender(current_user, settings)

    async def event_generator() -> AsyncIterator[str]:
        epub_path: Path | None = None
        completed = False
        try:
            ingest_msg = (
                "Reading uploaded image…"
                if image_bytes
                else ("Fetching article…" if clean_url else "Preparing text…")
            )
            yield _sse_event("stage", {"stage": "ingesting", "message": ingest_msg})

            ingested = await ingest_content(
                settings,
                url=clean_url,
                text=clean_text,
                image_bytes=image_bytes,
                image_content_type=image_content_type,
                image_filename=image_filename,
                title_hint=clean_title,
            )

            yield _sse_event(
                "stage",
                {
                    "stage": "formatting",
                    "message": "Structuring for E-Ink…",
                    "extraction_method": ingested.extraction_method,
                },
            )

            provider = get_llm_provider(settings)
            doc = await provider.format_for_kindle(ingested)
            doc = doc.model_copy(update={"title": format_book_title(doc.title)})

            badge = detect_source_badge(
                source_url=ingested.source_url,
                source_type=ingested.source_type,
            )
            read_minutes = estimate_read_minutes(doc.markdown_body)
            effective_mode = effective_cover_pref if (settings.generate_covers or effective_cover_pref in {"minimal", "none"}) else "minimal"
            if effective_mode == "woodcut" and settings.generate_covers:
                sketch_message = "Carving woodcut press cover…"
            elif effective_mode in {"ai", "sketch"} and settings.generate_covers:
                sketch_message = "Sketching ink cover illustration…"
            elif effective_mode == "minimal":
                sketch_message = "Typesetting Swiss Editorial cover…"
            else:
                sketch_message = "Building EPUB…"

            yield _sse_event(
                "metadata",
                {
                    "stage": "sketching" if effective_mode != "none" else "delivering",
                    "message": sketch_message,
                    "title": doc.title,
                    "author": doc.author,
                    "category": doc.category,
                    "summary": doc.summary,
                    "read_minutes": read_minutes,
                    "domain_label": badge.domain_label,
                    "badge_label": badge.badge_label,
                    "badge_kind": badge.kind,
                    "cover_sketch_idea": doc.cover_sketch_idea,
                    "cover_mode": effective_mode,
                },
            )

            cover_bytes = await generate_cover(
                doc,
                settings,
                source_url=ingested.source_url,
                source_type=ingested.source_type,
                cover_mode=effective_cover_pref,
                reference_image_bytes=ingested.reference_image_bytes,
                reference_image_mime=ingested.reference_image_mime,
            )

            thumb_b64 = make_cover_thumbnail_b64(cover_bytes)
            deliver_msg = (
                "Binding EPUB & delivering to Kindle…"
                if target_email
                else "Binding EPUB for your shelf…"
            )
            yield _sse_event(
                "cover",
                {
                    "stage": "delivering",
                    "message": deliver_msg,
                    "cover_embedded": cover_bytes is not None,
                    "cover_data_url": (
                        f"data:image/jpeg;base64,{thumb_b64}" if thumb_b64 else None
                    ),
                },
            )

            epub_path = await asyncio.to_thread(
                build_epub,
                doc,
                source_url=ingested.source_url,
                cover_bytes=cover_bytes,
            )
            epub_bytes = await asyncio.to_thread(epub_path.read_bytes)
            epub_filename = epub_path.name

            delivered_via_email = False
            if target_email:
                await asyncio.to_thread(
                    send_epub_to_kindle,
                    epub_path,
                    settings,
                    subject=doc.title,
                    kindle_email=target_email,
                    from_email=personal_sender,
                    delete_after_send=True,
                )
                epub_path = None
                delivered_via_email = True
                await _clear_sender_delivery_warning(settings, current_user.uid, current_user)
            else:
                cleanup_temp_epub(epub_path)
                epub_path = None

            archive_item = create_archive_item(
                title=doc.title,
                author=doc.author,
                category=doc.category,
                read_minutes=read_minutes,
                source_url=ingested.source_url,
                source_type=ingested.source_type,
                domain_label=badge.domain_label,
                badge_label=badge.badge_label,
                extraction_method=ingested.extraction_method,
                cover_embedded=cover_bytes is not None,
                cover_sketch_idea=doc.cover_sketch_idea,
                kindle_email=target_email if delivered_via_email else "",
                cover_bytes=cover_bytes,
                epub_filename=epub_filename,
                user_id=current_user.uid,
                summary=doc.summary,
            )
            if thumb_b64:
                archive_item.cover_thumb_b64 = thumb_b64
            archive_item = await _persist_archive_safe(
                settings, archive_item, epub_bytes=epub_bytes, user_id=current_user.uid
            )
            completed = True

            yield _sse_event(
                "done",
                {
                    "status": "sent" if delivered_via_email else "ready",
                    "message": (
                        f"Delivered to {target_email}"
                        if delivered_via_email
                        else "EPUB ready — tap Share .epub"
                    ),
                    "item": archive_item.to_public_dict(),
                    "usage": updated_usage,
                    "cover_data_url": (
                        f"data:image/jpeg;base64,{thumb_b64}" if thumb_b64 else None
                    ),
                },
            )
        except (IngestionError, LLMError, MailerError, ValueError) as exc:
            logger.warning("Streaming send failed: %s", exc)
            if not completed:
                await store.refund_quota(current_user)
            yield _sse_event("error", {"detail": str(exc)})
        except Exception as exc:
            logger.exception("Unexpected error during streaming send.")
            if not completed:
                await store.refund_quota(current_user)
            yield _sse_event("error", {"detail": f"Unexpected error: {exc}"})
        finally:
            if epub_path is not None:
                cleanup_temp_epub(epub_path)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/send", tags=["kindle"])
async def send_to_kindle(
    background_tasks: BackgroundTasks,
    url: str | None = Form(default=None),
    text: str | None = Form(default=None),
    image: UploadFile | None = File(default=None),
    title: str | None = Form(default=None),
    kindle_email: str | None = Form(default=None),
    cover: str | None = Form(default=None),
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Ingest a URL, raw text, or image, build a Kindle EPUB, and email it to Kindle."""
    image_bytes: bytes | None = None
    image_content_type: str | None = None
    image_filename: str | None = None

    if image is not None:
        image_bytes = await image.read()
        image_content_type = image.content_type
        image_filename = image.filename
        if not image_bytes:
            image_bytes = None

    clean_url = url.strip() if url and url.strip() else None
    clean_text = text.strip() if text and text.strip() else None
    clean_title = title.strip() if title and title.strip() else None
    clean_kindle_email = kindle_email.strip() if kindle_email and kindle_email.strip() else None

    try:
        clean_cover_mode = normalize_cover_mode(cover)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if not any([clean_url, clean_text, image_bytes]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one non-empty field: 'url', 'text', or 'image'.",
        )

    store = get_archive_store(settings)
    allowed, quota_error, updated_usage = await store.check_and_consume_quota(current_user, settings)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=quota_error or "Usage limit reached. Please try again later.",
        )

    effective_cover_pref = clean_cover_mode or (current_user.cover_style or "sketch")
    effective_email = clean_kindle_email or current_user.kindle_email
    personal_sender = await _resolve_user_sender(current_user, settings)

    if not settings.sync_mode:
        background_tasks.add_task(
            _run_pipeline_background,
            settings,
            url=clean_url,
            text=clean_text,
            image_bytes=image_bytes,
            image_content_type=image_content_type,
            image_filename=image_filename,
            title_hint=clean_title,
            kindle_email=effective_email,
            cover_mode=effective_cover_pref,
            user_id=current_user.uid,
            from_email=personal_sender,
        )
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={
                "status": "accepted",
                "message": "Document queued for background processing and Kindle delivery.",
                "usage": updated_usage,
            },
        )

    try:
        result = await run_pipeline(
            settings,
            url=clean_url,
            text=clean_text,
            image_bytes=image_bytes,
            image_content_type=image_content_type,
            image_filename=image_filename,
            title_hint=clean_title,
            kindle_email=effective_email,
            cover_mode=effective_cover_pref,
            user_id=current_user.uid,
            allow_epub_only=(current_user.uid != OWNER_UID),
            from_email=personal_sender,
        )
    except IngestionError as exc:
        await store.refund_quota(current_user)
        raise HTTPException(
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            detail=str(exc),
        ) from exc
    except (LLMError, MailerError) as exc:
        await store.refund_quota(current_user)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        await store.refund_quota(current_user)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    result["usage"] = updated_usage
    return JSONResponse(status_code=status.HTTP_200_OK, content=result)


# ---------------------------------------------------------------------------
# Fire-and-Forget Async Press Jobs, Device Registration & Cloud Tasks Worker
# ---------------------------------------------------------------------------


@app.post("/api/devices/register", tags=["push"])
async def register_device_tokens(
    body: RegisterDeviceRequest,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Register iOS APNs device token and/or Live Activity Push-to-Start token."""
    changed = False
    if body.apns_device_token is not None:
        token = body.apns_device_token.strip()
        if token != current_user.apns_device_token:
            current_user.apns_device_token = token
            changed = True
    if body.live_activity_start_token is not None:
        start_token = body.live_activity_start_token.strip()
        if start_token != current_user.live_activity_start_token:
            current_user.live_activity_start_token = start_token
            changed = True

    if changed:
        store = get_archive_store(settings)
        await store.save_user_profile(current_user)

    return {
        "registered": True,
        "has_device_token": bool(current_user.apns_device_token),
        "has_live_activity_start_token": bool(current_user.live_activity_start_token),
    }


@app.post("/api/jobs", tags=["jobs"], status_code=status.HTTP_202_ACCEPTED)
async def create_press_job(
    url: str | None = Form(default=None),
    text: str | None = Form(default=None),
    image: UploadFile | None = File(default=None),
    title: str | None = Form(default=None),
    kindle_email: str | None = Form(default=None),
    cover: str | None = Form(default=None),
    live_activity_token: str | None = Form(default=None),
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Accept a fire-and-forget press job, enqueue on Cloud Tasks, and return 202 immediately."""
    image_bytes: bytes | None = None
    image_content_type: str | None = None
    image_filename: str | None = None

    if image is not None:
        image_bytes = await image.read()
        image_content_type = image.content_type
        image_filename = image.filename
        if not image_bytes:
            image_bytes = None
        elif settings.max_image_bytes > 0 and len(image_bytes) > settings.max_image_bytes:
            max_mb = round(settings.max_image_bytes / (1024 * 1024), 1)
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Image exceeds maximum upload size of {max_mb:g} MB.",
            )

    clean_url = url.strip() if url and url.strip() else None
    clean_text = text.strip() if text and text.strip() else None
    clean_title = title.strip() if title and title.strip() else None
    clean_kindle_email = kindle_email.strip() if kindle_email and kindle_email.strip() else None
    clean_activity_token = (live_activity_token or "").strip()

    if clean_url:
        try:
            clean_url = validate_url(clean_url)
        except IngestionError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    try:
        clean_cover_mode = normalize_cover_mode(cover)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not any([clean_url, clean_text, image_bytes]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one non-empty field: 'url', 'text', or 'image'.",
        )

    store = get_archive_store(settings)
    allowed, quota_error, updated_usage = await store.check_and_consume_quota(current_user, settings)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=quota_error or "Usage limit reached. Please try again later.",
        )

    effective_cover_pref = clean_cover_mode or (current_user.cover_style or "sketch")
    target_email = (clean_kindle_email or current_user.kindle_email or "").strip()
    personal_sender = await _resolve_user_sender(current_user, settings)

    # For Firestore job document safety, cap inline raw text / image payload
    stored_text = clean_text[: settings.max_input_chars] if clean_text else None
    stored_image_b64 = (
        base64.b64encode(image_bytes).decode("ascii")
        if image_bytes and len(image_bytes) <= 650_000
        else None
    )
    if image_bytes and stored_image_b64 is None:
        # Downscale oversized screenshot cleanly so it fits inside Firestore job doc (< 650 KB)
        from PIL import Image as PILImage
        import io as _io

        with PILImage.open(_io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((1600, 1600), PILImage.Resampling.LANCZOS)
            buf = _io.BytesIO()
            rgb.save(buf, format="JPEG", quality=82, optimize=True)
            stored_image_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            image_content_type = "image/jpeg"

    now_iso = now_utc_iso()
    job = PressJob(
        id=uuid.uuid4().hex,
        user_id=current_user.uid,
        status="queued",
        stage="ingesting",
        progress=0.08,
        headline="Generating in SimpleInk…",
        title=clean_title or (clean_url or "New Edition")[:64],
        source_url=clean_url,
        raw_text=stored_text,
        image_b64=stored_image_b64,
        image_content_type=image_content_type,
        image_filename=image_filename,
        title_hint=clean_title,
        kindle_email=target_email,
        cover_mode=effective_cover_pref,
        live_activity_token=clean_activity_token,
        apns_device_token=current_user.apns_device_token,
        created_at=now_iso,
        updated_at=now_iso,
    )
    await store.save_job(job)

    dispatch_mode = await enqueue_press_job(job, settings)
    payload = job.to_public_dict()
    payload["dispatch"] = dispatch_mode
    payload["usage"] = updated_usage
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=payload)


@app.get("/api/jobs", tags=["jobs"])
async def list_press_jobs(
    limit: int = 20,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List recent fire-and-forget press jobs for the authenticated user."""
    store = get_archive_store(settings)
    clamped = max(1, min(limit, 50))
    jobs = await store.list_jobs(current_user.uid, limit=clamped)
    return {"jobs": jobs}


@app.get("/api/jobs/{job_id}", tags=["jobs"])
async def get_press_job_status(
    job_id: str,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Fetch live progress/result for a single fire-and-forget press job."""
    store = get_archive_store(settings)
    job = await store.get_job(job_id)
    if job is None or job.user_id != current_user.uid:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return job.to_public_dict()


@app.post("/api/jobs/{job_id}/activity-token", tags=["jobs"])
async def attach_job_activity_token(
    job_id: str,
    body: AttachActivityTokenRequest,
    current_user: UserProfile = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Legacy no-op endpoint (Live Activities retired in favor of clean APNs completion alerts)."""
    store = get_archive_store(settings)
    job = await store.get_job(job_id)
    if job is None or job.user_id != current_user.uid:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return {"attached": False, "deprecated": True, "job_id": job.id, "status": job.status}


@app.post("/internal/jobs/{job_id}/run", include_in_schema=False)
async def run_internal_press_job(
    job_id: str,
    x_internal_job_secret: str | None = Header(default=None, alias="X-Internal-Job-Secret"),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Internal worker endpoint invoked by Google Cloud Tasks to process an async job."""
    expected = effective_internal_job_secret(settings)
    if not x_internal_job_secret or not hmac.compare_digest(x_internal_job_secret, expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid worker secret.")

    job = await execute_press_job(job_id, settings)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    if job.status == "done" and job.kindle_email:
        await _clear_sender_delivery_warning(settings, job.user_id)
    return job.to_public_dict()


# ---------------------------------------------------------------------------
# Transactional Email Webhooks (Resend / Svix Bounce & Complaint Detection)
# ---------------------------------------------------------------------------


@app.post("/api/webhooks/resend", tags=["webhooks"])
async def resend_webhook(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Handle Resend bounce/complaint/delivery webhooks to surface Amazon Approved List warnings."""
    raw_body = await request.body()

    if settings.resend_webhook_secret.strip():
        if not _verify_resend_webhook_signature(
            raw_body,
            request.headers,
            settings.resend_webhook_secret.strip(),
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Resend webhook signature.",
            )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook JSON payload.",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload must be a JSON object.",
        )

    event_type = str(payload.get("type") or "").strip().lower()
    data = payload.get("data")
    if not isinstance(data, dict):
        data = {}

    raw_from = data.get("from")
    if isinstance(raw_from, list):
        raw_from = raw_from[0] if raw_from else ""
    sender_addr = extract_email_address(str(raw_from or "")).lower()

    if event_type in {"email.bounced", "email.complained"}:
        store = get_archive_store(settings)
        user = await store.get_user_by_personal_sender_email(sender_addr) if sender_addr else None
        if user is not None:
            user.sender_delivery_warning = BOUNCE_DELIVERY_WARNING
            await store.save_user_profile(user)
            logger.warning(
                "Flagged sender_delivery_warning for uid=%s (%s) on Resend event=%s.",
                user.uid,
                sender_addr,
                event_type,
            )
            return {
                "received": True,
                "event": event_type,
                "handled": True,
                "uid": user.uid,
                "sender_email": sender_addr,
            }
        return {
            "received": True,
            "event": event_type,
            "handled": False,
            "sender_email": sender_addr,
        }

    if event_type == "email.delivered":
        store = get_archive_store(settings)
        user = await store.get_user_by_personal_sender_email(sender_addr) if sender_addr else None
        if user is not None and user.sender_delivery_warning:
            user.sender_delivery_warning = ""
            await store.save_user_profile(user)
            return {
                "received": True,
                "event": event_type,
                "handled": True,
                "uid": user.uid,
                "sender_email": sender_addr,
            }
        return {
            "received": True,
            "event": event_type,
            "handled": False,
            "sender_email": sender_addr,
        }

    return {"received": True, "event": event_type, "handled": False}
