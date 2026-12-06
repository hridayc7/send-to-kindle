"""Two-layer monochrome editorial E-Ink Kindle EPUB cover generator.

Layer 1 (AI, optional): Generates ONLY a wordless, hand-drawn black fine-liner ink
or vintage woodcut spot illustration via `google-genai` (optionally guided by the
article's hero `og:image` reference), post-processed in Pillow to high-contrast pure
black ink on pure #FFFFFF white for E-Ink clarity.

Layer 2 (Deterministic Pillow): Renders a native 3:4 (1500x2000) Kindle e-reader
cover layout — uppercase eyebrow, auto-wrapped editorial serif title, italic serif
author, centered spot illustration, thin horizontal footer rule, bottom-left source
domain, and crisp monochrome bottom-right source mark + uppercase label — filling
modern 3:4 Kindle screens edge-to-edge without black pillarbox bars.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from app.config import Settings
from app.llm import KindleDocument

logger = logging.getLogger(__name__)

# Exact 3:4 aspect ratio matching modern Kindle E-Ink screens
# (Paperwhite 1236x1648, Oasis/Colorsoft 1264x1680, Scribe 1860x2480, Basic 1072x1448)
# so covers fill the lock screen and cover viewer edge-to-edge with zero black side bars.
COVER_WIDTH = 1500
COVER_HEIGHT = 2000
MARGIN = 115
CONTENT_WIDTH = COVER_WIDTH - (2 * MARGIN)  # 1270px
SPOT_BOX_SIZE = 860

PURE_WHITE = (255, 255, 255)
PURE_BLACK = (0, 0, 0)
INK_DARK = (18, 18, 18)
INK_MUTED = (72, 72, 72)

SKETCH_STYLE_PROMPT = (
    "minimalist hand-drawn black fine-liner ink spot illustration on pure #FFFFFF white "
    "background, classic editorial literary magazine pen-and-ink aesthetic, crisp expressive "
    "line art of real-world objects or architecture, no stick figures, zero shading, zero text, "
    "zero letters, zero borders, zero logos, generous white padding"
)

WOODCUT_STYLE_PROMPT = (
    "classic vintage black-and-white woodcut linocut bookplate engraving on pure #FFFFFF white "
    "background, crisp carved ink lines and expressive cross-hatching, bold fine-press literary "
    "printmaking aesthetic, zero text, zero letters, zero outer frame, zero borders, zero logos, "
    "generous white padding"
)

VALID_COVER_MODES = {"ai", "sketch", "woodcut", "minimal", "none"}

# Ordered search paths for crisp editorial serif & sans fonts (Linux / Docker / macOS)
_FONT_CANDIDATES: dict[str, tuple[str, ...]] = {
    "serif_bold": (
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
        "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
    ),
    "serif_regular": (
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    ),
    "serif_italic": (
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSerifItalic.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
        "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf",
    ),
    "sans_bold": (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ),
    "sans_regular": (
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ),
}

_WORD_RE = re.compile(r"\b\w+\b")


@dataclass(frozen=True)
class SourceBadge:
    """Resolved footer metadata for the bottom-left label and bottom-right monochrome mark."""

    kind: Literal[
        "x",
        "substack",
        "github",
        "medium",
        "hacker_news",
        "reddit",
        "screenshot",
        "web",
    ]
    domain_label: str
    badge_label: str


def estimate_read_minutes(markdown_body: str, words_per_minute: int = 220) -> int:
    """Estimate reading time in minutes from word count / 220 (minimum 1)."""
    word_count = len(_WORD_RE.findall(markdown_body or ""))
    return max(1, round(word_count / words_per_minute))


def detect_source_badge(
    source_url: str | None = None,
    source_type: str = "url",
) -> SourceBadge:
    """Map a URL or input source type to its bottom-left domain and bottom-right badge."""
    if source_type == "image" and not source_url:
        return SourceBadge(kind="screenshot", domain_label="Screenshot", badge_label="SCREENSHOT")

    host = ""
    if source_url:
        try:
            host = (urlparse(source_url).hostname or "").lower()
        except ValueError:
            host = ""

    clean_host = host[4:] if host.startswith("www.") else host

    if clean_host in {"x.com", "twitter.com"} or clean_host.endswith((".x.com", ".twitter.com")):
        return SourceBadge(kind="x", domain_label="x.com", badge_label="X ARTICLE")
    if clean_host == "substack.com" or clean_host.endswith(".substack.com"):
        return SourceBadge(
            kind="substack",
            domain_label=clean_host or "substack.com",
            badge_label="SUBSTACK",
        )
    if (
        clean_host in {"github.com", "gist.github.com"}
        or clean_host.endswith(".github.com")
        or clean_host.endswith(".github.io")
    ):
        return SourceBadge(
            kind="github",
            domain_label=clean_host or "github.com",
            badge_label="GITHUB",
        )
    if clean_host == "medium.com" or clean_host.endswith(".medium.com"):
        return SourceBadge(
            kind="medium",
            domain_label=clean_host or "medium.com",
            badge_label="MEDIUM",
        )
    if clean_host == "news.ycombinator.com":
        return SourceBadge(
            kind="hacker_news",
            domain_label="news.ycombinator.com",
            badge_label="HACKER NEWS",
        )
    if clean_host in {"reddit.com", "redd.it"} or clean_host.endswith(".reddit.com"):
        return SourceBadge(kind="reddit", domain_label="reddit.com", badge_label="REDDIT")

    if source_type == "image":
        return SourceBadge(kind="screenshot", domain_label="Screenshot", badge_label="SCREENSHOT")
    if clean_host:
        return SourceBadge(kind="web", domain_label=clean_host, badge_label="WEB")
    return SourceBadge(kind="web", domain_label="Notes", badge_label="WEB")


def _load_font(role: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load the best available TrueType font for a given typographic role."""
    for path_str in _FONT_CANDIDATES.get(role, ()):
        if Path(path_str).is_file():
            try:
                return ImageFont.truetype(path_str, size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _measure_tracked_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    tracking: int = 0,
) -> tuple[int, int]:
    """Return (width, height) of a single line of text drawn with custom letter-spacing."""
    if not text:
        return 0, 0
    if tracking == 0:
        bbox = draw.textbbox((0, 0), text, font=font)
        return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])

    total_w = 0.0
    max_h = 0
    for idx, ch in enumerate(text):
        bbox = draw.textbbox((0, 0), ch, font=font)
        ch_h = int(bbox[3] - bbox[1])
        if ch_h > max_h:
            max_h = ch_h
        adv = draw.textlength(ch, font=font)
        total_w += adv
        if idx < len(text) - 1:
            total_w += tracking
    return int(round(total_w)), max_h


def _draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
    tracking: int = 0,
) -> None:
    """Render single-line text with crisp tracking (letter-spacing)."""
    x, y = xy
    if tracking == 0:
        draw.text((x, y), text, font=font, fill=fill)
        return

    cursor = float(x)
    for ch in text:
        draw.text((int(round(cursor)), y), ch, font=font, fill=fill)
        cursor += draw.textlength(ch, font=font) + tracking


def _wrap_text_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int,
) -> tuple[list[str], bool]:
    """Word-wrap text to fit within max_width and max_lines.

    Returns (lines, was_truncated).
    """
    words = text.split()
    if not words:
        return [], False

    lines: list[str] = []
    current = ""
    truncated = False

    for idx, word in enumerate(words):
        candidate = f"{current} {word}".strip() if current else word
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue

        if current:
            lines.append(current)
            if len(lines) >= max_lines:
                truncated = True
                break
            current = word
        else:
            # Single token wider than max_width — hard-truncate with ellipsis
            current = word
            while len(current) > 1 and draw.textlength(f"{current}…", font=font) > max_width:
                current = current[:-1]
            lines.append(f"{current}…")
            current = ""
            if len(lines) >= max_lines:
                truncated = idx < len(words) - 1
                break

    if not truncated and current:
        lines.append(current)

    if truncated and lines:
        last = lines[-1].rstrip(" ,.;:-")
        while last and draw.textlength(f"{last}…", font=font) > max_width:
            last = last[:-1].rstrip()
        lines[-1] = f"{last}…" if last else "…"

    return lines[:max_lines], truncated


def _fit_title_typography(
    draw: ImageDraw.ImageDraw,
    title: str,
    max_width: int,
    max_lines: int = 4,
) -> tuple[ImageFont.FreeTypeFont | ImageFont.ImageFont, list[str], int]:
    """Pick the largest editorial serif size that wraps the title cleanly within max_lines."""
    candidate_sizes = (96, 86, 78, 70, 64, 58)
    chosen_font = _load_font("serif_bold", candidate_sizes[-1])
    chosen_lines: list[str] = []
    chosen_size = candidate_sizes[-1]

    for size in candidate_sizes:
        font = _load_font("serif_bold", size)
        lines, truncated = _wrap_text_lines(draw, title, font, max_width=max_width, max_lines=max_lines)
        chosen_font = font
        chosen_lines = lines
        chosen_size = size
        # Prefer <= 3 lines when larger sizes fit, or up to 4 lines without truncation
        if not truncated and (len(lines) <= 3 or size <= 70):
            break

    return chosen_font, chosen_lines, chosen_size


def _draw_source_mark(kind: str, size: int = 44) -> Image.Image:
    """Draw a crisp monochrome source mark at 4x supersampling on pure white."""
    scale = 4
    s = size * scale
    img = Image.new("RGB", (s, s), PURE_WHITE)
    draw = ImageDraw.Draw(img)
    pad = int(s * 0.08)

    if kind == "x":
        # Monochrome geometric X glyph (hollow-bar main diagonal + solid counter-diagonal)
        x0, y0, x1, y1 = pad, pad, s - pad, s - pad
        bar = max(2, int(s * 0.22))
        stroke = max(2, int(s * 0.09))
        # Counter diagonal (top-right -> bottom-left)
        draw.line([(x1 - stroke // 2, y0), (x0 + stroke // 2, y1)], fill=PURE_BLACK, width=stroke)
        # Main diagonal outer black parallelogram
        poly_outer = [
            (x0, y0),
            (x0 + bar, y0),
            (x1, y1),
            (x1 - bar, y1),
        ]
        draw.polygon(poly_outer, fill=PURE_BLACK)
        # Inner white channel for the iconic X silhouette
        inset = max(2, int(s * 0.065))
        poly_inner = [
            (x0 + inset, y0 + inset),
            (x0 + bar - inset, y0 + inset),
            (x1 - inset, y1 - inset),
            (x1 - bar + inset, y1 - inset),
        ]
        draw.polygon(poly_inner, fill=PURE_WHITE)

    elif kind == "substack":
        # Classic Substack bookmark glyph: two top bars + notched banner
        left = int(s * 0.16)
        right = int(s * 0.84)
        bar_h = int(s * 0.11)
        gap = int(s * 0.07)
        y1 = int(s * 0.10)
        y2 = y1 + bar_h + gap
        y3 = y2 + bar_h + gap
        bottom = int(s * 0.92)
        notch_y = int(s * 0.72)
        mid_x = s // 2

        draw.rectangle([left, y1, right, y1 + bar_h], fill=PURE_BLACK)
        draw.rectangle([left, y2, right, y2 + bar_h], fill=PURE_BLACK)
        draw.polygon(
            [
                (left, y3),
                (right, y3),
                (right, bottom),
                (mid_x, notch_y),
                (left, bottom),
            ],
            fill=PURE_BLACK,
        )

    elif kind == "github":
        # Clean monochrome GitHub mark (solid circle + crisp stylized cat silhouette)
        draw.ellipse([pad, pad, s - pad, s - pad], fill=PURE_BLACK)
        cx, cy = s // 2, int(s * 0.56)
        rx, ry = int(s * 0.27), int(s * 0.22)
        # Head
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=PURE_WHITE)
        # Left & right pointed ears
        draw.polygon(
            [
                (cx - int(s * 0.22), cy - int(s * 0.10)),
                (cx - int(s * 0.24), cy - int(s * 0.30)),
                (cx - int(s * 0.07), cy - int(s * 0.20)),
            ],
            fill=PURE_WHITE,
        )
        draw.polygon(
            [
                (cx + int(s * 0.22), cy - int(s * 0.10)),
                (cx + int(s * 0.24), cy - int(s * 0.30)),
                (cx + int(s * 0.07), cy - int(s * 0.20)),
            ],
            fill=PURE_WHITE,
        )
        # Lower torso connecting to circle rim
        draw.rectangle([cx - int(s * 0.14), cy + int(s * 0.14), cx + int(s * 0.14), s - pad], fill=PURE_WHITE)

    elif kind == "medium":
        # Iconic Medium three-ellipse monogram
        cy = s // 2
        # Left large circle
        r1 = int(s * 0.24)
        c1x = int(s * 0.30)
        draw.ellipse([c1x - r1, cy - r1, c1x + r1, cy + r1], fill=PURE_BLACK)
        # Middle vertical oval
        rx2, ry2 = int(s * 0.12), int(s * 0.22)
        c2x = int(s * 0.69)
        draw.ellipse([c2x - rx2, cy - ry2, c2x + rx2, cy + ry2], fill=PURE_BLACK)
        # Right slender vertical oval
        rx3, ry3 = int(s * 0.045), int(s * 0.20)
        c3x = int(s * 0.89)
        draw.ellipse([c3x - rx3, cy - ry3, c3x + rx3, cy + ry3], fill=PURE_BLACK)

    elif kind == "hacker_news":
        # Solid black square with crisp white centered "Y"
        draw.rectangle([pad, pad, s - pad, s - pad], fill=PURE_BLACK)
        stroke = max(2, int(s * 0.10))
        cx = s // 2
        mid_y = int(s * 0.54)
        draw.line([(int(s * 0.29), int(s * 0.25)), (cx, mid_y)], fill=PURE_WHITE, width=stroke)
        draw.line([(int(s * 0.71), int(s * 0.25)), (cx, mid_y)], fill=PURE_WHITE, width=stroke)
        draw.line([(cx, mid_y - stroke // 3), (cx, int(s * 0.79))], fill=PURE_WHITE, width=stroke)

    elif kind == "reddit":
        # Minimal monochrome Snoo head mark
        stroke = max(2, int(s * 0.065))
        cx, cy = s // 2, int(s * 0.60)
        rx, ry = int(s * 0.30), int(s * 0.23)
        # Antenna
        draw.line([(cx, cy - ry), (int(s * 0.57), int(s * 0.20))], fill=PURE_BLACK, width=stroke)
        draw.line([(int(s * 0.57), int(s * 0.20)), (int(s * 0.74), int(s * 0.24))], fill=PURE_BLACK, width=stroke)
        dot_r = int(s * 0.065)
        draw.ellipse(
            [int(s * 0.74) - dot_r, int(s * 0.24) - dot_r, int(s * 0.74) + dot_r, int(s * 0.24) + dot_r],
            fill=PURE_BLACK,
        )
        # Ears
        ear_r = int(s * 0.085)
        draw.ellipse([cx - rx - ear_r // 2, cy - ear_r, cx - rx + ear_r + ear_r // 2, cy + ear_r], fill=PURE_BLACK)
        draw.ellipse([cx + rx - ear_r - ear_r // 2, cy - ear_r, cx + rx + ear_r // 2, cy + ear_r], fill=PURE_BLACK)
        # Head outline & fill
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=PURE_WHITE, outline=PURE_BLACK, width=stroke)
        # Eyes
        eye_r = int(s * 0.05)
        for ex in (cx - int(s * 0.11), cx + int(s * 0.11)):
            draw.ellipse([ex - eye_r, cy - int(s * 0.03) - eye_r, ex + eye_r, cy - int(s * 0.03) + eye_r], fill=PURE_BLACK)
        # Smile arc
        draw.arc(
            [cx - int(s * 0.13), cy - int(s * 0.02), cx + int(s * 0.13), cy + int(s * 0.14)],
            start=15,
            end=165,
            fill=PURE_BLACK,
            width=max(2, stroke // 2),
        )

    elif kind == "screenshot":
        # Crisp viewfinder frame + center lens circle
        stroke = max(2, int(s * 0.075))
        corner = int(s * 0.26)
        x0, y0, x1, y1 = pad, pad, s - pad, s - pad
        # Top-left bracket
        draw.line([(x0, y0 + corner), (x0, y0), (x0 + corner, y0)], fill=PURE_BLACK, width=stroke)
        # Top-right bracket
        draw.line([(x1 - corner, y0), (x1, y0), (x1, y0 + corner)], fill=PURE_BLACK, width=stroke)
        # Bottom-left bracket
        draw.line([(x0, y1 - corner), (x0, y1), (x0 + corner, y1)], fill=PURE_BLACK, width=stroke)
        # Bottom-right bracket
        draw.line([(x1 - corner, y1), (x1, y1), (x1, y1 - corner)], fill=PURE_BLACK, width=stroke)
        # Center lens
        r = int(s * 0.14)
        cx, cy = s // 2, s // 2
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=PURE_BLACK, width=stroke)

    else:
        # Clean monochrome web globe (circle + meridian + equator)
        stroke = max(2, int(s * 0.065))
        x0, y0, x1, y1 = pad, pad, s - pad, s - pad
        cx, cy = s // 2, s // 2
        draw.ellipse([x0, y0, x1, y1], outline=PURE_BLACK, width=stroke)
        # Equator
        draw.line([(x0, cy), (x1, cy)], fill=PURE_BLACK, width=stroke)
        # Vertical meridian ellipse
        mx = int(s * 0.20)
        draw.ellipse([cx - mx, y0, cx + mx, y1], outline=PURE_BLACK, width=stroke)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def postprocess_ink_sketch(
    raw_image_bytes: bytes,
    target_box: int = SPOT_BOX_SIZE,
) -> Image.Image:
    """Convert raw AI image bytes into razor-sharp pure black ink on pure #FFFFFF white.

    Snaps off-white background pixels to pure 255, deepens ink strokes toward pure 0,
    auto-crops blank outer padding, and scales proportionally into a square pure-white
    canvas sized ``target_box x target_box`` with generous breathing room.
    """
    with Image.open(io.BytesIO(raw_image_bytes)) as src:
        # Composite alpha onto pure white if PNG/RGBA
        if src.mode in ("RGBA", "LA") or (src.mode == "P" and "transparency" in src.info):
            rgba = src.convert("RGBA")
            white_bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            gray = Image.alpha_composite(white_bg, rgba).convert("L")
        else:
            gray = src.convert("L")

    gray = ImageOps.autocontrast(gray, cutoff=1)

    # High-contrast ink curve:
    # - >= 225 -> pure #FFFFFF (eliminates any faint box/paper tint on E-Ink)
    # - <= 135 -> pure #000000 (deep crisp fine-liner ink)
    # - 136..224 -> smooth anti-aliased linear ramp so thin pen lines stay clean
    def _ink_lut(val: int) -> int:
        if val >= 225:
            return 255
        if val <= 135:
            return 0
        return int(round(((val - 135) / (225 - 135)) * 255))

    crisp = gray.point([_ink_lut(i) for i in range(256)], mode="L")

    # Auto-crop whitespace around the actual ink lines
    inverted = ImageChops.invert(crisp)
    bbox = inverted.getbbox()
    if bbox:
        crisp = crisp.crop(bbox)

    # Scale proportionally inside target_box with subtle internal breathing room
    inner_max = int(target_box * 0.92)
    w, h = crisp.size
    if w > 0 and h > 0:
        scale = min(inner_max / w, inner_max / h)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        crisp = crisp.resize((new_w, new_h), Image.Resampling.LANCZOS)
        # Re-snap highlights after LANCZOS resampling so background stays strictly #FFFFFF
        crisp = crisp.point([255 if i >= 245 else i for i in range(256)], mode="L")

    canvas = Image.new("RGB", (target_box, target_box), PURE_WHITE)
    crisp_rgb = crisp.convert("RGB")
    paste_x = (target_box - crisp_rgb.width) // 2
    paste_y = (target_box - crisp_rgb.height) // 2
    canvas.paste(crisp_rgb, (paste_x, paste_y))
    return canvas


def build_sketch_prompt(
    doc: KindleDocument,
    *,
    style: str = "sketch",
    has_reference_image: bool = False,
) -> str:
    """Build the strict wordless monochrome illustration prompt for 'sketch' or 'woodcut'."""
    subject = (doc.cover_sketch_idea or "").strip()
    if not subject:
        subject = f"A clever, concrete everyday visual metaphor capturing the essence of: {doc.title}"
    base_prompt = WOODCUT_STYLE_PROMPT if style == "woodcut" else SKETCH_STYLE_PROMPT
    if has_reference_image:
        return (
            f"{base_prompt}. Using the attached reference image as visual inspiration, redraw its "
            f"main focal subject cleanly in this monochrome ink style (omit all photographic background, "
            f"watermarks, and text). Editorial context: {subject}"
        )
    return f"{base_prompt}. Subject: {subject}"


async def generate_sketch_bytes(
    doc: KindleDocument,
    settings: Settings,
    *,
    style: str = "sketch",
    reference_image_bytes: bytes | None = None,
    reference_image_mime: str | None = None,
) -> bytes | None:
    """Generate raw monochrome cover illustration bytes via google-genai.

    Optionally accepts an article's hero image (`reference_image_bytes`) for multimodal
    ink-redrawing. Returns image bytes on success, or None on any failure.
    """
    api_key = settings.effective_gemini_api_key
    if not api_key:
        logger.info("No GEMINI_API_KEY configured; skipping AI cover sketch generation.")
        return None

    has_ref = bool(reference_image_bytes)
    prompt = build_sketch_prompt(doc, style=style, has_reference_image=has_ref)
    model_name = settings.cover_image_model

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)

        if model_name.lower().startswith("imagen"):
            img_response = await client.aio.models.generate_images(
                model=model_name,
                prompt=prompt,
                config=types.GenerateImagesConfig(
                    number_of_images=1,
                    aspect_ratio="1:1",
                ),
            )
            generated = getattr(img_response, "generated_images", None) or []
            if generated and getattr(generated[0], "image", None):
                data = getattr(generated[0].image, "image_bytes", None)
                if data:
                    return bytes(data)
            logger.warning("Imagen model %s returned no image bytes.", model_name)
            return None

        # Default Gemini native image model (e.g., gemini-nano-banana-2.1)
        contents: Any = prompt
        if reference_image_bytes:
            mime = reference_image_mime or "image/jpeg"
            contents = [
                types.Part.from_bytes(data=reference_image_bytes, mime_type=mime),
                prompt,
            ]

        config = types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio="1:1"),
        )
        response = await client.aio.models.generate_content(
            model=model_name,
            contents=contents,
            config=config,
        )

        candidates = getattr(response, "candidates", None) or []
        for candidate in candidates:
            content = getattr(candidate, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                inline = getattr(part, "inline_data", None)
                data = getattr(inline, "data", None) if inline is not None else None
                if data:
                    return bytes(data)

        logger.warning("Cover image model %s returned no inline image data.", model_name)
        return None
    except Exception as exc:
        logger.warning("AI cover sketch generation failed (%s); falling back to typography cover.", exc)
        return None


def _render_woodcut_cover(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    doc: KindleDocument,
    *,
    source_url: str | None,
    source_type: str,
    sketch_bytes: bytes | None,
) -> None:
    """Classic literary fine-press cover with double-hairline bookplate border & centered typography."""
    # Outer double-hairline bookplate border
    outer = 60
    inner = 76
    draw.rectangle([outer, outer, COVER_WIDTH - outer, COVER_HEIGHT - outer], outline=PURE_BLACK, width=4)
    draw.rectangle([inner, inner, COVER_WIDTH - inner, COVER_HEIGHT - inner], outline=INK_DARK, width=1)

    pad_x = 135
    inner_w = COVER_WIDTH - (2 * pad_x)
    center_x = COVER_WIDTH // 2

    # Centered uppercase eyebrow
    read_minutes = estimate_read_minutes(doc.markdown_body)
    category = (doc.category or "ARTICLE").strip().upper()
    eyebrow_text = f"{category} · {read_minutes} MIN READ"
    eyebrow_font = _load_font("sans_bold", 28)
    ew, eh = _measure_tracked_text(draw, eyebrow_text, eyebrow_font, tracking=5)
    eyebrow_y = 138
    _draw_tracked_text(draw, (center_x - ew // 2, eyebrow_y), eyebrow_text, eyebrow_font, INK_DARK, tracking=5)

    # Centered editorial serif Title
    title_font, title_lines, title_size = _fit_title_typography(
        draw,
        doc.title.strip(),
        max_width=inner_w,
        max_lines=4,
    )
    line_step = int(round(title_size * 1.16))
    cursor_y = eyebrow_y + eh + 42
    for line in title_lines:
        lw = int(round(draw.textlength(line, font=title_font)))
        draw.text((center_x - lw // 2, cursor_y), line, font=title_font, fill=PURE_BLACK)
        cursor_y += line_step

    # Centered italic serif Author
    author_text = (doc.author or "Unknown").strip()
    author_font = _load_font("serif_italic", 42)
    author_lines, _ = _wrap_text_lines(draw, author_text, author_font, max_width=inner_w, max_lines=2)
    cursor_y += 16
    for line in author_lines:
        lw = int(round(draw.textlength(line, font=author_font)))
        draw.text((center_x - lw // 2, cursor_y), line, font=author_font, fill=INK_DARK)
        cursor_y += 52

    # Short ornamental divider rule
    cursor_y += 14
    draw.line([(center_x - 110, cursor_y), (center_x + 110, cursor_y)], fill=PURE_BLACK, width=2)
    header_bottom_y = cursor_y + 24

    # Footer colophon centered cleanly above inner bottom border
    badge = detect_source_badge(source_url=source_url, source_type=source_type)
    badge_font = _load_font("sans_bold", 26)
    domain_font = _load_font("sans_regular", 28)
    mark_size = 36
    mark_gap = 14
    footer_rule_y = COVER_HEIGHT - 210
    draw.line([(pad_x, footer_rule_y), (COVER_WIDTH - pad_x, footer_rule_y)], fill=INK_DARK, width=2)

    badge_w, badge_h = _measure_tracked_text(draw, badge.badge_label, badge_font, tracking=3)
    mark_img = _draw_source_mark(badge.kind, size=mark_size)
    row_y = footer_rule_y + 38
    canvas.paste(mark_img, (COVER_WIDTH - pad_x - mark_size - mark_gap - badge_w, row_y - (mark_size // 2)))
    _draw_tracked_text(
        draw,
        (COVER_WIDTH - pad_x - badge_w, row_y - (badge_h // 2) - 3),
        badge.badge_label,
        badge_font,
        PURE_BLACK,
        tracking=3,
    )
    domain_lines, _ = _wrap_text_lines(
        draw,
        badge.domain_label,
        domain_font,
        max_width=max(200, inner_w - (mark_size + mark_gap + badge_w + 28)),
        max_lines=1,
    )
    if domain_lines:
        draw.text((pad_x, row_y - 16), domain_lines[0], font=domain_font, fill=INK_MUTED)

    # Center woodcut plate illustration
    if sketch_bytes:
        try:
            available_h = max(300, (footer_rule_y - 54) - (header_bottom_y + 24))
            spot_size = min(820, available_h)
            sketch_img = postprocess_ink_sketch(sketch_bytes, target_box=spot_size)
            spot_x = (COVER_WIDTH - spot_size) // 2
            spot_y = header_bottom_y + 24 + max(0, (available_h - spot_size) // 2)
            canvas.paste(sketch_img, (spot_x, spot_y))
        except Exception as exc:
            logger.warning("Failed to post-process woodcut cover (%s); keeping typography.", exc)


def _render_minimal_editorial_cover(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    doc: KindleDocument,
    *,
    source_url: str | None,
    source_type: str,
) -> None:
    """Swiss Editorial pure-typography fine-press cover (zero AI illustration)."""
    # Crisp structural top bar
    draw.rectangle([MARGIN, MARGIN, COVER_WIDTH - MARGIN, MARGIN + 8], fill=PURE_BLACK)

    read_minutes = estimate_read_minutes(doc.markdown_body)
    category = (doc.category or "ARTICLE").strip().upper()
    eyebrow_text = f"{category} · {read_minutes} MIN READ"
    eyebrow_font = _load_font("sans_bold", 30)
    eyebrow_y = MARGIN + 42
    _draw_tracked_text(draw, (MARGIN, eyebrow_y), eyebrow_text, eyebrow_font, INK_DARK, tracking=5)
    _, eyebrow_h = _measure_tracked_text(draw, eyebrow_text, eyebrow_font, tracking=5)

    # Oversized dramatic serif title
    title_font, title_lines, title_size = _fit_title_typography(
        draw,
        doc.title.strip(),
        max_width=CONTENT_WIDTH,
        max_lines=5,
    )
    # Give Swiss Editorial slightly bolder presence if short enough
    if len(title_lines) <= 2 and title_size == 96:
        big_font = _load_font("serif_bold", 112)
        big_lines, big_trunc = _wrap_text_lines(draw, doc.title.strip(), big_font, max_width=CONTENT_WIDTH, max_lines=3)
        if not big_trunc:
            title_font, title_lines, title_size = big_font, big_lines, 112

    line_step = int(round(title_size * 1.15))
    cursor_y = eyebrow_y + eyebrow_h + 72
    for line in title_lines:
        draw.text((MARGIN, cursor_y), line, font=title_font, fill=PURE_BLACK)
        cursor_y += line_step

    # Short accent bar under title
    cursor_y += 38
    draw.rectangle([MARGIN, cursor_y, MARGIN + 160, cursor_y + 4], fill=PURE_BLACK)
    cursor_y += 44

    # Italic serif Author
    author_text = (doc.author or "Unknown").strip()
    author_font = _load_font("serif_italic", 48)
    author_lines, _ = _wrap_text_lines(draw, author_text, author_font, max_width=CONTENT_WIDTH, max_lines=2)
    for line in author_lines:
        draw.text((MARGIN, cursor_y), line, font=author_font, fill=INK_DARK)
        cursor_y += 60

    # Optional 1-sentence editorial deck/summary
    summary_text = (getattr(doc, "summary", "") or "").strip()
    if summary_text:
        cursor_y += 44
        summary_font = _load_font("serif_regular", 40)
        summary_lines, _ = _wrap_text_lines(
            draw,
            summary_text,
            summary_font,
            max_width=int(CONTENT_WIDTH * 0.92),
            max_lines=4,
        )
        for line in summary_lines:
            draw.text((MARGIN, cursor_y), line, font=summary_font, fill=INK_MUTED)
            cursor_y += 56

    # Clean footer colophon
    badge = detect_source_badge(source_url=source_url, source_type=source_type)
    badge_font = _load_font("sans_bold", 28)
    domain_font = _load_font("sans_regular", 30)
    mark_size = 40
    mark_gap = 16

    badge_w, badge_h = _measure_tracked_text(draw, badge.badge_label, badge_font, tracking=3)
    right_block_w = mark_size + mark_gap + badge_w
    right_block_x = COVER_WIDTH - MARGIN - right_block_w
    rule_y = COVER_HEIGHT - MARGIN - 40
    rule_end_x = max(MARGIN + 120, right_block_x - 34)

    draw.line([(MARGIN, rule_y), (rule_end_x, rule_y)], fill=PURE_BLACK, width=3)
    mark_img = _draw_source_mark(badge.kind, size=mark_size)
    canvas.paste(mark_img, (right_block_x, rule_y - (mark_size // 2)))
    _draw_tracked_text(
        draw,
        (right_block_x + mark_size + mark_gap, rule_y - (badge_h // 2) - 4),
        badge.badge_label,
        badge_font,
        PURE_BLACK,
        tracking=3,
    )
    domain_lines, _ = _wrap_text_lines(
        draw,
        badge.domain_label,
        domain_font,
        max_width=max(200, rule_end_x - MARGIN),
        max_lines=1,
    )
    if domain_lines:
        draw.text((MARGIN, rule_y + 20), domain_lines[0], font=domain_font, fill=INK_MUTED)


def render_cover_jpeg(
    doc: KindleDocument,
    *,
    source_url: str | None = None,
    source_type: str = "url",
    sketch_bytes: bytes | None = None,
    cover_style: str = "sketch",
) -> bytes:
    """Deterministically compose the 1500x2000 (3:4) black-and-white Kindle cover JPEG."""
    canvas = Image.new("RGB", (COVER_WIDTH, COVER_HEIGHT), PURE_WHITE)
    draw = ImageDraw.Draw(canvas)

    style = (cover_style or "sketch").strip().lower()
    if style == "woodcut":
        _render_woodcut_cover(
            canvas,
            draw,
            doc,
            source_url=source_url,
            source_type=source_type,
            sketch_bytes=sketch_bytes,
        )
        out = io.BytesIO()
        canvas.save(out, format="JPEG", quality=92, subsampling=0, optimize=True)
        return out.getvalue()

    if style == "minimal":
        _render_minimal_editorial_cover(
            canvas,
            draw,
            doc,
            source_url=source_url,
            source_type=source_type,
        )
        out = io.BytesIO()
        canvas.save(out, format="JPEG", quality=92, subsampling=0, optimize=True)
        return out.getvalue()

    # Default 'sketch' (and legacy 'ai') layout:
    # 1. Top-left uppercase eyebrow: "{CATEGORY} · {N} MIN READ"
    read_minutes = estimate_read_minutes(doc.markdown_body)
    category = (doc.category or "ARTICLE").strip().upper()
    eyebrow_text = f"{category} · {read_minutes} MIN READ"
    eyebrow_font = _load_font("sans_bold", 30)
    eyebrow_y = MARGIN
    _draw_tracked_text(draw, (MARGIN, eyebrow_y), eyebrow_text, eyebrow_font, INK_DARK, tracking=4)
    _, eyebrow_h = _measure_tracked_text(draw, eyebrow_text, eyebrow_font, tracking=4)

    # 2. Classic editorial serif Title (auto-wrapped, max 3-4 lines)
    title_font, title_lines, title_size = _fit_title_typography(
        draw,
        doc.title.strip(),
        max_width=CONTENT_WIDTH,
        max_lines=4,
    )
    line_step = int(round(title_size * 1.16))
    cursor_y = eyebrow_y + eyebrow_h + 42
    for line in title_lines:
        draw.text((MARGIN, cursor_y), line, font=title_font, fill=PURE_BLACK)
        cursor_y += line_step

    # 3. Italic serif Author below title
    author_text = (doc.author or "Unknown").strip()
    author_font = _load_font("serif_italic", 44)
    author_lines, _ = _wrap_text_lines(
        draw,
        author_text,
        author_font,
        max_width=CONTENT_WIDTH,
        max_lines=2,
    )
    cursor_y += 18
    for line in author_lines:
        draw.text((MARGIN, cursor_y), line, font=author_font, fill=INK_DARK)
        cursor_y += 54

    header_bottom_y = cursor_y

    # 4. Bottom footer: crisp horizontal rule stopping left of bottom-right logo,
    #    subtle domain/source label bottom-left, crisp monochrome mark + label bottom-right
    badge = detect_source_badge(source_url=source_url, source_type=source_type)
    badge_font = _load_font("sans_bold", 28)
    domain_font = _load_font("sans_regular", 30)
    mark_size = 40
    mark_gap = 16

    badge_w, badge_h = _measure_tracked_text(draw, badge.badge_label, badge_font, tracking=3)
    right_block_w = mark_size + mark_gap + badge_w
    right_block_x = COVER_WIDTH - MARGIN - right_block_w

    footer_center_y = COVER_HEIGHT - MARGIN - 40
    rule_y = footer_center_y

    # Horizontal rule stops cleanly to the left of the bottom-right logo block
    rule_end_x = max(MARGIN + 120, right_block_x - 34)
    draw.line([(MARGIN, rule_y), (rule_end_x, rule_y)], fill=PURE_BLACK, width=3)

    # Bottom-right monochrome mark + uppercase label vertically centered with the rule
    mark_img = _draw_source_mark(badge.kind, size=mark_size)
    mark_y = rule_y - (mark_size // 2)
    canvas.paste(mark_img, (right_block_x, mark_y))

    badge_text_x = right_block_x + mark_size + mark_gap
    badge_text_y = rule_y - (badge_h // 2) - 4
    _draw_tracked_text(
        draw,
        (badge_text_x, badge_text_y),
        badge.badge_label,
        badge_font,
        PURE_BLACK,
        tracking=3,
    )

    # Subtle bottom-left domain/source label below the horizontal rule
    domain_y = rule_y + 20
    domain_lines, _ = _wrap_text_lines(
        draw,
        badge.domain_label,
        domain_font,
        max_width=max(200, rule_end_x - MARGIN),
        max_lines=1,
    )
    if domain_lines:
        draw.text((MARGIN, domain_y), domain_lines[0], font=domain_font, fill=INK_MUTED)

    # 5. Center spot illustration between header and footer rule
    if sketch_bytes:
        try:
            available_h = max(320, (rule_y - 68) - (header_bottom_y + 44))
            spot_size = min(SPOT_BOX_SIZE, available_h)
            sketch_img = postprocess_ink_sketch(sketch_bytes, target_box=spot_size)
            spot_x = (COVER_WIDTH - spot_size) // 2
            spot_y = header_bottom_y + 44 + max(0, (available_h - spot_size) // 2)
            canvas.paste(sketch_img, (spot_x, spot_y))
        except Exception as exc:
            logger.warning("Failed to post-process cover sketch (%s); keeping typography-only cover.", exc)

    out = io.BytesIO()
    canvas.save(out, format="JPEG", quality=92, subsampling=0, optimize=True)
    return out.getvalue()


def normalize_cover_mode(cover: str | None) -> str | None:
    """Validate optional request-level `cover` parameter ('sketch', 'woodcut', 'minimal', 'ai', 'none')."""
    if cover is None or not cover.strip():
        return None
    normalized = cover.strip().lower()
    if normalized not in VALID_COVER_MODES:
        raise ValueError(
            f"Invalid cover mode {cover!r}. Allowed values: 'sketch', 'woodcut', 'minimal', 'ai', 'none'."
        )
    return normalized


async def generate_cover(
    doc: KindleDocument,
    settings: Settings,
    *,
    source_url: str | None = None,
    source_type: str = "url",
    cover_mode: str | None = None,
    reference_image_bytes: bytes | None = None,
    reference_image_mime: str | None = None,
) -> bytes | None:
    """Generate a 1500x2000 (3:4) Kindle cover JPEG, never failing Kindle delivery.

    - ``cover_mode='none'`` -> returns None (no cover embedded).
    - ``cover_mode='minimal'`` or ``GENERATE_COVERS=false`` -> Swiss Editorial typography-only cover.
    - ``cover_mode='woodcut'`` -> Vintage woodcut/linocut engraving + double-hairline bookplate frame.
    - ``cover_mode='sketch'`` / ``'ai'`` (default) -> Editorial fine-liner monochrome illustration cover.
    """
    mode = normalize_cover_mode(cover_mode)
    if mode == "none":
        return None

    effective_style = "woodcut" if mode == "woodcut" else ("minimal" if mode == "minimal" else "sketch")
    use_ai_sketch = settings.generate_covers and (effective_style in {"sketch", "woodcut"})
    sketch_bytes: bytes | None = None
    if use_ai_sketch:
        sketch_bytes = await generate_sketch_bytes(
            doc,
            settings,
            style=effective_style,
            reference_image_bytes=reference_image_bytes,
            reference_image_mime=reference_image_mime,
        )

    try:
        return await asyncio.to_thread(
            render_cover_jpeg,
            doc,
            source_url=source_url,
            source_type=source_type,
            sketch_bytes=sketch_bytes,
            cover_style=effective_style,
        )
    except Exception as exc:
        logger.warning("Cover rendering failed unexpectedly (%s); continuing without cover.", exc)
        return None
