"""FastAPI entrypoint for the send-to-kindle service and E-Ink web app."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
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
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.archive import (
    ArchiveItem,
    create_archive_item,
    get_archive_store,
    make_cover_thumbnail_b64,
)
from app.config import Settings, get_settings
from app.cover_builder import (
    detect_source_badge,
    estimate_read_minutes,
    generate_cover,
    normalize_cover_mode,
)
from app.epub_builder import build_epub, format_book_title
from app.ingest import IngestionError, ingest_content
from app.llm import LLMError, get_llm_provider
from app.mailer import MailerError, cleanup_temp_epub, send_epub_to_kindle

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
SESSION_COOKIE_NAME = "stk_session"
SESSION_COOKIE_MAX_AGE = 60 * 60 * 24 * 90  # 90 days

app = FastAPI(
    title="send-to-kindle",
    version="1.1.0",
    description=(
        "Convert URLs, X/Twitter threads, raw text, or images into Kindle-friendly "
        "EPUBs with black-and-white xkcd-inspired covers and email them directly to your Kindle."
    ),
)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _make_session_token(api_key: str) -> str:
    """Derive a deterministic HMAC session cookie value from API_KEY."""
    return hmac.new(
        api_key.encode("utf-8"),
        b"send-to-kindle-web-session-v1",
        hashlib.sha256,
    ).hexdigest()


def _is_authenticated(
    settings: Settings,
    x_api_key: str | None = None,
    session_cookie: str | None = None,
) -> bool:
    """Check whether either X-API-Key header or signed HttpOnly session cookie is valid."""
    if not settings.api_key:
        return False
    if x_api_key and hmac.compare_digest(x_api_key, settings.api_key):
        return True
    if session_cookie:
        expected = _make_session_token(settings.api_key)
        if hmac.compare_digest(session_cookie, expected):
            return True
    return False


def verify_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    stk_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    settings: Settings = Depends(get_settings),
) -> None:
    """Validate either the X-API-Key header or the web session cookie."""
    if not settings.api_key:
        logger.error("Server API_KEY is not configured.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server API_KEY is not configured.",
        )
    if not _is_authenticated(settings, x_api_key=x_api_key, session_cookie=stk_session):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header.",
        )


def _sse_event(event_name: str, payload: dict[str, Any]) -> str:
    """Format a Server-Sent Event frame."""
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def _persist_archive_safe(
    settings: Settings,
    item: ArchiveItem,
    epub_bytes: bytes | None = None,
) -> ArchiveItem:
    """Save an ArchiveItem and optional EPUB bytes without ever failing Kindle delivery."""
    try:
        store = get_archive_store(settings)
        return await store.save_item(item, epub_bytes=epub_bytes)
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
    )

    epub_path: Path | None = None
    epub_bytes: bytes | None = None
    epub_filename: str | None = None
    target_email = (kindle_email or settings.kindle_email).strip()
    try:
        epub_path = await asyncio.to_thread(
            build_epub,
            doc,
            source_url=ingested.source_url,
            cover_bytes=cover_bytes,
        )
        epub_bytes = await asyncio.to_thread(epub_path.read_bytes)
        epub_filename = epub_path.name
        await asyncio.to_thread(
            send_epub_to_kindle,
            epub_path,
            settings,
            subject=doc.title,
            kindle_email=target_email,
            delete_after_send=True,
        )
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
        kindle_email=target_email,
        cover_bytes=cover_bytes,
        epub_filename=epub_filename,
    )
    archive_item = await _persist_archive_safe(settings, archive_item, epub_bytes=epub_bytes)

    return {
        "status": "sent",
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
        )
        logger.info("Background send completed: %s", result)
    except Exception:
        logger.exception("Background send-to-kindle job failed.")


# ---------------------------------------------------------------------------
# Web App Entrypoint & Auth Endpoints
# ---------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
async def index() -> Response:
    """Serve the timeless E-Ink Send to Kindle web app."""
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


class LoginRequest(BaseModel):
    api_key: str


@app.get("/api/auth/status", tags=["web"])
async def auth_status(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    stk_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return whether the current browser session is unlocked."""
    authed = _is_authenticated(settings, x_api_key=x_api_key, session_cookie=stk_session)
    payload: dict[str, Any] = {
        "authenticated": authed,
        "generate_covers": settings.generate_covers,
    }
    if authed:
        payload["kindle_email"] = settings.kindle_email
    return payload


@app.post("/api/auth/login", tags=["web"])
async def auth_login(
    body: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Validate API_KEY and set an HttpOnly session cookie."""
    if not settings.api_key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server API_KEY is not configured.",
        )
    candidate = body.api_key.strip()
    if not candidate or not hmac.compare_digest(candidate, settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect passphrase.",
        )

    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "authenticated": True,
            "kindle_email": settings.kindle_email,
            "generate_covers": settings.generate_covers,
        },
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=_make_session_token(settings.api_key),
        max_age=SESSION_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=is_https,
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
# System & Archive Endpoints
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


@app.get("/api/archive", tags=["archive"], dependencies=[Depends(verify_api_key)])
async def list_archive(
    limit: int = 100,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return newest-first list of sent documents in the archive."""
    safe_limit = max(1, min(limit, 250))
    store = get_archive_store(settings)
    items = await store.list_items(limit=safe_limit)
    return {"items": items}


@app.get(
    "/api/archive/{item_id}/cover",
    tags=["archive"],
    dependencies=[Depends(verify_api_key)],
)
async def get_archive_cover(
    item_id: str,
    settings: Settings = Depends(get_settings),
) -> Response:
    """Return the archived 3:4 JPEG cover thumbnail."""
    store = get_archive_store(settings)
    cover_bytes = await store.get_cover_bytes(item_id)
    if not cover_bytes:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cover not found.")
    return Response(
        content=cover_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400"},
    )


@app.get(
    "/api/archive/{item_id}/epub",
    tags=["archive"],
    dependencies=[Depends(verify_api_key)],
)
async def get_archive_epub(
    item_id: str,
    settings: Settings = Depends(get_settings),
) -> Response:
    """Download the stored DRM-free .epub file for sharing to XTEINK, Apple Books, or Files."""
    store = get_archive_store(settings)
    result = await store.get_epub(item_id)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="EPUB file not available for this archive entry.",
        )
    epub_bytes, filename = result
    ascii_fallback = filename.encode("ascii", "ignore").decode("ascii").replace('"', "").strip() or "book.epub"
    utf8_encoded = quote(filename)
    return Response(
        content=epub_bytes,
        media_type="application/epub+zip",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_encoded}',
            "Cache-Control": "private, max-age=86400",
        },
    )


@app.delete(
    "/api/archive/{item_id}",
    tags=["archive"],
    dependencies=[Depends(verify_api_key)],
)
async def delete_archive_item(
    item_id: str,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Remove an entry from the web archive (does not delete the copy on your Kindle)."""
    store = get_archive_store(settings)
    deleted = await store.delete_item(item_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Archive item not found.")
    return {"deleted": True, "id": item_id}


# ---------------------------------------------------------------------------
# Kindle Send Endpoints (REST + Real-Time SSE Streaming)
# ---------------------------------------------------------------------------


@app.post("/api/send-stream", tags=["web"], dependencies=[Depends(verify_api_key)])
async def send_to_kindle_stream(
    url: str | None = Form(default=None),
    text: str | None = Form(default=None),
    image: UploadFile | None = File(default=None),
    title: str | None = Form(default=None),
    kindle_email: str | None = Form(default=None),
    cover: str | None = Form(default=None),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Stream real-time progress events while ingesting, sketching the cover, and delivering to Kindle."""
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

    async def event_generator() -> AsyncIterator[str]:
        epub_path: Path | None = None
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
                    "message": "Structuring for Kindle…",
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
            effective_mode = clean_cover_mode or ("ai" if settings.generate_covers else "minimal")
            sketch_message = (
                "Sketching xkcd-style cover illustration…"
                if (effective_mode == "ai" and settings.generate_covers)
                else (
                    "Typesetting minimalist cover…"
                    if effective_mode == "minimal"
                    else "Building EPUB…"
                )
            )

            yield _sse_event(
                "metadata",
                {
                    "stage": "sketching" if effective_mode != "none" else "delivering",
                    "message": sketch_message,
                    "title": doc.title,
                    "author": doc.author,
                    "category": doc.category,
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
                cover_mode=clean_cover_mode,
            )

            thumb_b64 = make_cover_thumbnail_b64(cover_bytes)
            yield _sse_event(
                "cover",
                {
                    "stage": "delivering",
                    "message": "Binding EPUB & delivering to Kindle…",
                    "cover_embedded": cover_bytes is not None,
                    "cover_data_url": (
                        f"data:image/jpeg;base64,{thumb_b64}" if thumb_b64 else None
                    ),
                },
            )

            target_email = (clean_kindle_email or settings.kindle_email).strip()
            epub_path = await asyncio.to_thread(
                build_epub,
                doc,
                source_url=ingested.source_url,
                cover_bytes=cover_bytes,
            )
            epub_bytes = await asyncio.to_thread(epub_path.read_bytes)
            epub_filename = epub_path.name
            await asyncio.to_thread(
                send_epub_to_kindle,
                epub_path,
                settings,
                subject=doc.title,
                kindle_email=target_email,
                delete_after_send=True,
            )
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
                kindle_email=target_email,
                cover_bytes=cover_bytes,
                epub_filename=epub_filename,
            )
            # Reuse already-encoded thumbnail to avoid re-encoding twice
            if thumb_b64:
                archive_item.cover_thumb_b64 = thumb_b64
            archive_item = await _persist_archive_safe(settings, archive_item, epub_bytes=epub_bytes)

            yield _sse_event(
                "done",
                {
                    "status": "sent",
                    "message": f"Delivered to {target_email}",
                    "item": archive_item.to_public_dict(),
                    "cover_data_url": (
                        f"data:image/jpeg;base64,{thumb_b64}" if thumb_b64 else None
                    ),
                },
            )
        except (IngestionError, LLMError, MailerError, ValueError) as exc:
            logger.warning("Streaming send failed: %s", exc)
            yield _sse_event("error", {"detail": str(exc)})
        except Exception as exc:
            logger.exception("Unexpected error during streaming send.")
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


@app.post("/send", tags=["kindle"], dependencies=[Depends(verify_api_key)])
async def send_to_kindle(
    background_tasks: BackgroundTasks,
    url: str | None = Form(default=None),
    text: str | None = Form(default=None),
    image: UploadFile | None = File(default=None),
    title: str | None = Form(default=None),
    kindle_email: str | None = Form(default=None),
    cover: str | None = Form(default=None),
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
            kindle_email=clean_kindle_email,
            cover_mode=clean_cover_mode,
        )
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={
                "status": "accepted",
                "message": "Document queued for background processing and Kindle delivery.",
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
            kindle_email=clean_kindle_email,
            cover_mode=clean_cover_mode,
        )
    except IngestionError as exc:
        raise HTTPException(
            status_code=getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422),
            detail=str(exc),
        ) from exc
    except (LLMError, MailerError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return JSONResponse(status_code=status.HTTP_200_OK, content=result)
