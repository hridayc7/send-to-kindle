"""Pure-Python EPUB builder using markdown (fenced_code, tables, smarty) and ebooklib."""

from __future__ import annotations

import html
import re
import tempfile
import uuid
from pathlib import Path

import markdown
from ebooklib import epub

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

_FILENAME_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(title: str, max_length: int = 80) -> str:
    """Turn a document title into a clean, portable .epub filename."""
    cleaned = _FILENAME_SAFE_RE.sub("_", title.strip()).strip("._-")
    if not cleaned:
        cleaned = "kindle_document"
    cleaned = cleaned[:max_length].rstrip("._-") or "kindle_document"
    return f"{cleaned}.epub"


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
    epub_path = target_dir / sanitize_filename(doc.title)

    body_html = render_markdown_to_html(doc.markdown_body)
    safe_title = html.escape(doc.title)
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
    book.set_title(doc.title)
    book.set_language(language)
    book.add_author(doc.author or "Unknown")

    if cover_bytes:
        book.set_cover("cover.jpg", cover_bytes)

    css_item = epub.EpubItem(
        uid="style_kindle",
        file_name="style/kindle.css",
        media_type="text/css",
        content=KINDLE_CSS.encode("utf-8"),
    )
    book.add_item(css_item)

    chapter = epub.EpubHtml(
        title=doc.title,
        file_name="content.xhtml",
        lang=language,
    )
    chapter.content = chapter_html
    chapter.add_item(css_item)
    book.add_item(chapter)

    book.toc = (epub.Link("content.xhtml", doc.title, "content"),)
    book.add_item(epub.EpubNcx())

    nav = epub.EpubNav()
    nav.add_item(css_item)
    book.add_item(nav)

    # Start directly on the article chapter (cover page is linear="no" when embedded).
    book.spine = ["cover", chapter] if cover_bytes else [chapter]

    epub.write_epub(str(epub_path), book)
    return epub_path
