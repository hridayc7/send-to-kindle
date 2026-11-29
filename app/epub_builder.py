"""Pure-Python EPUB builder using markdown (fenced_code, tables, smarty) and ebooklib."""

from __future__ import annotations

import html
import io
import re
import tempfile
import uuid
from pathlib import Path

import markdown
from ebooklib import epub
from PIL import Image

from app.llm import KindleDocument

KINDLE_CSS = """
body {
    font-family: Georgia, "Bookerly", "Times New Roman", serif;
    font-size: 1em;
    line-height: 1.55;
    margin: 0.6em 0.8em;
    color: #111111;
    text-align: left;
    widows: 2;
    orphans: 2;
}

header.doc-header {
    margin-bottom: 1.4em;
    padding-bottom: 0.8em;
    border-bottom: 1px solid #888888;
}

h1.doc-title {
    font-size: 1.65em;
    line-height: 1.25;
    margin: 0 0 0.35em 0;
    page-break-after: avoid;
    break-after: avoid;
}

p.doc-meta {
    font-size: 0.9em;
    color: #444444;
    margin: 0.15em 0;
    font-style: italic;
}

p.doc-source {
    font-size: 0.8em;
    color: #555555;
    margin: 0.25em 0 0 0;
    word-break: break-all;
}

h1, h2, h3, h4 {
    font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
    line-height: 1.3;
    margin-top: 1.3em;
    margin-bottom: 0.5em;
    page-break-after: avoid;
    break-after: avoid;
}

h2 { font-size: 1.3em; }
h3 { font-size: 1.12em; }
h4 { font-size: 1.02em; }

p {
    margin: 0.7em 0;
}

ul, ol {
    margin: 0.7em 0;
    padding-left: 1.4em;
}

li {
    margin: 0.3em 0;
}

blockquote {
    margin: 1em 0.5em;
    padding: 0.4em 0.9em;
    border-left: 3px solid #666666;
    font-style: italic;
    color: #222222;
}

code {
    font-family: "Courier New", Courier, monospace;
    font-size: 0.88em;
    background-color: #f2f2f2;
    padding: 0.1em 0.25em;
}

pre {
    font-family: "Courier New", Courier, monospace;
    font-size: 0.82em;
    line-height: 1.4;
    background-color: #f4f4f4;
    border: 1px solid #cccccc;
    padding: 0.7em;
    margin: 0.9em 0;
    white-space: pre-wrap;
    word-wrap: break-word;
    overflow-wrap: break-word;
}

pre code {
    background-color: transparent;
    padding: 0;
    font-size: 1em;
}

table {
    width: 100%;
    border-collapse: collapse;
    margin: 1em 0;
    font-size: 0.9em;
}

th, td {
    border: 1px solid #888888;
    padding: 0.45em 0.55em;
    text-align: left;
    vertical-align: top;
}

th {
    background-color: #eaeaea;
    font-weight: bold;
}

hr {
    border: 0;
    border-top: 1px solid #999999;
    margin: 1.4em 0;
}

img {
    max-width: 100%;
    height: auto;
    display: block;
    margin: 0.8em auto;
}

a {
    color: #111111;
    text-decoration: underline;
}
""".strip()

_UNSAFE_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_TRAILING_SITE_SUFFIX_RE = re.compile(
    r"\s*(?:\||—|–|-|/)\s*(?:X|Twitter|Medium|Substack|YouTube|Hacker News|Reddit)\s*$",
    re.IGNORECASE,
)
_MINOR_TITLE_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "but",
    "by",
    "for",
    "from",
    "in",
    "into",
    "nor",
    "of",
    "on",
    "or",
    "over",
    "per",
    "the",
    "to",
    "up",
    "vs",
    "via",
    "with",
}


def _smart_title_word(word: str, *, force_cap: bool) -> str:
    """Apply editorial Title Case to a single token while preserving acronyms/mixed case."""
    match = re.match(r"^([^A-Za-z0-9]*)(.*?)([^A-Za-z0-9]*)$", word)
    if not match:
        return word
    prefix, core, suffix = match.groups()
    if not core:
        return word

    # Preserve intentional mixed-case or acronyms (e.g., iOS, macOS, AI, LLM, OpenAI, xkcd)
    if any(ch.isupper() for ch in core[1:]):
        return word
    if core.isupper() and len(core) <= 5:
        return word
    if core.lower() == "xkcd":
        return f"{prefix}xkcd{suffix}"

    # Handle hyphenated compounds like "long-form" or "end-to-end"
    if "-" in core:
        parts = core.split("-")
        formatted = [
            _smart_title_word(part, force_cap=(force_cap if idx == 0 else True))
            for idx, part in enumerate(parts)
        ]
        return f"{prefix}{'-'.join(formatted)}{suffix}"

    lower = core.lower()
    if not force_cap and lower in _MINOR_TITLE_WORDS:
        return f"{prefix}{lower}{suffix}"

    # Capitalize the first alphabetic character (handles apostrophes/digits cleanly)
    chars = list(lower)
    for i, ch in enumerate(chars):
        if ch.isalpha():
            chars[i] = ch.upper()
            break
    return f"{prefix}{''.join(chars)}{suffix}"


def format_book_title(title: str) -> str:
    """Normalize a raw article/post title into clean, readable Title Case for Kindle."""
    cleaned = (title or "").strip()
    if not cleaned:
        return "Kindle Document"

    # Turn slug-style underscores into spaces (e.g., "how_to_fix_your_life")
    if "_" in cleaned:
        cleaned = cleaned.replace("_", " ")

    # Collapse whitespace and strip trailing site suffixes like " | X" or " / X"
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = _TRAILING_SITE_SUFFIX_RE.sub("", cleaned).strip()
    if not cleaned:
        return "Kindle Document"

    words = cleaned.split(" ")
    alpha_words = [w for w in words if any(ch.isalpha() for ch in w)]
    # Apply smart Title Case if the title is sentence-case, all-lowercase, or ALL CAPS
    all_caps = bool(alpha_words) and all(w == w.upper() for w in alpha_words)
    mostly_lower = len(alpha_words) >= 3 and sum(
        1 for w in alpha_words[1:] if w[0].islower()
    ) >= max(2, len(alpha_words[1:]) // 2)

    if not (all_caps or mostly_lower):
        return cleaned

    result: list[str] = []
    after_separator = False
    for idx, word in enumerate(words):
        is_first = idx == 0
        is_last = idx == len(words) - 1
        force_cap = is_first or is_last or after_separator
        result.append(_smart_title_word(word, force_cap=force_cap))
        after_separator = word.endswith((":", "—", "–", "-", "?", "!"))

    return " ".join(result)


def sanitize_filename(title: str, max_length: int = 80) -> str:
    """Turn a document title into a clean, human-readable .epub filename (with spaces, not underscores)."""
    clean_title = format_book_title(title)
    cleaned = _UNSAFE_FILENAME_CHARS_RE.sub(" ", clean_title)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-_")
    if not cleaned:
        cleaned = "Kindle Document"

    if len(cleaned) > max_length:
        # Truncate cleanly on a word boundary when possible
        truncated = cleaned[:max_length]
        if " " in truncated and len(cleaned) > max_length and cleaned[max_length] != " ":
            word_cut = truncated.rsplit(" ", 1)[0].strip(" .-_")
            if len(word_cut) >= max_length // 2:
                truncated = word_cut
        cleaned = truncated.strip(" .-_") or "Kindle Document"

    return f"{cleaned}.epub"


def _build_full_bleed_cover_xhtml(cover_bytes: bytes, *, language: str = "en") -> str:
    """Build a Kindle-compliant full-bleed SVG cover XHTML page with zero margins."""
    width, height = 1500, 2000
    try:
        with Image.open(io.BytesIO(cover_bytes)) as img:
            width, height = img.size
    except Exception:
        pass

    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<!DOCTYPE html>\n"
        f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{html.escape(language)}">\n'
        "<head>\n"
        "  <title>Cover</title>\n"
        '  <style type="text/css">\n'
        "    @page { margin: 0; padding: 0; }\n"
        "    html, body { margin: 0; padding: 0; width: 100%; height: 100%; background-color: #ffffff; }\n"
        "    div.cover-wrap { margin: 0; padding: 0; width: 100%; height: 100%; text-align: center; }\n"
        "    svg { display: block; width: 100%; height: 100%; margin: 0; padding: 0; }\n"
        "  </style>\n"
        "</head>\n"
        "<body>\n"
        '  <div class="cover-wrap">\n'
        '    <svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'version="1.1" width="100%" height="100%" viewBox="0 0 {width} {height}" '
        'preserveAspectRatio="xMidYMid meet">\n'
        f'      <image width="{width}" height="{height}" xlink:href="cover.jpg"/>\n'
        "    </svg>\n"
        "  </div>\n"
        "</body>\n"
        "</html>\n"
    )


def render_markdown_to_html(markdown_body: str) -> str:
    """Convert Markdown to HTML using fenced_code, tables, and smarty extensions."""
    return markdown.markdown(
        markdown_body,
        extensions=["fenced_code", "tables", "smarty"],
        output_format="xhtml",
    )


def build_epub(
    doc: KindleDocument,
    *,
    output_dir: Path | None = None,
    source_url: str | None = None,
    cover_bytes: bytes | None = None,
    language: str = "en",
) -> Path:
    """Generate a Kindle-friendly EPUB file from a structured KindleDocument.

    Returns the Path to the written .epub file. If ``output_dir`` is omitted,
    a dedicated temporary directory is created (prefixed ``stk_epub_``) so
    callers can safely delete the file and its temp directory after emailing.
    If ``cover_bytes`` is supplied, it is embedded via ``book.set_cover`` so
    Amazon Send-to-Kindle displays it in the Kindle Library and lock screen.
    """
    target_dir = Path(output_dir) if output_dir is not None else Path(
        tempfile.mkdtemp(prefix="stk_epub_")
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    clean_title = format_book_title(doc.title)
    epub_path = target_dir / sanitize_filename(clean_title)

    body_html = render_markdown_to_html(doc.markdown_body)
    safe_title = html.escape(clean_title)
    safe_author = html.escape(doc.author or "Unknown")

    source_block = ""
    if source_url:
        safe_url = html.escape(source_url)
        source_block = f'<p class="doc-source">Source: <a href="{safe_url}">{safe_url}</a></p>'

    chapter_html = (
        f'<header class="doc-header">'
        f'<h1 class="doc-title">{safe_title}</h1>'
        f'<p class="doc-meta">By {safe_author}</p>'
        f"{source_block}"
        f"</header>"
        f'<section class="doc-body">{body_html}</section>'
    )

    book = epub.EpubBook()
    book.set_identifier(f"urn:uuid:{uuid.uuid4()}")
    book.set_title(clean_title)
    book.set_language(language)
    book.add_author(doc.author or "Unknown")

    cover_page: epub.EpubItem | None = None
    if cover_bytes:
        book.set_cover("cover.jpg", cover_bytes, create_page=False)
        # Use EpubItem directly so ebooklib writes exact XHTML/SVG without lxml
        # stripping <style> or lowercasing case-sensitive SVG viewBox attributes.
        cover_page = epub.EpubItem(
            uid="cover",
            file_name="cover.xhtml",
            media_type="application/xhtml+xml",
            content=_build_full_bleed_cover_xhtml(cover_bytes, language=language).encode("utf-8"),
        )
        cover_page.properties = ["svg"]
        book.add_item(cover_page)
        book.guide.append({"type": "cover", "title": "Cover", "href": "cover.xhtml"})

    css_item = epub.EpubItem(
        uid="style_kindle",
        file_name="style/kindle.css",
        media_type="text/css",
        content=KINDLE_CSS.encode("utf-8"),
    )
    book.add_item(css_item)

    chapter = epub.EpubHtml(
        title=clean_title,
        file_name="content.xhtml",
        lang=language,
    )
    chapter.content = chapter_html
    chapter.add_item(css_item)
    book.add_item(chapter)

    book.toc = (epub.Link("content.xhtml", clean_title, "content"),)
    book.add_item(epub.EpubNcx())

    nav = epub.EpubNav()
    nav.add_item(css_item)
    book.add_item(nav)

    # Full-bleed cover page first (linear="no" so Kindle opens directly on the article text).
    book.spine = [(cover_page, "no"), chapter] if cover_page is not None else [chapter]

    epub.write_epub(str(epub_path), book)
    return epub_path
