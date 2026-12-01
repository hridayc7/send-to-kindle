"""Apple Push Notification service (APNs) HTTP/2 client for Alerts and Live Activities."""

from __future__ import annotations

import base64
import logging
import time
from typing import Any

import httpx
import jwt

from app.config import Settings

logger = logging.getLogger(__name__)

APNS_PROD_HOST = "https://api.push.apple.com"
APNS_SANDBOX_HOST = "https://api.sandbox.push.apple.com"

# Cache signed APNs bearer JWT (valid up to 60 min per Apple docs; refresh every 45 min)
_apns_jwt_cache: tuple[str, float, str] | None = None
_APNS_JWT_TTL_SECONDS = 45 * 60


def is_apns_configured(settings: Settings) -> bool:
    """Return True when APNs key ID, team ID, and .p8 private key are configured."""
    return bool(
        settings.apns_key_id.strip()
        and settings.apns_team_id.strip()
        and settings.apns_private_key_b64.strip()
    )


def _decode_private_key(b64_or_pem: str) -> str:
    raw = b64_or_pem.strip()
    if raw.startswith("-----BEGIN"):
        return raw
    return base64.b64decode(raw).decode("utf-8")


def build_apns_jwt(settings: Settings) -> str:
    """Build or reuse a cached ES256 APNs provider token."""
    global _apns_jwt_cache
    now = time.time()
    cache_key = f"{settings.apns_key_id}:{settings.apns_team_id}"
    if _apns_jwt_cache is not None:
        cached_key, issued_at, token = _apns_jwt_cache
        if cached_key == cache_key and (now - issued_at) < _APNS_JWT_TTL_SECONDS:
            return token

    pem = _decode_private_key(settings.apns_private_key_b64)
    token = jwt.encode(
        {"iss": settings.apns_team_id.strip(), "iat": int(now)},
        pem,
        algorithm="ES256",
        headers={"alg": "ES256", "kid": settings.apns_key_id.strip()},
    )
    _apns_jwt_cache = (cache_key, now, token)
    return token


async def _post_apns(
    settings: Settings,
    *,
    device_token: str,
    push_type: str,
    topic: str,
    payload: dict[str, Any],
    priority: str = "10",
) -> bool:
    """Deliver an HTTP/2 push to APNs, auto-retrying opposite environment on BadDeviceToken."""
    clean_token = (device_token or "").strip()
    if not clean_token or not is_apns_configured(settings):
        return False

    try:
        bearer = build_apns_jwt(settings)
    except Exception as exc:
        logger.warning("Failed to sign APNs JWT: %s", exc)
        return False

    hosts = (
        [APNS_SANDBOX_HOST, APNS_PROD_HOST]
        if settings.apns_use_sandbox
        else [APNS_PROD_HOST, APNS_SANDBOX_HOST]
    )
    headers = {
        "authorization": f"bearer {bearer}",
        "apns-push-type": push_type,
        "apns-topic": topic,
        "apns-priority": priority,
    }

    try:
        async with httpx.AsyncClient(http2=True, timeout=10.0) as client:
            for idx, host in enumerate(hosts):
                url = f"{host}/3/device/{clean_token}"
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code == 200:
                    return True
                reason = ""
                try:
                    reason = str((resp.json() or {}).get("reason") or "")
                except Exception:
                    reason = resp.text[:160]
                # Retry opposite APNs environment on BadDeviceToken (e.g. TestFlight vs Xcode Debug)
                if resp.status_code == 400 and reason == "BadDeviceToken" and idx == 0:
                    continue
                logger.warning(
                    "APNs %s push failed (%s, host=%s): %s",
                    push_type,
                    resp.status_code,
                    host,
                    reason,
                )
                return False
    except Exception as exc:
        logger.warning("APNs %s push error: %s", push_type, exc)
        return False
    return False


async def send_live_activity_update(
    settings: Settings,
    push_token: str,
    *,
    event: str = "update",
    content_state: dict[str, Any],
    alert_title: str | None = None,
    alert_body: str | None = None,
    dismissal_after_seconds: int | None = None,
) -> bool:
    """Update or end an active iOS Live Activity on Lock Screen / Dynamic Island."""
    now = int(time.time())
    aps: dict[str, Any] = {
        "timestamp": now,
        "event": event,
        "content-state": content_state,
    }
    if event == "end" and dismissal_after_seconds is not None:
        aps["dismissal-date"] = now + dismissal_after_seconds
    if alert_title and alert_body:
        aps["alert"] = {"title": alert_title, "body": alert_body}

    topic = f"{settings.apple_bundle_id}.push-type.liveactivity"
    return await _post_apns(
        settings,
        device_token=push_token,
        push_type="liveactivity",
        topic=topic,
        payload={"aps": aps},
        priority="10",
    )


async def send_live_activity_start(
    settings: Settings,
    push_to_start_token: str,
    *,
    attributes: dict[str, Any],
    content_state: dict[str, Any],
    alert_title: str = "InkStill Press",
    alert_body: str = "Typesetting your edition…",
) -> bool:
    """Start an iOS 17.2+ Live Activity remotely via Push-to-Start (used by Share Extension)."""
    now = int(time.time())
    payload = {
        "aps": {
            "timestamp": now,
            "event": "start",
            "attributes-type": "InkStillPressAttributes",
            "attributes": attributes,
            "content-state": content_state,
            "alert": {"title": alert_title, "body": alert_body},
        }
    }
    topic = f"{settings.apple_bundle_id}.push-type.liveactivity"
    return await _post_apns(
        settings,
        device_token=push_to_start_token,
        push_type="liveactivity",
        topic=topic,
        payload=payload,
        priority="10",
    )


async def send_alert_notification(
    settings: Settings,
    device_token: str,
    *,
    title: str,
    body: str,
    item_id: str | None = None,
    job_id: str | None = None,
) -> bool:
    """Send a standard iOS push notification banner when a press job finishes or fails."""
    payload: dict[str, Any] = {
        "aps": {
            "alert": {"title": title, "body": body},
            "sound": "default",
        }
    }
    if item_id:
        payload["item_id"] = item_id
    if job_id:
        payload["job_id"] = job_id

    return await _post_apns(
        settings,
        device_token=device_token,
        push_type="alert",
        topic=settings.apple_bundle_id,
        payload=payload,
        priority="10",
    )
