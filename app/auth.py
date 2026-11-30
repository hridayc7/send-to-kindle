"""Multi-user authentication: Sign in with Apple, Sign in with Google, and stateless session JWTs."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm

from app.config import Settings

logger = logging.getLogger(__name__)

APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"
APPLE_ISSUER = "https://appleid.apple.com"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 90  # 90 days

_apple_jwks_cache: tuple[float, list[dict[str, Any]]] | None = None
_APPLE_JWKS_TTL = 60 * 60 * 6  # 6 hours


class AuthError(RuntimeError):
    """Raised when an identity token or session JWT fails verification."""


@dataclass
class UserProfile:
    """Per-user InkStill account settings stored in Firestore."""

    uid: str
    provider: str  # "owner" | "apple" | "google"
    email: str = ""
    display_name: str = ""
    kindle_email: str = ""
    onboarding_completed: bool = False
    created_at: str = ""

    def to_public_dict(self, *, sender_email: str = "") -> dict[str, Any]:
        return {
            "uid": self.uid,
            "provider": self.provider,
            "email": self.email,
            "display_name": self.display_name,
            "kindle_email": self.kindle_email,
            "onboarding_completed": self.onboarding_completed,
            "created_at": self.created_at,
            "sender_email": sender_email,
        }


def effective_jwt_secret(settings: Settings) -> str:
    """Derive a dedicated HS256 signing secret from JWT_SECRET or API_KEY."""
    base = (settings.jwt_secret or settings.api_key or "").strip()
    if not base:
        raise AuthError("Server authentication secret is not configured.")
    return hmac.new(
        base.encode("utf-8"),
        b"inkstill-jwt-signing-key-v1",
        hashlib.sha256,
    ).hexdigest()


def issue_session_jwt(profile: UserProfile, settings: Settings) -> str:
    """Issue a signed HS256 session JWT for an authenticated InkStill user."""
    now = int(time.time())
    payload = {
        "sub": profile.uid,
        "provider": profile.provider,
        "iat": now,
        "exp": now + SESSION_TTL_SECONDS,
    }
    return jwt.encode(payload, effective_jwt_secret(settings), algorithm="HS256")


def verify_session_jwt(token: str, settings: Settings) -> dict[str, Any]:
    """Verify and decode an InkStill HS256 session JWT."""
    try:
        decoded = jwt.decode(
            token,
            effective_jwt_secret(settings),
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        return dict(decoded)
    except jwt.PyJWTError as exc:
        raise AuthError(f"Invalid or expired session token: {exc}") from exc


async def _fetch_apple_jwks(*, force_refresh: bool = False) -> list[dict[str, Any]]:
    """Fetch and cache Apple's public signing keys."""
    global _apple_jwks_cache
    now = time.time()
    if not force_refresh and _apple_jwks_cache is not None:
        cached_at, keys = _apple_jwks_cache
        if now - cached_at < _APPLE_JWKS_TTL and keys:
            return keys

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(APPLE_JWKS_URL)
        resp.raise_for_status()
        data = resp.json()

    keys = data.get("keys") or []
    if not isinstance(keys, list) or not keys:
        raise AuthError("Apple JWKS endpoint returned no keys.")
    _apple_jwks_cache = (now, keys)
    return keys


async def verify_apple_identity_token(
    identity_token: str,
    settings: Settings,
) -> dict[str, str]:
    """Verify a Sign in with Apple RS256 identityToken against Apple's public JWKS."""
    token = (identity_token or "").strip()
    if not token:
        raise AuthError("Missing Apple identity token.")

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise AuthError(f"Malformed Apple token header: {exc}") from exc

    kid = header.get("kid")
    alg = header.get("alg", "RS256")
    if not kid:
        raise AuthError("Apple token header is missing key ID (kid).")

    keys = await _fetch_apple_jwks(force_refresh=False)
    jwk_dict = next((k for k in keys if k.get("kid") == kid), None)
    if jwk_dict is None:
        keys = await _fetch_apple_jwks(force_refresh=True)
        jwk_dict = next((k for k in keys if k.get("kid") == kid), None)
    if jwk_dict is None:
        raise AuthError("Could not match Apple signing key.")

    public_key = RSAAlgorithm.from_jwk(jwk_dict)
    allowed_audiences = list(
        dict.fromkeys(
            a.strip()
            for a in (settings.apple_bundle_id, "com.hridayc.inkpress", "com.hridayc.SendToKindle")
            if a and a.strip()
        )
    )

    try:
        claims = jwt.decode(
            token,
            key=public_key,
            algorithms=[alg],
            audience=allowed_audiences,
            issuer=APPLE_ISSUER,
        )
    except jwt.PyJWTError as exc:
        raise AuthError(f"Apple identity token verification failed: {exc}") from exc

    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise AuthError("Apple token is missing subject (sub).")

    return {
        "uid": f"apple_{hashlib.sha256(sub.encode('utf-8')).hexdigest()[:24]}",
        "email": str(claims.get("email") or "").strip(),
    }


def _verify_google_token_sync(id_token_str: str, allowed_client_ids: list[str]) -> dict[str, Any]:
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token as google_id_token

    request = google_requests.Request()
    last_exc: Exception | None = None
    for client_id in allowed_client_ids:
        try:
            claims = google_id_token.verify_oauth2_token(id_token_str, request, audience=client_id)
            return dict(claims)
        except Exception as exc:
            last_exc = exc
    raise AuthError(f"Google ID token verification failed: {last_exc}")


async def verify_google_identity_token(
    id_token_str: str,
    settings: Settings,
) -> dict[str, str]:
    """Verify a Google Sign-In OIDC ID token against the configured OAuth Client ID."""
    token = (id_token_str or "").strip()
    if not token:
        raise AuthError("Missing Google ID token.")

    allowed = [
        cid.strip()
        for cid in (settings.google_oauth_client_id or "").split(",")
        if cid.strip()
    ]
    if not allowed:
        raise AuthError("Server GOOGLE_OAUTH_CLIENT_ID is not configured.")

    claims = await asyncio.to_thread(_verify_google_token_sync, token, allowed)
    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise AuthError("Google ID token is missing subject (sub).")

    return {
        "uid": f"google_{hashlib.sha256(sub.encode('utf-8')).hexdigest()[:24]}",
        "email": str(claims.get("email") or "").strip(),
        "display_name": str(claims.get("name") or "").strip(),
    }


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_owner_profile(settings: Settings) -> UserProfile:
    """Default profile for legacy X-API-Key / owner passphrase sessions."""
    return UserProfile(
        uid="owner",
        provider="owner",
        email=settings.effective_sender_email,
        display_name="Owner",
        kindle_email=settings.kindle_email,
        onboarding_completed=True,
        created_at="",
    )


def profile_to_dict(profile: UserProfile) -> dict[str, Any]:
    return asdict(profile)
