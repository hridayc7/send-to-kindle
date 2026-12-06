"""Content ingestion for URLs (Jina Reader + Playwright fallback), raw text, and images."""

from __future__ import annotations

import base64
import ipaddress
import json
import logging
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urljoin, urlparse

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
    reference_image_bytes: bytes | None = None
    reference_image_mime: str | None = None


def is_x_url(url: str) -> bool:
    """Return True if the URL points to x.com or twitter.com."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in X_DOMAINS or host.endswith(".x.com") or host.endswith(".twitter.com")


_BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "instance-data",
}


def validate_url(url: str) -> str:
    """Validate and normalize an HTTP(S) URL, rejecting internal/private SSRF targets."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise IngestionError(f"Invalid URL: {url!r}. Expected an http:// or https:// URL.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in _BLOCKED_HOSTS or host.endswith((".local", ".internal", ".localhost")):
        raise IngestionError("Private or internal network URLs are not allowed.")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None and (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        raise IngestionError("Private or internal IP addresses are not allowed.")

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


_X_STATUS_RE = re.compile(
    r"/(?:(?P<user>[A-Za-z0-9_]+)/)?(?:web/)?(?:status|statuses|article)/(?P<status_id>\d+)",
    re.IGNORECASE,
)


def _format_fxtwitter_article(article: dict[str, Any]) -> str:
    """Convert an fxtwitter X Article payload (Draft.js blocks) into clean Markdown."""
    blocks = (article.get("content") or {}).get("blocks") or []
    lines: list[str] = []
    ordered_index = 0

    for block in blocks:
        if not isinstance(block, dict):
            continue
        btype = str(block.get("type") or "unstyled")
        text = str(block.get("text") or "").strip()
        if not text:
            ordered_index = 0
            continue

        if btype == "ordered-list-item":
            ordered_index += 1
            lines.append(f"{ordered_index}. {text}")
            continue

        ordered_index = 0
        if btype == "header-one":
            lines.append(f"# {text}")
        elif btype == "header-two":
            lines.append(f"## {text}")
        elif btype == "header-three":
            lines.append(f"### {text}")
        elif btype == "blockquote":
            lines.append(f"> {text}")
        elif btype == "unordered-list-item":
            lines.append(f"- {text}")
        elif btype == "code-block":
            lines.append(f"```\n{text}\n```")
        else:
            lines.append(text)

    if lines:
        return "\n\n".join(lines).strip()
    return str(article.get("preview_text") or "").strip()


async def fetch_via_fxtwitter(url: str, settings: Settings) -> tuple[str, str | None]:
    """Fetch an X/Twitter post or X Article via the public FixTweet API (no cookies required)."""
    parsed = urlparse(url)
    match = _X_STATUS_RE.search(parsed.path or "")
    if not match:
        raise IngestionError(f"Could not extract X/Twitter status ID from {url}")

    user = match.group("user") or "i"
    status_id = match.group("status_id")
    api_url = f"https://api.fxtwitter.com/{user}/status/{status_id}"

    headers = {
        "Accept": "application/json",
        "User-Agent": DEFAULT_USER_AGENT,
    }
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=settings.http_timeout_seconds,
    ) as client:
        response = await client.get(api_url, headers=headers)
        response.raise_for_status()
        payload = response.json()

    tweet = payload.get("tweet")
    if not isinstance(tweet, dict):
        raise IngestionError(f"FixTweet API returned no tweet payload for {url}")

    author_obj = tweet.get("author") or {}
    author_name = str(author_obj.get("name") or "").strip()
    screen_name = str(author_obj.get("screen_name") or "").strip()
    author_label = f"{author_name} (@{screen_name})" if author_name and screen_name else (author_name or screen_name)
    created_at = str(tweet.get("created_at") or "").strip()

    parts: list[str] = []
    title_hint: str | None = None

    if author_label:
        parts.append(f"Author: {author_label}")
    if created_at:
        parts.append(f"Published: {created_at}")

    article = tweet.get("article")
    if isinstance(article, dict) and article:
        art_title = str(article.get("title") or "").strip()
        if art_title:
            title_hint = art_title
            parts.append(f"Title: {art_title}")
        art_body = _format_fxtwitter_article(article)
        if art_body:
            parts.append(art_body)

    tweet_text = str(tweet.get("text") or "").strip()
    if tweet_text:
        parts.append(tweet_text)

    quote = tweet.get("quote")
    if isinstance(quote, dict) and quote:
        q_author = (quote.get("author") or {}).get("screen_name") or ""
        q_text = str(quote.get("text") or "").strip()
        q_article = quote.get("article")
        if isinstance(q_article, dict) and q_article:
            q_art_title = str(q_article.get("title") or "").strip()
            q_art_body = _format_fxtwitter_article(q_article)
            if q_art_body:
                parts.append(f"--- Quoted Article (@{q_author}): {q_art_title} ---\n\n{q_art_body}")
        elif q_text:
            parts.append(f"--- Quoted Post (@{q_author}) ---\n\n{q_text}")

    # Require substantive body beyond metadata lines
    body_only = "\n\n".join(
        p for p in parts if not p.startswith(("Author:", "Published:", "Title:"))
    ).strip()
    if not body_only:
        raise IngestionError(f"FixTweet API returned empty content for {url}")

    if not title_hint and author_label:
        title_hint = f"{author_label} on X"

    hero_url = _extract_fxtwitter_hero_url(tweet)
    return "\n\n".join(parts).strip(), title_hint, hero_url


_OG_IMAGE_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']'
    r'|<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']',
    re.IGNORECASE,
)
_MAX_REFERENCE_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MiB cap


def extract_og_image_url(html_text: str, base_url: str) -> str | None:
    """Extract og:image or twitter:image URL from an HTML head snippet."""
    if not html_text:
        return None
    match = _OG_IMAGE_RE.search(html_text[:80_000])
    if not match:
        return None
    raw = (match.group(1) or match.group(2) or "").strip()
    if not raw or raw.startswith("data:"):
        return None
    resolved = urljoin(base_url, raw)
    try:
        return validate_url(resolved)
    except IngestionError:
        return None


async def download_reference_image(image_url: str, settings: Settings) -> tuple[bytes, str] | None:
    """Best-effort, SSRF-safe download of an article's hero image for multimodal cover reference."""
    try:
        safe_url = validate_url(image_url)
    except IngestionError:
        return None

    try:
        timeout = min(settings.http_timeout_seconds, 6.0)
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
            resp = await client.get(
                safe_url,
                headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "image/*"},
            )
            if resp.status_code != 200:
                return None
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            if content_type and not content_type.startswith("image/"):
                return None
            raw = resp.content
            if not raw or len(raw) < 1024 or len(raw) > _MAX_REFERENCE_IMAGE_BYTES:
                return None
            # Reject SVG — Gemini multimodal image parts expect raster formats
            if "svg" in content_type or raw.lstrip().startswith(b"<svg"):
                return None
            mime = detect_image_mime_type(raw, content_type=content_type)
            return raw, mime
    except Exception as exc:
        logger.debug("Reference image fetch skipped for %s: %s", image_url, exc)
        return None


async def fetch_page_hero_image(page_url: str, settings: Settings) -> tuple[bytes, str] | None:
    """Fetch a page's og:image / twitter:image bytes cleanly without ever failing article ingestion."""
    try:
        safe_url = validate_url(page_url)
        timeout = min(settings.http_timeout_seconds, 5.0)
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
            resp = await client.get(
                safe_url,
                headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "text/html"},
            )
            if resp.status_code != 200:
                return None
            img_url = extract_og_image_url(resp.text, str(resp.url))
            if not img_url:
                return None
        return await download_reference_image(img_url, settings)
    except Exception as exc:
        logger.debug("Page hero image probe skipped for %s: %s", page_url, exc)
        return None


def _extract_fxtwitter_hero_url(tweet: dict[str, Any]) -> str | None:
    """Extract the cover media or first photo URL from a FixTweet API response."""
    article = tweet.get("article")
    if isinstance(article, dict):
        cover = article.get("cover_media") or {}
        if isinstance(cover, dict):
            info = cover.get("media_info") or {}
            url = info.get("original_img_url") or cover.get("url")
            if isinstance(url, str) and url.strip():
                return url.strip()
    media = tweet.get("media") or {}
    if isinstance(media, dict):
        photos = media.get("photos") or []
        if photos and isinstance(photos[0], dict):
            url = photos[0].get("url")
            if isinstance(url, str) and url.strip():
                return url.strip()
    return None


async def ingest_url(url: str, settings: Settings) -> IngestedContent:
    """Ingest a URL via Jina Reader, FixTweet (for X/Twitter), or Playwright fallback."""
    clean_url = validate_url(url)

    if is_x_url(clean_url):
        logger.info("Detected X/Twitter URL (%s); trying FixTweet API first.", clean_url)
        try:
            fx_res = await fetch_via_fxtwitter(clean_url, settings)
            if len(fx_res) == 3:
                fx_text, fx_title, fx_hero_url = fx_res
            else:
                fx_text, fx_title = fx_res
                fx_hero_url = None
            ref = await download_reference_image(fx_hero_url, settings) if fx_hero_url else None
            return IngestedContent(
                source_type="url",
                extraction_method="fxtwitter",
                text=fx_text,
                source_url=clean_url,
                title_hint=fx_title,
                reference_image_bytes=ref[0] if ref else None,
                reference_image_mime=ref[1] if ref else None,
            )
        except Exception as fx_exc:
            logger.warning(
                "FixTweet API failed for %s (%s); falling back to Playwright.",
                clean_url,
                fx_exc,
            )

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
            ref = await fetch_page_hero_image(clean_url, settings)
            return IngestedContent(
                source_type="url",
                extraction_method="jina_reader",
                text=jina_text.strip(),
                source_url=clean_url,
                reference_image_bytes=ref[0] if ref else None,
                reference_image_mime=ref[1] if ref else None,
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

    ref = await fetch_page_hero_image(clean_url, settings)
    return IngestedContent(
        source_type="url",
        extraction_method="playwright",
        text=pw_text,
        source_url=clean_url,
        title_hint=title_hint,
        reference_image_bytes=ref[0] if ref else None,
        reference_image_mime=ref[1] if ref else None,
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
    """Dispatch ingestion across image, URL, or raw text inputs with abuse-prevention caps."""
    if image_bytes:
        if settings.max_image_bytes > 0 and len(image_bytes) > settings.max_image_bytes:
            max_mb = round(settings.max_image_bytes / (1024 * 1024), 1)
            raise IngestionError(f"Image exceeds maximum upload size of {max_mb:g} MB.")
        return ingest_image(
            image_bytes,
            content_type=image_content_type,
            filename=image_filename,
            title_hint=title_hint,
        )
    if url and url.strip():
        ingested = await ingest_url(url, settings)
        if settings.max_input_chars > 0 and ingested.text and len(ingested.text) > settings.max_input_chars:
            ingested.text = ingested.text[: settings.max_input_chars]
        if title_hint and not ingested.title_hint:
            ingested.title_hint = title_hint
        return ingested
    if text and text.strip():
        trimmed = text.strip()
        if settings.max_input_chars > 0 and len(trimmed) > settings.max_input_chars:
            trimmed = trimmed[: settings.max_input_chars]
        return ingest_text(trimmed, title_hint=title_hint)
    raise IngestionError("At least one of 'url', 'text', or 'image' must be provided.")
