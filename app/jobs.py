"""Async fire-and-forget press job dispatcher (Google Cloud Tasks) and worker runner."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
from pathlib import Path
from typing import Any

from app.apns import (
    send_alert_notification,
    send_live_activity_update,
)
from app.archive import (
    PressJob,
    create_archive_item,
    get_archive_store,
    make_cover_thumbnail_b64,
)
from app.auth import UserProfile, now_utc_iso
from app.config import Settings
from app.cover_builder import (
    detect_source_badge,
    estimate_read_minutes,
    generate_cover,
)
from app.epub_builder import build_epub, format_book_title
from app.ingest import IngestionError, ingest_content
from app.llm import LLMError, get_llm_provider
from app.mailer import MailerError, cleanup_temp_epub, send_epub_to_kindle

logger = logging.getLogger(__name__)


def effective_internal_job_secret(settings: Settings) -> str:
    """Derive a stable secret for authenticating Cloud Tasks worker callbacks."""
    if settings.internal_job_secret.strip():
        return settings.internal_job_secret.strip()
    base = (settings.jwt_secret or settings.api_key or "inkstill-local-dev").strip()
    return hmac.new(
        base.encode("utf-8"),
        b"inkstill-cloud-tasks-worker-v1",
        hashlib.sha256,
    ).hexdigest()


def _create_cloud_task_sync(job_id: str, settings: Settings) -> str:
    from google.cloud import tasks_v2

    client = tasks_v2.CloudTasksClient()
    project = settings.gcp_project_id.strip()
    location = settings.cloud_tasks_location.strip() or "us-west1"
    queue = settings.cloud_tasks_queue.strip()
    parent = client.queue_path(project, location, queue)

    base = settings.service_base_url.strip().rstrip("/")
    worker_url = f"{base}/internal/jobs/{job_id}/run"
    task = {
        "http_request": {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": worker_url,
            "headers": {
                "Content-Type": "application/json",
                "X-Internal-Job-Secret": effective_internal_job_secret(settings),
            },
            "body": b"{}",
        },
        "dispatch_deadline": {"seconds": 180},
    }
    response = client.create_task(request={"parent": parent, "task": task})
    return str(response.name)


async def enqueue_press_job(job: PressJob, settings: Settings) -> str:
    """Dispatch a PressJob via Google Cloud Tasks on Cloud Run, or asyncio locally."""
    if (
        settings.cloud_tasks_queue.strip()
        and settings.service_base_url.strip()
        and settings.gcp_project_id.strip()
    ):
        try:
            task_name = await asyncio.to_thread(_create_cloud_task_sync, job.id, settings)
            logger.info("Enqueued Cloud Task %s for job %s", task_name, job.id)
            return "cloud_tasks"
        except Exception as exc:
            logger.warning(
                "Cloud Tasks enqueue failed for job %s (%s); falling back to in-process task.",
                job.id,
                exc,
            )

    asyncio.create_task(execute_press_job(job.id, settings))
    return "asyncio"


def _activity_state(
    *,
    stage: str,
    headline: str,
    title: str,
    progress: float,
    is_delivered: bool = False,
    is_failed: bool = False,
    item_id: str = "",
) -> dict[str, Any]:
    """Match Swift `InkStillPressAttributes.ContentState` JSON keys exactly."""
    return {
        "stage": stage,
        "headline": headline,
        "title": title,
        "progress": round(min(1.0, max(0.0, progress)), 2),
        "isDelivered": is_delivered,
        "isFailed": is_failed,
        "itemID": item_id,
    }


async def push_current_job_state_to_activity(job: PressJob, settings: Settings) -> bool:
    """Immediately push the job's current state (or end) to its attached Live Activity token."""
    token = (job.live_activity_token or "").strip()
    if not token:
        return False
    event = "end" if job.status in {"done", "failed"} else "update"
    return await send_live_activity_update(
        settings,
        token,
        event=event,
        content_state=_activity_state(
            stage=job.stage,
            headline=job.headline,
            title=job.title or "InkStill Press",
            progress=1.0 if job.status == "done" else job.progress,
            is_delivered=(job.status == "done"),
            is_failed=(job.status == "failed"),
            item_id=job.item_id,
        ),
        dismissal_after_seconds=180 if event == "end" else None,
    )


async def _push_job_progress(job: PressJob, settings: Settings, *, event: str = "update") -> None:
    """Persist updated job status and push Live Activity update if token is attached."""
    store = get_archive_store(settings)
    job.updated_at = now_utc_iso()
    await store.save_job(job)

    # Re-read token in case iOS registered the Live Activity push token right after POST /api/jobs
    latest = await store.get_job(job.id)
    token = (latest.live_activity_token if latest else "") or job.live_activity_token
    if not token:
        return

    await send_live_activity_update(
        settings,
        token,
        event=event,
        content_state=_activity_state(
            stage=job.stage,
            headline=job.headline,
            title=job.title or "InkStill Press",
            progress=job.progress,
            is_delivered=(job.status == "done"),
            is_failed=(job.status == "failed"),
            item_id=job.item_id,
        ),
        dismissal_after_seconds=180 if event == "end" else None,
    )


async def execute_press_job(job_id: str, settings: Settings) -> PressJob | None:
    """Run an async PressJob end-to-end with Live Activity updates & completion push."""
    store = get_archive_store(settings)
    job = await store.get_job(job_id)
    if job is None:
        logger.warning("Worker called for unknown job_id=%s", job_id)
        return None
    if job.status in {"done", "running"}:
        return job

    epub_path: Path | None = None
    completed = False

    try:
        job.status = "running"
        job.stage = "ingesting"
        job.progress = 0.15
        job.headline = (
            "Reading screenshot…"
            if job.image_b64
            else ("Fetching article…" if job.source_url else "Preparing text…")
        )
        await _push_job_progress(job, settings)

        image_bytes = base64.b64decode(job.image_b64) if job.image_b64 else None
        ingested = await ingest_content(
            settings,
            url=job.source_url,
            text=job.raw_text,
            image_bytes=image_bytes,
            image_content_type=job.image_content_type,
            image_filename=job.image_filename,
            title_hint=job.title_hint,
        )

        job.stage = "formatting"
        job.progress = 0.40
        job.headline = "Typesetting for E-Ink…"
        await _push_job_progress(job, settings)

        provider = get_llm_provider(settings)
        doc = await provider.format_for_kindle(ingested)
        doc = doc.model_copy(update={"title": format_book_title(doc.title)})

        badge = detect_source_badge(
            source_url=ingested.source_url,
            source_type=ingested.source_type,
        )
        read_minutes = estimate_read_minutes(doc.markdown_body)
        effective_mode = job.cover_mode or "sketch"

        job.title = doc.title
        job.author = doc.author
        job.stage = "sketching" if effective_mode != "none" else "delivering"
        job.progress = 0.68
        if effective_mode == "woodcut":
            job.headline = "Carving woodcut press cover…"
        elif effective_mode in {"ai", "sketch"}:
            job.headline = "Drawing ink cover sketch…"
        elif effective_mode == "minimal":
            job.headline = "Typesetting Swiss Editorial cover…"
        else:
            job.headline = "Binding EPUB…"
        await _push_job_progress(job, settings)

        cover_bytes = await generate_cover(
            doc,
            settings,
            source_url=ingested.source_url,
            source_type=ingested.source_type,
            cover_mode=effective_mode,
        )
        thumb_b64 = make_cover_thumbnail_b64(cover_bytes)

        job.stage = "delivering"
        job.progress = 0.88
        job.headline = (
            "Delivering to your Kindle…" if job.kindle_email else "Saving EPUB to your shelf…"
        )
        await _push_job_progress(job, settings)

        epub_path = await asyncio.to_thread(
            build_epub,
            doc,
            source_url=ingested.source_url,
            cover_bytes=cover_bytes,
        )
        epub_bytes = await asyncio.to_thread(epub_path.read_bytes)
        epub_filename = epub_path.name

        delivered_via_email = False
        if job.kindle_email:
            await asyncio.to_thread(
                send_epub_to_kindle,
                epub_path,
                settings,
                subject=doc.title,
                kindle_email=job.kindle_email,
                delete_after_send=True,
            )
            epub_path = None
            delivered_via_email = True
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
            kindle_email=job.kindle_email if delivered_via_email else "",
            cover_bytes=cover_bytes,
            epub_filename=epub_filename,
            user_id=job.user_id,
            summary=doc.summary,
        )
        if thumb_b64:
            archive_item.cover_thumb_b64 = thumb_b64
        archive_item = await store.save_item(archive_item, epub_bytes=epub_bytes, user_id=job.user_id)
        completed = True

        job.status = "done"
        job.stage = "delivering"
        job.progress = 1.0
        job.item_id = archive_item.id
        job.item_dict = archive_item.to_public_dict()
        job.headline = (
            f"Delivered to {job.kindle_email}"
            if delivered_via_email
            else "EPUB ready — tap to Share"
        )
        await _push_job_progress(job, settings, event="end")

        # Send completion banner push notification
        user_profile = await store.get_user_profile(job.user_id)
        device_token = (user_profile.apns_device_token if user_profile else "") or job.apns_device_token
        if device_token:
            await send_alert_notification(
                settings,
                device_token,
                title=doc.title,
                body=(
                    "Delivered to your Kindle with a custom cover."
                    if delivered_via_email
                    else "Your EPUB & cover are ready — tap to Share .epub."
                ),
                item_id=archive_item.id,
                job_id=job.id,
            )

        return job

    except (IngestionError, LLMError, MailerError, ValueError) as exc:
        logger.warning("Async press job %s failed: %s", job_id, exc)
        if not completed:
            user_profile = await store.get_user_profile(job.user_id)
            if user_profile is not None:
                await store.refund_quota(user_profile)
            else:
                await store.refund_quota(UserProfile(uid=job.user_id, provider="apple"))
        job.status = "failed"
        job.error_detail = str(exc)
        job.headline = "Could not press edition"
        await _push_job_progress(job, settings, event="end")

        user_profile = await store.get_user_profile(job.user_id)
        device_token = (user_profile.apns_device_token if user_profile else "") or job.apns_device_token
        if device_token:
            await send_alert_notification(
                settings,
                device_token,
                title="InkStill couldn't press that link",
                body=str(exc)[:140],
                job_id=job.id,
            )
        return job

    except Exception as exc:
        logger.exception("Unexpected error in async press job %s", job_id)
        if not completed:
            user_profile = await store.get_user_profile(job.user_id)
            if user_profile is not None:
                await store.refund_quota(user_profile)
        job.status = "failed"
        job.error_detail = f"Unexpected error: {exc}"
        job.headline = "Could not press edition"
        await _push_job_progress(job, settings, event="end")
        return job
    finally:
        if epub_path is not None:
            cleanup_temp_epub(epub_path)
