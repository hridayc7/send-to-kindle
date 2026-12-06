"""Persistent per-user archive & profile storage (Cloud Firestore + in-memory fallback)."""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import os
import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from PIL import Image

from app.auth import VALID_USER_COVER_STYLES, UserProfile, utc_month_key, utc_today_key
from app.config import Settings

logger = logging.getLogger(__name__)

THUMB_WIDTH = 600
THUMB_HEIGHT = 800
# Stay safely below Firestore's 1 MiB per-document limit when storing raw .epub bytes
MAX_STORED_EPUB_BYTES = 920_000
OWNER_UID = "owner"


@dataclass
class PressJob:
    """Async fire-and-forget press job state stored in Firestore or memory."""

    id: str
    user_id: str
    status: str = "queued"  # queued | running | done | failed
    stage: str = "ingesting"  # ingesting | formatting | sketching | delivering
    progress: float = 0.08
    headline: str = "Queued in InkStill Press…"
    title: str = ""
    author: str = ""
    source_url: str | None = None
    raw_text: str | None = None
    image_b64: str | None = None
    image_content_type: str | None = None
    image_filename: str | None = None
    title_hint: str | None = None
    kindle_email: str = ""
    cover_mode: str = "sketch"
    live_activity_token: str = ""
    apns_device_token: str = ""
    error_detail: str = ""
    item_id: str = ""
    item_dict: dict[str, Any] | None = None
    created_at: str = ""
    updated_at: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.id,
            "status": self.status,
            "stage": self.stage,
            "progress": self.progress,
            "headline": self.headline,
            "title": self.title,
            "author": self.author,
            "source_url": self.source_url,
            "cover_mode": self.cover_mode,
            "error_detail": self.error_detail,
            "item_id": self.item_id,
            "item": self.item_dict,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class ArchiveItem:
    """Metadata and optional 3:4 JPEG cover thumbnail for a sent Kindle/EPUB document."""

    id: str
    title: str
    author: str
    category: str
    read_minutes: int
    source_url: str | None
    source_type: str
    domain_label: str
    badge_label: str
    extraction_method: str
    cover_embedded: bool
    cover_sketch_idea: str
    kindle_email: str
    sent_at: str
    cover_thumb_b64: str | None = None
    has_epub: bool = False
    epub_filename: str | None = None
    user_id: str = OWNER_UID
    summary: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize metadata for the web/iOS UI without inlining raw cover or EPUB bytes."""
        has_cover = bool(self.cover_thumb_b64)
        return {
            "id": self.id,
            "title": self.title,
            "author": self.author,
            "category": self.category,
            "summary": self.summary,
            "read_minutes": self.read_minutes,
            "source_url": self.source_url,
            "source_type": self.source_type,
            "domain_label": self.domain_label,
            "badge_label": self.badge_label,
            "extraction_method": self.extraction_method,
            "cover_embedded": self.cover_embedded,
            "cover_sketch_idea": self.cover_sketch_idea,
            "kindle_email": self.kindle_email,
            "sent_at": self.sent_at,
            "has_cover": has_cover,
            "cover_url": f"/api/archive/{self.id}/cover" if has_cover else None,
            "has_epub": self.has_epub,
            "epub_filename": self.epub_filename,
            "epub_url": f"/api/archive/{self.id}/epub" if self.has_epub else None,
        }


def make_cover_thumbnail_b64(cover_bytes: bytes | None) -> str | None:
    """Downscale a 1500x2000 cover JPEG to a crisp 600x800 base64 thumbnail (~25-45 KB)."""
    if not cover_bytes:
        return None
    try:
        with Image.open(io.BytesIO(cover_bytes)) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((THUMB_WIDTH, THUMB_HEIGHT), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=84, optimize=True)
            return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as exc:
        logger.warning("Failed to build cover thumbnail: %s", exc)
        return None


def create_archive_item(
    *,
    title: str,
    author: str,
    category: str,
    read_minutes: int,
    source_url: str | None,
    source_type: str,
    domain_label: str,
    badge_label: str,
    extraction_method: str,
    cover_embedded: bool,
    cover_sketch_idea: str,
    kindle_email: str,
    cover_bytes: bytes | None = None,
    has_epub: bool = False,
    epub_filename: str | None = None,
    user_id: str = OWNER_UID,
    summary: str = "",
) -> ArchiveItem:
    """Build a new ArchiveItem with generated UUID, UTC timestamp, and thumbnail."""
    return ArchiveItem(
        id=uuid.uuid4().hex,
        title=title,
        author=author,
        category=category,
        read_minutes=read_minutes,
        source_url=source_url,
        source_type=source_type,
        domain_label=domain_label,
        badge_label=badge_label,
        extraction_method=extraction_method,
        cover_embedded=cover_embedded,
        cover_sketch_idea=cover_sketch_idea,
        kindle_email=kindle_email,
        sent_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        cover_thumb_b64=make_cover_thumbnail_b64(cover_bytes),
        has_epub=has_epub,
        epub_filename=epub_filename,
        user_id=user_id,
        summary=summary,
    )


class ArchiveStore(ABC):
    """Abstract per-user archive & profile persistence layer."""

    @abstractmethod
    async def save_item(
        self,
        item: ArchiveItem,
        epub_bytes: bytes | None = None,
        *,
        user_id: str | None = None,
    ) -> ArchiveItem:
        """Persist an ArchiveItem and optional raw .epub payload for user_id."""

    @abstractmethod
    async def list_items(self, limit: int = 100, *, user_id: str = OWNER_UID) -> list[dict[str, Any]]:
        """Return newest-first list of public archive metadata dicts for user_id."""

    @abstractmethod
    async def get_cover_bytes(self, item_id: str, *, user_id: str = OWNER_UID) -> bytes | None:
        """Return decoded JPEG cover thumbnail bytes for an archived item."""

    @abstractmethod
    async def get_epub(self, item_id: str, *, user_id: str = OWNER_UID) -> tuple[bytes, str] | None:
        """Return (epub_bytes, filename) for an archived item, or None if unavailable."""

    @abstractmethod
    async def get_item(self, item_id: str, *, user_id: str = OWNER_UID) -> ArchiveItem | None:
        """Return full ArchiveItem by ID for user_id, or None if not found."""

    @abstractmethod
    async def delete_item(self, item_id: str, *, user_id: str = OWNER_UID) -> bool:
        """Remove an item (and its stored EPUB, if any) for user_id. Returns True if deleted."""

    @abstractmethod
    async def get_user_profile(self, uid: str) -> UserProfile | None:
        """Load a UserProfile by uid, or None if not yet created."""

    @abstractmethod
    async def get_user_by_personal_sender_email(self, sender_email: str) -> UserProfile | None:
        """Look up a UserProfile by normalized personal_sender_email, or None if not found."""

    @abstractmethod
    async def save_user_profile(self, profile: UserProfile) -> UserProfile:
        """Create or update a UserProfile."""

    @abstractmethod
    async def delete_user_account(self, uid: str) -> None:
        """Delete a user's profile and all archived items & EPUBs."""

    @abstractmethod
    async def check_and_consume_quota(
        self,
        profile: UserProfile,
        settings: Settings,
    ) -> tuple[bool, str | None, dict[str, Any]]:
        """Check per-user & global daily quotas and atomically consume 1 send slot."""

    @abstractmethod
    async def refund_quota(self, profile: UserProfile) -> None:
        """Refund 1 send slot when a request fails before generating a book."""

    @abstractmethod
    async def save_job(self, job: PressJob) -> PressJob:
        """Create or update an async PressJob."""

    @abstractmethod
    async def get_job(self, job_id: str) -> PressJob | None:
        """Load a PressJob by ID."""

    @abstractmethod
    async def list_jobs(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        """List recent PressJobs for a user (newest first)."""

    @abstractmethod
    async def add_waitlist_entry(self, email: str, note: str = "") -> tuple[int, bool]:
        """Add an email to the developer beta waitlist. Returns (total_count, created_new)."""

    @abstractmethod
    async def count_waitlist_entries(self) -> int:
        """Return total number of developer beta waitlist signups."""


class NullArchiveStore(ArchiveStore):
    """No-op store when ARCHIVE_BACKEND=none."""

    async def save_item(
        self, item: ArchiveItem, epub_bytes: bytes | None = None, *, user_id: str | None = None
    ) -> ArchiveItem:
        return item

    async def list_items(self, limit: int = 100, *, user_id: str = OWNER_UID) -> list[dict[str, Any]]:
        return []

    async def get_cover_bytes(self, item_id: str, *, user_id: str = OWNER_UID) -> bytes | None:
        return None

    async def get_epub(self, item_id: str, *, user_id: str = OWNER_UID) -> tuple[bytes, str] | None:
        return None

    async def get_item(self, item_id: str, *, user_id: str = OWNER_UID) -> ArchiveItem | None:
        return None

    async def delete_item(self, item_id: str, *, user_id: str = OWNER_UID) -> bool:
        return False

    async def get_user_profile(self, uid: str) -> UserProfile | None:
        return None

    async def get_user_by_personal_sender_email(self, sender_email: str) -> UserProfile | None:
        return None

    async def save_user_profile(self, profile: UserProfile) -> UserProfile:
        return profile

    async def delete_user_account(self, uid: str) -> None:
        return None

    async def check_and_consume_quota(
        self,
        profile: UserProfile,
        settings: Settings,
    ) -> tuple[bool, str | None, dict[str, Any]]:
        return True, None, profile.usage_dict(settings)

    async def refund_quota(self, profile: UserProfile) -> None:
        return None

    async def save_job(self, job: PressJob) -> PressJob:
        return job

    async def get_job(self, job_id: str) -> PressJob | None:
        return None

    async def list_jobs(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        return []

    async def add_waitlist_entry(self, email: str, note: str = "") -> tuple[int, bool]:
        return 1, True

    async def count_waitlist_entries(self) -> int:
        return 0


class MemoryArchiveStore(ArchiveStore):
    """Thread-safe in-memory per-user archive & profile store for local dev and tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, dict[str, ArchiveItem]] = {}
        self._epubs: dict[str, dict[str, tuple[bytes, str]]] = {}
        self._users: dict[str, UserProfile] = {}
        self._global_daily: dict[str, int] = {}
        self._jobs: dict[str, PressJob] = {}
        self._waitlist: dict[str, dict[str, str]] = {}

    async def save_item(
        self,
        item: ArchiveItem,
        epub_bytes: bytes | None = None,
        *,
        user_id: str | None = None,
    ) -> ArchiveItem:
        uid = user_id or item.user_id or OWNER_UID
        item.user_id = uid
        with self._lock:
            if epub_bytes and len(epub_bytes) <= MAX_STORED_EPUB_BYTES:
                fname = item.epub_filename or f"{item.title}.epub"
                item.has_epub = True
                item.epub_filename = fname
                self._epubs.setdefault(uid, {})[item.id] = (epub_bytes, fname)
            self._items.setdefault(uid, {})[item.id] = item
        return item

    async def list_items(self, limit: int = 100, *, user_id: str = OWNER_UID) -> list[dict[str, Any]]:
        with self._lock:
            bucket = self._items.get(user_id, {})
            ordered = sorted(bucket.values(), key=lambda x: x.sent_at, reverse=True)[:limit]
        return [item.to_public_dict() for item in ordered]

    async def get_cover_bytes(self, item_id: str, *, user_id: str = OWNER_UID) -> bytes | None:
        with self._lock:
            item = self._items.get(user_id, {}).get(item_id)
        if not item or not item.cover_thumb_b64:
            return None
        return base64.b64decode(item.cover_thumb_b64)

    async def get_epub(self, item_id: str, *, user_id: str = OWNER_UID) -> tuple[bytes, str] | None:
        with self._lock:
            return self._epubs.get(user_id, {}).get(item_id)

    async def get_item(self, item_id: str, *, user_id: str = OWNER_UID) -> ArchiveItem | None:
        with self._lock:
            return self._items.get(user_id, {}).get(item_id)

    async def delete_item(self, item_id: str, *, user_id: str = OWNER_UID) -> bool:
        with self._lock:
            self._epubs.get(user_id, {}).pop(item_id, None)
            return self._items.get(user_id, {}).pop(item_id, None) is not None

    async def get_user_profile(self, uid: str) -> UserProfile | None:
        with self._lock:
            return self._users.get(uid)

    async def get_user_by_personal_sender_email(self, sender_email: str) -> UserProfile | None:
        target = (sender_email or "").strip().lower()
        if not target:
            return None
        with self._lock:
            for profile in self._users.values():
                if (profile.personal_sender_email or "").strip().lower() == target:
                    return profile
        return None

    async def save_user_profile(self, profile: UserProfile) -> UserProfile:
        if profile.personal_sender_email:
            profile.personal_sender_email = profile.personal_sender_email.strip().lower()
        with self._lock:
            self._users[profile.uid] = profile
        return profile

    async def delete_user_account(self, uid: str) -> None:
        with self._lock:
            self._users.pop(uid, None)
            self._items.pop(uid, None)
            self._epubs.pop(uid, None)

    async def check_and_consume_quota(
        self,
        profile: UserProfile,
        settings: Settings,
    ) -> tuple[bool, str | None, dict[str, Any]]:
        today = utc_today_key()
        month = utc_month_key()
        with self._lock:
            stored = self._users.get(profile.uid, profile)
            daily = stored.daily_used if stored.daily_date == today else 0
            monthly = stored.monthly_used if stored.monthly_key == month else 0
            is_unlimited = stored.is_unlimited_account(settings)

            if not is_unlimited:
                g_used = self._global_daily.get(today, 0)
                if settings.global_daily_limit > 0 and g_used >= settings.global_daily_limit:
                    return (
                        False,
                        "SimpleInk's daily beta press capacity has been reached. Please try again tomorrow!",
                        stored.usage_dict(settings),
                    )
                if settings.user_daily_limit > 0 and daily >= settings.user_daily_limit:
                    return (
                        False,
                        f"Daily beta limit reached ({daily}/{settings.user_daily_limit} books today). Resets at UTC midnight.",
                        stored.usage_dict(settings),
                    )
                if settings.user_monthly_limit > 0 and monthly >= settings.user_monthly_limit:
                    return (
                        False,
                        f"Monthly beta limit reached ({monthly}/{settings.user_monthly_limit} books this month).",
                        stored.usage_dict(settings),
                    )
                self._global_daily[today] = g_used + 1

            stored.daily_date = today
            stored.daily_used = daily + 1
            stored.monthly_key = month
            stored.monthly_used = monthly + 1
            stored.total_books = stored.total_books + 1
            self._users[stored.uid] = stored
            profile.daily_date = stored.daily_date
            profile.daily_used = stored.daily_used
            profile.monthly_key = stored.monthly_key
            profile.monthly_used = stored.monthly_used
            profile.total_books = stored.total_books
            return True, None, stored.usage_dict(settings)

    async def refund_quota(self, profile: UserProfile) -> None:
        today = utc_today_key()
        month = utc_month_key()
        with self._lock:
            stored = self._users.get(profile.uid, profile)
            if stored.daily_date == today and stored.daily_used > 0:
                stored.daily_used -= 1
            if stored.monthly_key == month and stored.monthly_used > 0:
                stored.monthly_used -= 1
            if stored.total_books > 0:
                stored.total_books -= 1
            if stored.uid != OWNER_UID and self._global_daily.get(today, 0) > 0:
                self._global_daily[today] -= 1
            self._users[stored.uid] = stored
            profile.daily_used = stored.daily_used
            profile.monthly_used = stored.monthly_used
            profile.total_books = stored.total_books

    async def save_job(self, job: PressJob) -> PressJob:
        with self._lock:
            self._jobs[job.id] = job
        return job

    async def get_job(self, job_id: str) -> PressJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    async def list_jobs(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            matching = [j for j in self._jobs.values() if j.user_id == user_id]
            ordered = sorted(matching, key=lambda x: x.created_at, reverse=True)[:limit]
        return [j.to_public_dict() for j in ordered]

    async def add_waitlist_entry(self, email: str, note: str = "") -> tuple[int, bool]:
        key = email.strip().lower()
        with self._lock:
            created = key not in self._waitlist
            if created:
                self._waitlist[key] = {
                    "email": key,
                    "note": note.strip()[:280],
                    "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            return len(self._waitlist), created

    async def count_waitlist_entries(self) -> int:
        with self._lock:
            return len(self._waitlist)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._epubs.clear()
            self._users.clear()
            self._global_daily.clear()
            self._jobs.clear()
            self._waitlist.clear()


class FirestoreArchiveStore(ArchiveStore):
    """Google Cloud Firestore per-user archive & profile store (uses ADC on Cloud Run).

    Legacy owner items live in `kindle_archive` / `kindle_archive_epubs` to preserve
    existing books; each Apple/Google user's items are strictly isolated under
    `users/{uid}/archive` and `users/{uid}/epubs`.
    """

    def __init__(self, collection_name: str = "kindle_archive", project_id: str = "") -> None:
        from google.cloud import firestore

        kwargs: dict[str, Any] = {}
        if project_id.strip():
            kwargs["project"] = project_id.strip()
        self._client = firestore.Client(**kwargs)
        self._collection_name = collection_name
        self._epub_collection_name = f"{collection_name}_epubs"
        self._users_collection_name = "users"

    def _users_col(self) -> Any:
        return self._client.collection(self._users_collection_name)

    def _archive_col(self, user_id: str) -> Any:
        if user_id == OWNER_UID:
            return self._client.collection(self._collection_name)
        return self._users_col().document(user_id).collection("archive")

    def _epub_col(self, user_id: str) -> Any:
        if user_id == OWNER_UID:
            return self._client.collection(self._epub_collection_name)
        return self._users_col().document(user_id).collection("epubs")

    def _doc_to_item(self, doc_id: str, data: dict[str, Any], user_id: str) -> ArchiveItem:
        return ArchiveItem(
            id=str(data.get("id") or doc_id),
            title=str(data.get("title") or "Untitled"),
            author=str(data.get("author") or "Unknown"),
            category=str(data.get("category") or "ARTICLE"),
            read_minutes=int(data.get("read_minutes") or 1),
            source_url=data.get("source_url"),
            source_type=str(data.get("source_type") or "url"),
            domain_label=str(data.get("domain_label") or "web"),
            badge_label=str(data.get("badge_label") or "WEB"),
            extraction_method=str(data.get("extraction_method") or ""),
            cover_embedded=bool(data.get("cover_embedded", False)),
            cover_sketch_idea=str(data.get("cover_sketch_idea") or ""),
            kindle_email=str(data.get("kindle_email") or ""),
            sent_at=str(data.get("sent_at") or ""),
            cover_thumb_b64=data.get("cover_thumb_b64"),
            has_epub=bool(data.get("has_epub", False)),
            epub_filename=data.get("epub_filename"),
            user_id=str(data.get("user_id") or user_id),
            summary=str(data.get("summary") or ""),
        )

    def _save_sync(
        self, item: ArchiveItem, epub_bytes: bytes | None, user_id: str
    ) -> ArchiveItem:
        item.user_id = user_id
        if epub_bytes and len(epub_bytes) <= MAX_STORED_EPUB_BYTES:
            fname = item.epub_filename or f"{item.title}.epub"
            try:
                self._epub_col(user_id).document(item.id).set(
                    {
                        "id": item.id,
                        "filename": fname,
                        "epub_bytes": epub_bytes,
                        "sent_at": item.sent_at,
                    }
                )
                item.has_epub = True
                item.epub_filename = fname
            except Exception as exc:
                logger.warning("Failed to persist EPUB bytes for %s: %s", item.id, exc)
                item.has_epub = False
        elif epub_bytes:
            logger.info(
                "EPUB for %s is %d bytes (> %d limit); storing metadata without raw EPUB.",
                item.id,
                len(epub_bytes),
                MAX_STORED_EPUB_BYTES,
            )
            item.has_epub = False

        self._archive_col(user_id).document(item.id).set(asdict(item))
        return item

    def _list_sync(self, limit: int, user_id: str) -> list[dict[str, Any]]:
        from google.cloud import firestore

        query = (
            self._archive_col(user_id)
            .order_by("sent_at", direction=firestore.Query.DESCENDING)
            .limit(limit)
        )
        results: list[dict[str, Any]] = []
        for snap in query.stream():
            data = snap.to_dict() or {}
            item = self._doc_to_item(snap.id, data, user_id)
            results.append(item.to_public_dict())
        return results

    def _get_sync(self, item_id: str, user_id: str) -> ArchiveItem | None:
        snap = self._archive_col(user_id).document(item_id).get()
        if not snap.exists:
            return None
        return self._doc_to_item(snap.id, snap.to_dict() or {}, user_id)

    def _get_epub_sync(self, item_id: str, user_id: str) -> tuple[bytes, str] | None:
        snap = self._epub_col(user_id).document(item_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        raw = data.get("epub_bytes")
        if not isinstance(raw, (bytes, bytearray)) or not raw:
            return None
        filename = str(data.get("filename") or f"{item_id}.epub")
        return bytes(raw), filename

    def _delete_sync(self, item_id: str, user_id: str) -> bool:
        ref = self._archive_col(user_id).document(item_id)
        snap = ref.get()
        if not snap.exists:
            return False
        ref.delete()
        try:
            self._epub_col(user_id).document(item_id).delete()
        except Exception as exc:
            logger.warning("Failed to delete archived EPUB doc %s: %s", item_id, exc)
        return True

    def _doc_to_user(self, uid: str, d: dict[str, Any]) -> UserProfile:
        raw_style = str(d.get("cover_style") or "sketch").strip().lower()
        cover_style = raw_style if raw_style in VALID_USER_COVER_STYLES else "sketch"
        return UserProfile(
            uid=str(d.get("uid") or uid),
            provider=str(d.get("provider") or "apple"),
            email=str(d.get("email") or ""),
            display_name=str(d.get("display_name") or ""),
            kindle_email=str(d.get("kindle_email") or ""),
            onboarding_completed=bool(d.get("onboarding_completed", False)),
            created_at=str(d.get("created_at") or ""),
            cover_style=cover_style,
            daily_used=int(d.get("daily_used") or 0),
            daily_date=str(d.get("daily_date") or ""),
            monthly_used=int(d.get("monthly_used") or 0),
            monthly_key=str(d.get("monthly_key") or ""),
            total_books=int(d.get("total_books") or 0),
            apns_device_token=str(d.get("apns_device_token") or ""),
            live_activity_start_token=str(d.get("live_activity_start_token") or ""),
            personal_sender_email=str(d.get("personal_sender_email") or "").strip().lower(),
            sender_delivery_warning=str(d.get("sender_delivery_warning") or ""),
        )

    def _get_user_sync(self, uid: str) -> UserProfile | None:
        snap = self._users_col().document(uid).get()
        if not snap.exists:
            return None
        return self._doc_to_user(uid, snap.to_dict() or {})

    def _get_user_by_sender_sync(self, sender_email: str) -> UserProfile | None:
        target = (sender_email or "").strip().lower()
        if not target:
            return None
        query = (
            self._users_col()
            .where("personal_sender_email", "==", target)
            .limit(1)
        )
        for snap in query.stream():
            return self._doc_to_user(snap.id, snap.to_dict() or {})
        return None

    def _save_user_sync(self, profile: UserProfile) -> UserProfile:
        if profile.personal_sender_email:
            profile.personal_sender_email = profile.personal_sender_email.strip().lower()
        self._users_col().document(profile.uid).set(asdict(profile), merge=True)
        return profile

    def _check_and_consume_quota_sync(
        self, profile: UserProfile, settings: Settings
    ) -> tuple[bool, str | None, dict[str, Any]]:
        today = utc_today_key()
        month = utc_month_key()
        stored = self._get_user_sync(profile.uid) or profile
        is_unlimited = stored.is_unlimited_account(settings)
        daily = stored.daily_used if stored.daily_date == today else 0
        monthly = stored.monthly_used if stored.monthly_key == month else 0

        global_ref = self._client.collection("system").document("quota_daily")
        if not is_unlimited:
            g_snap = global_ref.get()
            g_data = g_snap.to_dict() if g_snap.exists else {}
            g_used = int(g_data.get("count") or 0) if g_data.get("date") == today else 0
            if settings.global_daily_limit > 0 and g_used >= settings.global_daily_limit:
                return (
                    False,
                    "SimpleInk's daily beta press capacity has been reached. Please try again tomorrow!",
                    stored.usage_dict(settings),
                )
            if settings.user_daily_limit > 0 and daily >= settings.user_daily_limit:
                return (
                    False,
                    f"Daily beta limit reached ({daily}/{settings.user_daily_limit} books today). Resets at UTC midnight.",
                    stored.usage_dict(settings),
                )
            if settings.user_monthly_limit > 0 and monthly >= settings.user_monthly_limit:
                return (
                    False,
                    f"Monthly beta limit reached ({monthly}/{settings.user_monthly_limit} books this month).",
                    stored.usage_dict(settings),
                )
            global_ref.set({"date": today, "count": g_used + 1})

        stored.daily_date = today
        stored.daily_used = daily + 1
        stored.monthly_key = month
        stored.monthly_used = monthly + 1
        stored.total_books = stored.total_books + 1
        self._save_user_sync(stored)

        profile.daily_date = stored.daily_date
        profile.daily_used = stored.daily_used
        profile.monthly_key = stored.monthly_key
        profile.monthly_used = stored.monthly_used
        profile.total_books = stored.total_books
        return True, None, stored.usage_dict(settings)

    def _refund_quota_sync(self, profile: UserProfile) -> None:
        today = utc_today_key()
        month = utc_month_key()
        stored = self._get_user_sync(profile.uid)
        if stored is None:
            return
        if stored.daily_date == today and stored.daily_used > 0:
            stored.daily_used -= 1
        if stored.monthly_key == month and stored.monthly_used > 0:
            stored.monthly_used -= 1
        if stored.total_books > 0:
            stored.total_books -= 1
        self._save_user_sync(stored)

        if stored.uid != OWNER_UID:
            global_ref = self._client.collection("system").document("quota_daily")
            g_snap = global_ref.get()
            if g_snap.exists:
                g_data = g_snap.to_dict() or {}
                if g_data.get("date") == today and int(g_data.get("count") or 0) > 0:
                    global_ref.set({"date": today, "count": int(g_data["count"]) - 1})

        profile.daily_used = stored.daily_used
        profile.monthly_used = stored.monthly_used
        profile.total_books = stored.total_books

    def _delete_user_sync(self, uid: str) -> None:
        for snap in self._archive_col(uid).stream():
            snap.reference.delete()
        for snap in self._epub_col(uid).stream():
            snap.reference.delete()
        if uid != OWNER_UID:
            self._users_col().document(uid).delete()

    async def save_item(
        self,
        item: ArchiveItem,
        epub_bytes: bytes | None = None,
        *,
        user_id: str | None = None,
    ) -> ArchiveItem:
        uid = user_id or item.user_id or OWNER_UID
        return await asyncio.to_thread(self._save_sync, item, epub_bytes, uid)

    async def list_items(self, limit: int = 100, *, user_id: str = OWNER_UID) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_sync, limit, user_id)

    async def get_cover_bytes(self, item_id: str, *, user_id: str = OWNER_UID) -> bytes | None:
        item = await self.get_item(item_id, user_id=user_id)
        if not item or not item.cover_thumb_b64:
            return None
        return base64.b64decode(item.cover_thumb_b64)

    async def get_epub(self, item_id: str, *, user_id: str = OWNER_UID) -> tuple[bytes, str] | None:
        return await asyncio.to_thread(self._get_epub_sync, item_id, user_id)

    async def get_item(self, item_id: str, *, user_id: str = OWNER_UID) -> ArchiveItem | None:
        return await asyncio.to_thread(self._get_sync, item_id, user_id)

    async def delete_item(self, item_id: str, *, user_id: str = OWNER_UID) -> bool:
        return await asyncio.to_thread(self._delete_sync, item_id, user_id)

    async def get_user_profile(self, uid: str) -> UserProfile | None:
        return await asyncio.to_thread(self._get_user_sync, uid)

    async def get_user_by_personal_sender_email(self, sender_email: str) -> UserProfile | None:
        return await asyncio.to_thread(self._get_user_by_sender_sync, sender_email)

    async def save_user_profile(self, profile: UserProfile) -> UserProfile:
        return await asyncio.to_thread(self._save_user_sync, profile)

    async def delete_user_account(self, uid: str) -> None:
        await asyncio.to_thread(self._delete_user_sync, uid)

    async def check_and_consume_quota(
        self,
        profile: UserProfile,
        settings: Settings,
    ) -> tuple[bool, str | None, dict[str, Any]]:
        return await asyncio.to_thread(self._check_and_consume_quota_sync, profile, settings)

    def _jobs_col(self) -> Any:
        return self._client.collection("press_jobs")

    def _doc_to_job(self, doc_id: str, d: dict[str, Any]) -> PressJob:
        return PressJob(
            id=str(d.get("id") or doc_id),
            user_id=str(d.get("user_id") or OWNER_UID),
            status=str(d.get("status") or "queued"),
            stage=str(d.get("stage") or "ingesting"),
            progress=float(d.get("progress") or 0.0),
            headline=str(d.get("headline") or ""),
            title=str(d.get("title") or ""),
            author=str(d.get("author") or ""),
            source_url=d.get("source_url"),
            raw_text=d.get("raw_text"),
            image_b64=d.get("image_b64"),
            image_content_type=d.get("image_content_type"),
            image_filename=d.get("image_filename"),
            title_hint=d.get("title_hint"),
            kindle_email=str(d.get("kindle_email") or ""),
            cover_mode=str(d.get("cover_mode") or "sketch"),
            live_activity_token=str(d.get("live_activity_token") or ""),
            apns_device_token=str(d.get("apns_device_token") or ""),
            error_detail=str(d.get("error_detail") or ""),
            item_id=str(d.get("item_id") or ""),
            item_dict=d.get("item_dict"),
            created_at=str(d.get("created_at") or ""),
            updated_at=str(d.get("updated_at") or ""),
        )

    def _save_job_sync(self, job: PressJob) -> PressJob:
        payload = asdict(job)
        # Never exceed Firestore 1 MiB limit if raw_text/image_b64 is huge once finished
        if job.status in {"done", "failed"}:
            payload["raw_text"] = None
            payload["image_b64"] = None
        self._jobs_col().document(job.id).set(payload, merge=True)
        return job

    def _get_job_sync(self, job_id: str) -> PressJob | None:
        snap = self._jobs_col().document(job_id).get()
        if not snap.exists:
            return None
        return self._doc_to_job(snap.id, snap.to_dict() or {})

    def _list_jobs_sync(self, user_id: str, limit: int) -> list[dict[str, Any]]:
        query = self._jobs_col().where("user_id", "==", user_id).limit(limit * 2)
        jobs = [self._doc_to_job(s.id, s.to_dict() or {}) for s in query.stream()]
        jobs.sort(key=lambda x: x.created_at, reverse=True)
        return [j.to_public_dict() for j in jobs[:limit]]

    async def refund_quota(self, profile: UserProfile) -> None:
        await asyncio.to_thread(self._refund_quota_sync, profile)

    async def save_job(self, job: PressJob) -> PressJob:
        return await asyncio.to_thread(self._save_job_sync, job)

    async def get_job(self, job_id: str) -> PressJob | None:
        return await asyncio.to_thread(self._get_job_sync, job_id)

    def _waitlist_col(self) -> Any:
        return self._client.collection("waitlist")

    def _add_waitlist_sync(self, email: str, note: str) -> tuple[int, bool]:
        key = email.strip().lower()
        ref = self._waitlist_col().document(key)
        snap = ref.get()
        created = not snap.exists
        if created:
            ref.set(
                {
                    "email": key,
                    "note": note.strip()[:280],
                    "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
            )
        total = sum(1 for _ in self._waitlist_col().stream())
        return total, created

    def _count_waitlist_sync(self) -> int:
        return sum(1 for _ in self._waitlist_col().stream())

    async def list_jobs(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_jobs_sync, user_id, limit)

    async def add_waitlist_entry(self, email: str, note: str = "") -> tuple[int, bool]:
        return await asyncio.to_thread(self._add_waitlist_sync, email, note)

    async def count_waitlist_entries(self) -> int:
        return await asyncio.to_thread(self._count_waitlist_sync)


_store_lock = threading.Lock()
_cached_store: ArchiveStore | None = None
_cached_key: tuple[str, str, str] | None = None


def get_archive_store(settings: Settings) -> ArchiveStore:
    """Return a cached ArchiveStore instance based on settings.archive_backend."""
    global _cached_store, _cached_key

    backend = (settings.archive_backend or "auto").strip().lower()
    cache_key = (backend, settings.firestore_collection, settings.gcp_project_id)

    with _store_lock:
        if _cached_store is not None and _cached_key == cache_key:
            return _cached_store

        store: ArchiveStore
        if backend == "none":
            store = NullArchiveStore()
        elif backend == "memory":
            store = MemoryArchiveStore()
        elif backend == "firestore":
            store = FirestoreArchiveStore(
                collection_name=settings.firestore_collection,
                project_id=settings.gcp_project_id,
            )
        else:
            on_cloud_run = bool(os.getenv("K_SERVICE"))
            has_explicit_creds = bool(
                os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or settings.gcp_project_id.strip()
            )
            if on_cloud_run or has_explicit_creds:
                try:
                    store = FirestoreArchiveStore(
                        collection_name=settings.firestore_collection,
                        project_id=settings.gcp_project_id,
                    )
                    logger.info(
                        "Initialized FirestoreArchiveStore (collection=%s).",
                        settings.firestore_collection,
                    )
                except Exception as exc:
                    logger.warning(
                        "Could not initialize Firestore (%s); falling back to MemoryArchiveStore.",
                        exc,
                    )
                    store = MemoryArchiveStore()
            else:
                store = MemoryArchiveStore()

        _cached_store = store
        _cached_key = cache_key
        return store


def reset_archive_store_cache() -> None:
    """Clear the cached ArchiveStore (useful in unit tests)."""
    global _cached_store, _cached_key
    with _store_lock:
        _cached_store = None
        _cached_key = None
