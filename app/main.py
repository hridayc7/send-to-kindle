"""FastAPI entrypoint for the send-to-kindle service."""

from __future__ import annotations

import asyncio
import hmac
import logging
from pathlib import Path
from typing import Any

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings
from app.cover_builder import generate_cover, normalize_cover_mode
from app.epub_builder import build_epub, format_book_title
from app.ingest import IngestionError, ingest_content
from app.llm import LLMError, get_llm_provider
from app.mailer import MailerError, cleanup_temp_epub, send_epub_to_kindle

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="send-to-kindle",
    version="1.0.0",
    description=(
        "Convert URLs, X/Twitter threads, raw text, or images into Kindle-friendly "
        "EPUBs with black-and-white xkcd-inspired covers and email them directly to your Kindle."
    ),
)


def verify_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    settings: Settings = Depends(get_settings),
) -> None:
    """Validate the X-API-Key header against configured API_KEY."""
    if not settings.api_key:
        logger.error("Server API_KEY is not configured.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server API_KEY is not configured.",
        )
    if not x_api_key or not hmac.compare_digest(x_api_key, settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header.",
        )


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
    """Execute the full ingest -> LLM -> cover -> EPUB -> email pipeline."""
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
    target_email = (kindle_email or settings.kindle_email).strip()
    try:
        epub_path = await asyncio.to_thread(
            build_epub,
            doc,
            source_url=ingested.source_url,
            cover_bytes=cover_bytes,
        )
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

    return {
        "status": "sent",
        "title": doc.title,
        "author": doc.author,
        "category": doc.category,
        "cover_embedded": cover_bytes is not None,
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


@app.get("/health", tags=["system"])
async def health(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Liveness and configuration health check endpoint."""
    return {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "sync_mode": settings.sync_mode,
        "generate_covers": settings.generate_covers,
    }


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
