"""Content ingestion for URLs (Jina Reader + Playwright fallback), raw text, and images."""

from __future__ import annotations

import base64
import json
import logging
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

X_DOMAINS = {
    "x.com",
    "www.x.com",
    "mobile.x.com",
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
}

LOGIN_WALL_PATTERNS = (
    r"log\s+in\s+to\s+(x|twitter|continue|view|read)",
    r"sign\s+in\s+to\s+(continue|view|read|x|twitter)",
    r"create\s+an?\s+account\s+to\s+(continue|read|view)",
    r"javascript\s+is\s+(not\s+available|disabled|required)",
    r"please\s+enable\s+(javascript|cookies)",
    r"verify\s+you\s+are\s+(human|not\s+a\s+robot)",
    r"checking\s+your\s+browser",
    r"just\s+a\s+moment\.\.\.",
    r"access\s+denied",
    r"403\s+forbidden",
    r"something\s+went\s+wrong\.\s*try\s+reloading",
    r"don['’]t\s+miss\s+what['’]s\s+happening",
    r"subscribe\s+to\s+continue\s+reading",
    r"enable\s+cookies\s+to\s+continue",
)

_LOGIN_WALL_REGEX = re.compile("|".join(LOGIN_WALL_PATTERNS), re.IGNORECASE)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


class IngestionError(RuntimeError):
    """Raised when input content cannot be ingested or extracted."""


@dataclass
class IngestedContent:
    """Normalized representation of user-submitted content ready for the LLM."""

    source_type: Literal["url", "text", "image"]
    extraction_method: str
    text: str | None = None
    image_bytes: bytes | None = None
    image_mime_type: str | None = None
    source_url: str | None = None
    title_hint: str | None = None


def is_x_url(url: str) -> bool:
    """Return True if the URL points to x.com or twitter.com."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in X_DOMAINS or host.endswith(".x.com") or host.endswith(".twitter.com")


def validate_url(url: str) -> str:
    """Validate and normalize an HTTP(S) URL."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise IngestionError(f"Invalid URL: {url!r}. Expected an http:// or https:// URL.")
    return cleaned


def _strip_jina_metadata_header(text: str) -> str:
    """Strip Jina Reader's top metadata lines when measuring real body length."""
    lines = text.strip().splitlines()
    body_lines: list[str] = []
    in_header = True
    for line in lines:
        if in_header and (
            line.startswith("Title:")
            or line.startswith("URL Source:")
            or line.startswith("Published Time:")
            or line.startswith("Markdown Content:")
            or not line.strip()
        ):
            continue
        in_header = False
        body_lines.append(line)
    return "\n".join(body_lines).strip()


def looks_like_login_wall_or_blocked(text: str, min_chars: int = 200) -> bool:
    """Heuristically detect failed, too-short, or login-wall/anti-bot extractions."""
    if not text or not text.strip():
        return True
    body = _strip_jina_metadata_header(text)
    if len(body) < min_chars:
        return True
    # Short-to-medium pages matching strong login-wall / bot-wall markers
    if len(body) < 2500 and _LOGIN_WALL_REGEX.search(body):
        return True
    return False


def _normalize_same_site(value: Any) -> str | None:
    """Normalize browser cookie sameSite values to Playwright's expected enum."""
    if not isinstance(value, str):
        return None
    mapping = {
        "strict": "Strict",
        "lax": "Lax",
        "none": "None",
        "no_restriction": "None",
        "unspecified": "Lax",
    }
    return mapping.get(value.strip().lower())


def _normalize_cookies(raw_data: Any) -> list[dict[str, Any]]:
    """Convert Playwright storage_state, cookie lists, or Cookie-Editor exports to Playwright cookies."""
    if isinstance(raw_data, dict) and isinstance(raw_data.get("cookies"), list):
        cookie_list = raw_data["cookies"]
    elif isinstance(raw_data, list):
        cookie_list = raw_data
    else:
        raise IngestionError("Cookies JSON must be a list of cookies or a storage_state object.")

    normalized: list[dict[str, Any]] = []
    for item in cookie_list:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        value = item.get("value")
        if not name or value is None:
            continue

        cookie: dict[str, Any] = {
            "name": str(name),
            "value": str(value),
            "path": str(item.get("path") or "/"),
        }
        if item.get("domain"):
            cookie["domain"] = str(item["domain"])
        elif item.get("url"):
            cookie["url"] = str(item["url"])
        else:
            continue

        if "httpOnly" in item:
            cookie["httpOnly"] = bool(item["httpOnly"])
        if "secure" in item:
            cookie["secure"] = bool(item["secure"])

        expires = item.get("expires", item.get("expirationDate"))
        if isinstance(expires, (int, float)) and expires > 0:
            cookie["expires"] = float(expires)

        same_site = _normalize_same_site(item.get("sameSite"))
        if same_site:
            cookie["sameSite"] = same_site

        normalized.append(cookie)
    return normalized


def load_cookies(settings: Settings) -> list[dict[str, Any]]:
    """Load browser cookies from X_COOKIES_B64 env var or cookies.json file."""
    if settings.x_cookies_b64.strip():
        raw_b64 = "".join(settings.x_cookies_b64.split())
        # Auto-pad base64 if trailing '=' padding was stripped
        padding = (-len(raw_b64)) % 4
        try:
            decoded = base64.b64decode(raw_b64 + ("=" * padding)).decode("utf-8")
            parsed = json.loads(decoded)
            cookies = _normalize_cookies(parsed)
            logger.info("Loaded %d cookies from X_COOKIES_B64.", len(cookies))
            return cookies
        except Exception as exc:
            logger.warning("Failed to decode X_COOKIES_B64: %s", exc)

    cookie_path = Path(settings.x_cookies_path)
    if cookie_path.is_file():
        try:
            parsed = json.loads(cookie_path.read_text(encoding="utf-8"))
            cookies = _normalize_cookies(parsed)
            logger.info("Loaded %d cookies from %s.", len(cookies), cookie_path)
            return cookies
        except Exception as exc:
            logger.warning("Failed to load cookies from %s: %s", cookie_path, exc)

    return []


async def fetch_via_jina(url: str, settings: Settings) -> str:
    """Fetch a URL's Markdown representation using Jina Reader (https://r.jina.ai/{url})."""
    base = settings.jina_reader_base_url.rstrip("/")
    target = f"{base}/{url}"
    headers = {
        "Accept": "text/markdown, text/plain;q=0.9",
        "User-Agent": DEFAULT_USER_AGENT,
    }
    if settings.jina_api_key:
        headers["Authorization"] = f"Bearer {settings.jina_api_key}"

    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=settings.http_timeout_seconds,
    ) as client:
        response = await client.get(target, headers=headers)
        response.raise_for_status()
        return response.text


async def fetch_with_playwright(url: str, settings: Settings) -> tuple[str, str | None]:
    """Render a URL in headless Chromium with optional saved cookies and extract readable text."""
    try:
        from playwright.async_api import TimeoutError as PlaywrightTimeoutError
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise IngestionError(
            "Playwright is not installed. Install it and run `playwright install chromium`."
        ) from exc

    cookies = load_cookies(settings)
    x_mode = is_x_url(url)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
            ],
        )
        try:
            context = await browser.new_context(
                user_agent=DEFAULT_USER_AGENT,
                viewport={"width": 1280, "height": 900},
                locale="en-US",
            )
            if cookies:
                await context.add_cookies(cookies)

            page = await context.new_page()
            await page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=settings.playwright_timeout_ms,
            )

            try:
                if x_mode:
                    await page.wait_for_selector(
                        'article[data-testid="tweet"]',
                        timeout=min(settings.playwright_timeout_ms, 15000),
                    )
                else:
                    await page.wait_for_load_state(
                        "networkidle",
                        timeout=min(settings.playwright_timeout_ms, 10000),
                    )
            except PlaywrightTimeoutError:
                logger.debug("Playwright secondary wait timed out for %s; continuing.", url)

            if x_mode:
                # Expand truncated long-form X posts / "Show more" buttons if present
                try:
                    show_more_buttons = page.locator('[data-testid="tweet-text-show-more-link"]')
                    count = await show_more_buttons.count()
                    for idx in range(min(count, 10)):
                        await show_more_buttons.nth(idx).click(timeout=2000)
                except Exception:
                    pass

                extracted = await page.evaluate(
                    """() => {
                        const tweets = Array.from(document.querySelectorAll('article[data-testid="tweet"]'));
                        if (tweets.length > 0) {
                            return tweets.map((tweet, i) => {
                                const user = tweet.querySelector('[data-testid="User-Name"]')?.innerText?.replace(/\\n+/g, ' ') || '';
                                const time = tweet.querySelector('time')?.getAttribute('datetime') || '';
                                const text = tweet.querySelector('[data-testid="tweetText"]')?.innerText || tweet.innerText || '';
                                return `--- Post ${i + 1} ---\\nAuthor: ${user}\\nTime: ${time}\\n\\n${text.trim()}`;
                            }).join('\\n\\n');
                        }
                        return document.body?.innerText || '';
                    }"""
                )
            else:
                extracted = await page.evaluate(
                    """() => {
                        const root = document.querySelector('article') || document.querySelector('main') || document.body;
                        return root ? root.innerText : '';
                    }"""
                )

            page_title = (await page.title()).strip() or None
            cleaned = (extracted or "").strip()
            if not cleaned:
                raise IngestionError(f"Playwright extracted empty content from {url}")
            return cleaned, page_title
        finally:
            await browser.close()


async def ingest_url(url: str, settings: Settings) -> IngestedContent:
    """Ingest a URL via Jina Reader, falling back to Playwright for X/Twitter or blocked/short pages."""
    clean_url = validate_url(url)

    if is_x_url(clean_url):
        logger.info("Detected X/Twitter URL (%s); using Playwright directly.", clean_url)
        text, title_hint = await fetch_with_playwright(clean_url, settings)
        return IngestedContent(
            source_type="url",
            extraction_method="playwright",
            text=text,
            source_url=clean_url,
            title_hint=title_hint,
        )

    jina_error: Exception | None = None
    try:
        jina_text = await fetch_via_jina(clean_url, settings)
        if not looks_like_login_wall_or_blocked(jina_text, min_chars=settings.min_extracted_chars):
            return IngestedContent(
                source_type="url",
                extraction_method="jina_reader",
                text=jina_text.strip(),
                source_url=clean_url,
            )
        logger.warning(
            "Jina Reader output for %s looked too short or blocked (%d chars); falling back to Playwright.",
            clean_url,
            len(jina_text),
        )
    except Exception as exc:
        jina_error = exc
        logger.warning(
            "Jina Reader failed for %s (%s); falling back to Playwright.",
            clean_url,
            exc,
        )

    try:
        pw_text, title_hint = await fetch_with_playwright(clean_url, settings)
    except Exception as pw_exc:
        if jina_error is not None:
            raise IngestionError(
                f"Both Jina Reader ({jina_error}) and Playwright ({pw_exc}) failed for {clean_url}"
            ) from pw_exc
        raise IngestionError(f"Playwright fallback failed for {clean_url}: {pw_exc}") from pw_exc

    return IngestedContent(
        source_type="url",
        extraction_method="playwright",
        text=pw_text,
        source_url=clean_url,
        title_hint=title_hint,
    )


def detect_image_mime_type(
    data: bytes,
    content_type: str | None = None,
    filename: str | None = None,
) -> str:
    """Determine image MIME type from header, magic bytes, or filename."""
    if content_type and content_type.startswith("image/"):
        return content_type.split(";")[0].strip().lower()

    # Check common magic bytes
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"

    if filename:
        guessed, _ = mimetypes.guess_type(filename)
        if guessed and guessed.startswith("image/"):
            return guessed

    return "image/jpeg"


def ingest_text(raw_text: str, title_hint: str | None = None) -> IngestedContent:
    """Ingest raw text directly."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise IngestionError("Provided text is empty.")
    return IngestedContent(
        source_type="text",
        extraction_method="raw_text",
        text=cleaned,
        title_hint=title_hint,
    )


def ingest_image(
    image_bytes: bytes,
    content_type: str | None = None,
    filename: str | None = None,
    title_hint: str | None = None,
) -> IngestedContent:
    """Ingest raw image bytes for multimodal LLM processing."""
    if not image_bytes:
        raise IngestionError("Uploaded image is empty.")
    mime_type = detect_image_mime_type(image_bytes, content_type=content_type, filename=filename)
    return IngestedContent(
        source_type="image",
        extraction_method="image_bytes",
        image_bytes=image_bytes,
        image_mime_type=mime_type,
        title_hint=title_hint,
    )


async def ingest_content(
    settings: Settings,
    *,
    url: str | None = None,
    text: str | None = None,
    image_bytes: bytes | None = None,
    image_content_type: str | None = None,
    image_filename: str | None = None,
    title_hint: str | None = None,
) -> IngestedContent:
    """Dispatch ingestion across image, URL, or raw text inputs."""
    if image_bytes:
        return ingest_image(
            image_bytes,
            content_type=image_content_type,
            filename=image_filename,
            title_hint=title_hint,
        )
    if url and url.strip():
        ingested = await ingest_url(url, settings)
        if title_hint and not ingested.title_hint:
            ingested.title_hint = title_hint
        return ingested
    if text and text.strip():
        return ingest_text(text, title_hint=title_hint)
    raise IngestionError("At least one of 'url', 'text', or 'image' must be provided.")
