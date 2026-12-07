"""Multi-user authentication: Sign in with Apple, Sign in with Google, and stateless session JWTs."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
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


VALID_USER_COVER_STYLES = {"sketch", "woodcut", "minimal"}

SENDER_HANDLE_MIN_LEN = 3
SENDER_HANDLE_MAX_LEN = 24
_SENDER_HANDLE_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,22}[a-z0-9])$")
RESERVED_SENDER_HANDLES = frozenset(
    {
        "postmaster",
        "abuse",
        "mailer-daemon",
        "hostmaster",
        "webmaster",
        "noreply",
        "no-reply",
        "bounce",
        "bounces",
    }
)

# Curated pool of iconic readers, authors, scientists, and bright thinkers for
# pseudonymous per-user @mail.simpleink.app sender addresses (e.g. hamilton@mail.simpleink.app).
BRIGHT_THINKER_HANDLES: tuple[str, ...] = (
    "hamilton", "feynman", "lovelace", "turing", "austen", "borges", "curie", "darwin",
    "galileo", "kepler", "newton", "einstein", "tesla", "hopper", "shannon", "noether",
    "ramanujan", "euler", "gauss", "hypatia", "socrates", "seneca", "aurelius", "plato",
    "aristotle", "confucius", "voltaire", "spinoza", "descartes", "pascal", "leibniz", "kant",
    "hume", "locke", "montaigne", "franklin", "douglass", "twain", "melville", "emerson",
    "thoreau", "whitman", "dickinson", "poe", "shelley", "bronte", "woolf", "joyce",
    "orwell", "huxley", "tolkien", "verne", "wells", "asimov", "clarke", "leguin",
    "butler", "bradbury", "vonnegut", "hemingway", "steinbeck", "baldwin", "morrison", "angelou",
    "marquez", "kafka", "camus", "tolstoy", "chekhov", "nabokov", "dumas", "hugo",
    "cervantes", "dante", "homer", "virgil", "ovid", "sappho", "shakespeare", "milton",
    "chaucer", "wilde", "doyle", "christie", "sagan", "hawking", "goodall", "carson",
    "mendel", "pasteur", "fleming", "faraday", "maxwell", "bohr", "heisenberg", "dirac",
    "planck", "hubble", "rubin", "lamarr", "babbage", "knuth", "dijkstra", "ritchie",
    "munger", "keynes", "davinci", "gutenberg", "alhazen", "avicenna", "rumi", "basho",
    "murasaki", "tagore", "miyazaki", "calvino", "eco", "murakami", "pratchett", "adams",
    "archimedes", "euclid", "fermat", "fibonacci", "erasmus", "carroll", "stevenson", "conrad",
)

READER_HANDLE_ADJECTIVES: tuple[str, ...] = (
    "curious", "bookish", "quiet", "clever", "sleepy", "midnight", "paperback", "inked",
    "nocturnal", "witty", "wandering", "pensive", "caffeinated", "marginal", "vellum", "folio",
    "letterpress", "serif", "footnote", "chapter", "unbound", "annotated", "dogeared", "fireside",
    "rainy", "espresso", "library", "archival", "monochrome", "sketchbook", "notebook", "pocket",
    "vintage", "errant", "lucid", "candid", "bright", "keen", "agile", "nimble",
)


def utc_today_key() -> str:
    """Return current UTC calendar day string YYYY-MM-DD."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def utc_month_key() -> str:
    """Return current UTC calendar month string YYYY-MM."""
    return datetime.now(timezone.utc).strftime("%Y-%m")


def validate_sender_handle(raw_handle: str) -> str:
    """Validate and normalize a custom per-user sender handle (3-24 lowercase alphanumeric + hyphen chars)."""
    handle = (raw_handle or "").strip().lower()
    if len(handle) < SENDER_HANDLE_MIN_LEN or len(handle) > SENDER_HANDLE_MAX_LEN:
        raise ValueError(
            f"Sender handle must be between {SENDER_HANDLE_MIN_LEN} and {SENDER_HANDLE_MAX_LEN} characters."
        )
    if "--" in handle or not _SENDER_HANDLE_RE.match(handle):
        raise ValueError(
            "Sender handle may only contain lowercase letters, numbers, and single hyphens, "
            "and must start and end with a letter or number."
        )
    if handle in RESERVED_SENDER_HANDLES:
        raise ValueError("That sender handle is reserved. Please choose another.")
    return handle


def generate_personal_sender_email(
    uid: str,
    display_name: str = "",
    email: str = "",
    domain: str = "",
    *,
    attempt: int = 0,
) -> str:
    """Derive a collision-safe bright-thinker sender address like 'hamilton@mail.simpleink.app'.

    - Attempts 0..7: bare bright-thinker handle (e.g. 'feynman@mail.simpleink.app').
    - Attempts 8..23: witty bookish adjective + thinker (e.g. 'curious-feynman@mail.simpleink.app').
    - Attempt 24+: thinker + short hex suffix for unbounded scale.
    """
    clean_domain = (domain or "").strip().lower().lstrip("@")
    if not clean_domain:
        return ""

    # Use deterministic digest keyed only on uid (never leaks personal name/email into the handle)
    digest = hashlib.sha256(f"simpleink-thinker:{uid}".encode("utf-8")).digest()
    base_idx = int.from_bytes(digest[:4], "big") % len(BRIGHT_THINKER_HANDLES)
    adj_base_idx = int.from_bytes(digest[4:8], "big") % len(READER_HANDLE_ADJECTIVES)

    # 37 is coprime with 128, so stepping by 37 explores distinct thinkers without repeating.
    thinker_idx = (base_idx + max(0, attempt) * 37) % len(BRIGHT_THINKER_HANDLES)
    thinker = BRIGHT_THINKER_HANDLES[thinker_idx]

    if attempt < 8:
        handle = thinker
    elif attempt < 24:
        adj_idx = (adj_base_idx + (attempt - 8) * 13) % len(READER_HANDLE_ADJECTIVES)
        adjective = READER_HANDLE_ADJECTIVES[adj_idx]
        candidate = f"{adjective}-{thinker}"
        if len(candidate) <= SENDER_HANDLE_MAX_LEN:
            handle = candidate
        else:
            suffix = hashlib.sha256(f"simpleink-thinker:{uid}:{attempt}".encode("utf-8")).hexdigest()[:4]
            handle = f"{thinker}-{suffix}"
    else:
        suffix = hashlib.sha256(f"simpleink-thinker:{uid}:{attempt}".encode("utf-8")).hexdigest()[:4]
        handle = f"{thinker}-{suffix}"

    return f"{handle}@{clean_domain}"


@dataclass
class UserProfile:
    """Per-user SimpleInk account settings & quota counters stored in Firestore."""

    uid: str
    provider: str  # "owner" | "apple" | "google" | "reviewer"
    email: str = ""
    display_name: str = ""
    kindle_email: str = ""
    onboarding_completed: bool = False
    created_at: str = ""
    cover_style: str = "sketch"  # "sketch" | "woodcut" | "minimal"
    daily_used: int = 0
    daily_date: str = ""
    monthly_used: int = 0
    monthly_key: str = ""
    total_books: int = 0
    apns_device_token: str = ""
    live_activity_start_token: str = ""
    personal_sender_email: str = ""
    sender_delivery_warning: str = ""

    def resolve_sender_email(self, settings: Settings | None = None, fallback: str = "") -> str:
        """Return the user's personalized @mail.simpleink.app sender if domain is configured, else fallback."""
        domain = (settings.sender_email_domain if settings else "").strip().lower().lstrip("@")
        if domain:
            if self.personal_sender_email and self.personal_sender_email.strip().lower().endswith(f"@{domain}"):
                self.personal_sender_email = self.personal_sender_email.strip().lower()
                return self.personal_sender_email
            generated = generate_personal_sender_email(
                self.uid,
                display_name=self.display_name,
                email=self.email,
                domain=domain,
            )
            self.personal_sender_email = generated
            return generated
        return fallback or (settings.effective_sender_email if settings else "")

    def is_unlimited_account(self, settings: Settings | None = None) -> bool:
        """Return True if this user is the owner or on the UNLIMITED_EMAILS whitelist."""
        if self.uid == "owner":
            return True
        if settings is not None and self.email:
            normalized = Settings.normalize_email_for_whitelist(self.email)
            if normalized in settings.unlimited_email_set:
                return True
        return False

    def usage_dict(self, settings: Settings | None = None) -> dict[str, Any]:
        """Return live quota/usage metrics with automatic UTC day/month rollover."""
        today = utc_today_key()
        month = utc_month_key()
        effective_daily = self.daily_used if self.daily_date == today else 0
        effective_monthly = self.monthly_used if self.monthly_key == month else 0
        is_unlimited = self.is_unlimited_account(settings)
        daily_limit = (settings.user_daily_limit if settings else 5) if not is_unlimited else 0
        monthly_limit = (settings.user_monthly_limit if settings else 20) if not is_unlimited else 0
        return {
            "daily_used": effective_daily,
            "daily_limit": daily_limit,
            "monthly_used": effective_monthly,
            "monthly_limit": monthly_limit,
            "total_books": self.total_books,
            "is_unlimited": is_unlimited,
            "plan": "owner" if is_unlimited else "beta",
        }

    def to_public_dict(
        self,
        *,
        sender_email: str = "",
        settings: Settings | None = None,
    ) -> dict[str, Any]:
        style = (self.cover_style or "sketch").strip().lower()
        if style not in VALID_USER_COVER_STYLES:
            style = "sketch"
        domain = (settings.sender_email_domain if settings else "").strip().lower().lstrip("@")
        sender_domain_configured = bool(domain)
        effective_sender = self.resolve_sender_email(settings, fallback=sender_email)
        if sender_domain_configured:
            personal_sender = (
                self.personal_sender_email.strip().lower()
                if self.personal_sender_email.strip().lower().endswith(f"@{domain}")
                else ""
            )
        else:
            personal_sender = "" if settings is not None else (self.personal_sender_email or "").strip().lower()
        return {
            "uid": self.uid,
            "provider": self.provider,
            "email": self.email,
            "display_name": self.display_name,
            "kindle_email": self.kindle_email,
            "onboarding_completed": self.onboarding_completed,
            "created_at": self.created_at,
            "sender_email": effective_sender,
            "personal_sender_email": personal_sender,
            "sender_domain_configured": sender_domain_configured,
            "sender_delivery_warning": self.sender_delivery_warning or "",
            "cover_style": style,
            "push_registered": bool(self.apns_device_token),
            "usage": self.usage_dict(settings),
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

    raw_ids = [
        *(settings.google_oauth_client_id or "").split(","),
        *(settings.google_web_client_id or "").split(","),
    ]
    allowed = list(dict.fromkeys(cid.strip() for cid in raw_ids if cid.strip()))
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
