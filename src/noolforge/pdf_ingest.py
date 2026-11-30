"""PDF inspection, per-page Tamil extractability classification, and direct extraction."""

from __future__ import annotations

import io
from pathlib import Path
import re
import unicodedata

import pymupdf
from PIL import Image

from noolforge.models import (
    BookMetadata,
    ExtractionMode,
    OcrPolicy,
    PageBlock,
    PageData,
    PageImage,
    PageLine,
)
from noolforge.tamil_text import (
    TAMIL_COMBINING_PREFIX_CHARS,
    TAMIL_RANGE_RE,
    strip_outer_punct,
)
from noolforge.tscii_converter import convert_tscii_page_blocks, detect_tscii_kind


UNICODE_SAFE_FONT_RE = re.compile(
    r"(noto|unicode|latha|vijaya|nirmala|mukta|kohinoor|anek|tiro|hind|catamaran|arima|kavivanar|meera)",
    re.IGNORECASE,
)
LEGACY_TAMIL_FONT_RE = re.compile(
    r"(?:^|[^a-z])("
    r"bamini|vanavil|tab(?![a-z])|tab[-_]|tam(?![a-z])|tam[-_](?!il\b)|tscii|tsc[-_]?|"
    r"shree[-_]?lipi|shreelipi|suntommy|murasu|vikatan|dinamani|"
    r"kalaham|mylai|kovai|kalaimagal|tace16|senthamil|elango|amudham|akaram"
    r")",
    re.IGNORECASE,
)

CID_ARTIFACT_RE = re.compile(r"\(cid:\d+\)")
MID_WORD_LEGACY_PUNCT_RE = re.compile(r"[A-Za-z0-9][;[\]^~@{}\\|<>_][A-Za-z0-9]")
ASCII_WORD_RE = re.compile(r"[A-Za-z]{3,}")
ENGLISH_VOWEL_RE = re.compile(r"[aeiouyAEIOUY]")
CORRUPT_MIXED_TAMIL_RE = re.compile(
    r"[\u0B80-\u0BFF][A-Za-z]"
    r"|[A-Za-z][\u0B80-\u0BFF].*[A-Za-z]"
    r"|[\\[\]{}|^~_<>•„‚ƒ†‡ˆŠ‹ŒŽ]"
)


def _bbox_area(bbox: tuple[float, float, float, float]) -> float:
    return max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])


def _is_legacy_font_name(font_name: str) -> bool:
    clean = font_name.split("+", 1)[-1]
    if UNICODE_SAFE_FONT_RE.search(clean):
        return False
    return bool(LEGACY_TAMIL_FONT_RE.search(clean))


def classify_page_extractability(
    page: pymupdf.Page,
    ocr_policy: OcrPolicy = OcrPolicy.AUTO,
) -> tuple[ExtractionMode, str]:
    """Classify whether a PDF page can be extracted directly or requires local OCR."""
    text_dict = page.get_text("dict")
    image_infos = page.get_image_info(xrefs=True)
    page_area = max(1.0, float(page.rect.width * page.rect.height))

    lines_text: list[str] = []
    font_names: set[str] = set()
    for blk in text_dict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for line in blk.get("lines", []):
            spans = line.get("spans", [])
            line_parts: list[str] = []
            for span in spans:
                txt = span.get("text", "")
                if txt:
                    line_parts.append(txt)
                font = span.get("font", "")
                if font:
                    font_names.add(font)
            if line_parts:
                lines_text.append("".join(line_parts))

    raw_text = "\n".join(lines_text)
    non_ws = re.sub(r"\s+", "", raw_text)
    max_img_coverage = max(
        (_bbox_area(tuple(img["bbox"])) / page_area for img in image_infos if "bbox" in img),
        default=0.0,
    )

    if len(non_ws) < 5 and max_img_coverage < 0.05:
        return ExtractionMode.BLANK, "empty_page"

    if ocr_policy == OcrPolicy.ALWAYS:
        return ExtractionMode.OCR, "policy_always"
    if ocr_policy == OcrPolicy.NEVER:
        return ExtractionMode.DIRECT, "policy_never"

    # Scanned / image-only / sparse watermark over scan
    if len(non_ws) < 15:
        return ExtractionMode.OCR, "no_extractable_text"
    if len(non_ws) < 60 and max_img_coverage > 0.55:
        return ExtractionMode.OCR, "scanned_image_with_sparse_overlay"

    # Detect TSCII (standard 1.7 or hybrid PDF-TSCII) and convert directly without OCR
    tscii_kind = detect_tscii_kind(raw_text, font_names)
    if tscii_kind is not None:
        return ExtractionMode.TSCII, tscii_kind

    # Control characters (C0, DEL, C1 0x7F..0x9F), replacement U+FFFD, PUA, unresolved CID, '?' bursts
    c0_c1_repl = sum(
        1
        for ch in non_ws
        if ch == "\ufffd" or ord(ch) < 32 or 0x7F <= ord(ch) <= 0x9F
    )
    if c0_c1_repl >= 2 or (c0_c1_repl / max(1, len(non_ws))) > 0.003:
        return ExtractionMode.OCR, "corrupted_control_or_replacement_chars"

    pua_chars = sum(1 for ch in non_ws if 0xE000 <= ord(ch) <= 0xF8FF)
    cid_chars = sum(len(m) for m in CID_ARTIFACT_RE.findall(raw_text))
    qmark_runs = sum(len(m) for m in re.findall(r"\?{3,}", raw_text))
    if (pua_chars + cid_chars + qmark_runs) >= 4 and (
        (pua_chars + cid_chars + qmark_runs) / max(1, len(non_ws)) > 0.01
    ):
        return ExtractionMode.OCR, "corrupted_unicode_or_pua"

    for fname in font_names:
        if _is_legacy_font_name(fname):
            return ExtractionMode.OCR, f"legacy_tamil_font:{fname.split('+', 1)[-1]}"

    # Check visual-order / hybrid-broken-ToUnicode Tamil (e.g. partial TSCII fonts)
    tokens = raw_text.split()
    tamil_cores = []
    for tok in tokens:
        _, core, _ = strip_outer_punct(tok)
        if core and TAMIL_RANGE_RE.search(core):
            tamil_cores.append(core)

    if len(tamil_cores) >= 3:
        visual_prefix = sum(1 for c in tamil_cores if c[0] in TAMIL_COMBINING_PREFIX_CHARS)
        if visual_prefix >= 2 or (visual_prefix / len(tamil_cores)) > 0.02:
            return ExtractionMode.OCR, "visual_order_tamil_encoding"

        mixed_corrupt = sum(1 for c in tamil_cores if CORRUPT_MIXED_TAMIL_RE.search(c))
        if mixed_corrupt >= 3 and (mixed_corrupt / len(tamil_cores)) > 0.05:
            return ExtractionMode.OCR, "hybrid_corrupted_tamil_encoding"

    # Check Unicode Tamil presence vs legacy non-Unicode Tamil encodings
    tamil_chars = len(TAMIL_RANGE_RE.findall(non_ws))
    if tamil_chars == 0:
        latin1_chars = sum(1 for ch in non_ws if 0x0080 <= ord(ch) <= 0x00FF)
        if latin1_chars / max(1, len(non_ws)) > 0.05:
            return ExtractionMode.OCR, "legacy_latin1_tamil_encoding"

        if tokens:
            mid_punct = sum(1 for tok in tokens if MID_WORD_LEGACY_PUNCT_RE.search(tok))
            semi_end = sum(
                1 for tok in tokens if len(tok) > 2 and tok.endswith(";") and tok[:-1].isalpha()
            )
            if mid_punct / len(tokens) > 0.02 or (len(tokens) >= 10 and semi_end / len(tokens) > 0.08):
                return ExtractionMode.OCR, "legacy_ascii_symbol_encoding"

        ascii_words = ASCII_WORD_RE.findall(raw_text)
        if len(ascii_words) >= 10:
            vowelless = sum(1 for w in ascii_words if not ENGLISH_VOWEL_RE.search(w))
            if vowelless / len(ascii_words) > 0.35:
                return ExtractionMode.OCR, "unmapped_non_unicode_glyphs"

    return ExtractionMode.DIRECT, "clean_unicode_text"


def _join_line_spans(spans: list[dict]) -> tuple[str, float, bool, bool]:
    """Reconstruct one visual text line from PyMuPDF spans with proper spacing."""
    parts: list[str] = []
    weighted_sizes: list[tuple[float, int]] = []
    bold_chars = 0
    italic_chars = 0
    total_chars = 0
    prev_x2: float | None = None

    for span in spans:
        txt = unicodedata.normalize("NFC", span.get("text", ""))
        if not txt:
            continue
        bbox = span.get("bbox", (0.0, 0.0, 0.0, 0.0))
        x1, _, x2, _ = bbox
        size = float(span.get("size", 12.0))
        flags = int(span.get("flags", 0))

        if prev_x2 is not None and parts:
            gap = x1 - prev_x2
            if (
                gap > 0.18 * size
                and not parts[-1].endswith((" ", "\t", "\n"))
                and not txt.startswith((" ", "\t", "\n"))
            ):
                parts.append(" ")

        parts.append(txt)
        prev_x2 = x2

        n = len(txt.strip())
        if n > 0:
            weighted_sizes.append((size, n))
            total_chars += n
            if flags & 16:
                bold_chars += n
            if flags & 2:
                italic_chars += n

    joined = "".join(parts).strip()
    if not weighted_sizes:
        return joined, 0.0, False, False
    avg_size = sum(s * w for s, w in weighted_sizes) / sum(w for _, w in weighted_sizes)
    is_bold = total_chars > 0 and (bold_chars / total_chars) >= 0.6
    is_italic = total_chars > 0 and (italic_chars / total_chars) >= 0.6
    return joined, avg_size, is_bold, is_italic


def sort_blocks_reading_order(blocks: list[PageBlock], page_width: float) -> list[PageBlock]:
    """Order blocks naturally, handling two-column pages without interleaving columns."""
    if len(blocks) < 4:
        return sorted(blocks, key=lambda b: (round(b.y1, 1), round(b.x1, 1)))

    mid_x = page_width / 2.0
    left_blocks = [b for b in blocks if b.x2 <= mid_x + 0.02 * page_width]
    left_ids = {id(b) for b in left_blocks}
    right_blocks = [
        b for b in blocks if id(b) not in left_ids and b.x1 >= mid_x - 0.02 * page_width
    ]
    right_ids = {id(b) for b in right_blocks}
    spanning = [b for b in blocks if id(b) not in left_ids and id(b) not in right_ids]

    if len(left_blocks) >= 2 and len(right_blocks) >= 2:
        l_top = min(b.y1 for b in left_blocks)
        l_bot = max(b.y2 for b in left_blocks)
        r_top = min(b.y1 for b in right_blocks)
        r_bot = max(b.y2 for b in right_blocks)
        overlap = min(l_bot, r_bot) - max(l_top, r_top)
        if overlap > 0.25 * min(l_bot - l_top, r_bot - r_top):
            # Keep spanning top headers first, then left column, then right column, then spanning footers
            col_top = min(l_top, r_top)
            col_bot = max(l_bot, r_bot)
            top_span = sorted((b for b in spanning if b.y2 <= col_top + 10), key=lambda b: (b.y1, b.x1))
            mid_span = sorted((b for b in spanning if col_top + 10 < b.y2 < col_bot - 10), key=lambda b: (b.y1, b.x1))
            bot_span = sorted((b for b in spanning if b.y2 >= col_bot - 10), key=lambda b: (b.y1, b.x1))
            if not mid_span:
                return (
                    top_span
                    + sorted(left_blocks, key=lambda b: (b.y1, b.x1))
                    + sorted(right_blocks, key=lambda b: (b.y1, b.x1))
                    + bot_span
                )

    return sorted(blocks, key=lambda b: (round(b.y1, 1), round(b.x1, 1)))


def _coalesce_adjacent_blocks(blocks: list[PageBlock], page_width: float) -> list[PageBlock]:
    """Merge consecutive single-spaced PyMuPDF blocks that belong to the same prose/poem block."""
    if len(blocks) < 2:
        return blocks

    merged: list[PageBlock] = [blocks[0]]
    list_prefix_re = re.compile(r"^(?:\d{1,2}\.\s+|[•●▪➢➤\-]\s+)")

    for nxt in blocks[1:]:
        prev = merged[-1]
        prev_last = prev.lines[-1]
        nxt_first = nxt.lines[0]
        line_h = max(prev_last.height, nxt_first.height, prev.avg_font_size, 8.0)
        v_gap = nxt.y1 - prev.y2

        same_style = (
            prev.is_bold == nxt.is_bold
            and abs(prev.avg_font_size - nxt.avg_font_size) <= 0.15 * max(prev.avg_font_size, 1.0)
        )
        same_margin = abs(prev.x1 - nxt.x1) <= max(12.0, 0.04 * page_width)
        close_vert = -0.25 * line_h <= v_gap <= 0.55 * line_h
        prev_ends_terminal = prev_last.text.strip().endswith((".", "?", "!", "…", "”", "’", ")", "]"))
        nxt_is_list = bool(list_prefix_re.match(nxt_first.text.strip()))

        # Merge if same style + aligned margin + single line spacing, unless prev clearly ended a short paragraph
        # or next starts a new list item. Never split a mid-sentence line wrap.
        prev_short_para_end = prev_ends_terminal and (prev_last.x2 < prev.x2 - 0.15 * max(prev.width, 1.0))
        if (
            same_style
            and same_margin
            and close_vert
            and not nxt_is_list
            and (not prev_short_para_end or not prev_ends_terminal)
        ):
            combined_lines = prev.lines + nxt.lines
            sizes = [ln.font_size for ln in combined_lines if ln.font_size > 0]
            merged[-1] = PageBlock(
                lines=combined_lines,
                x1=min(prev.x1, nxt.x1),
                y1=min(prev.y1, nxt.y1),
                x2=max(prev.x2, nxt.x2),
                y2=max(prev.y2, nxt.y2),
                avg_font_size=(sum(sizes) / len(sizes)) if sizes else prev.avg_font_size,
                is_bold=prev.is_bold,
                source=prev.source,
            )
        else:
            merged.append(nxt)

    return merged


def _normalize_image_bytes(raw_bytes: bytes, ext: str) -> tuple[bytes, str]:
    """Normalize extracted or loaded image bytes to JPEG or PNG."""
    norm = ext.lower().lstrip(".")
    if norm in ("jpeg", "jpg"):
        return raw_bytes, "jpg"
    if norm == "png":
        return raw_bytes, "png"
    with Image.open(io.BytesIO(raw_bytes)) as im:
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="PNG")
        return buf.getvalue(), "png"


def load_external_cover_image(image_path: Path) -> tuple[bytes, str]:
    """Load an external cover image file as normalized (bytes, 'jpg'|'png')."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Cover image does not exist: {image_path}")
    raw_bytes = image_path.read_bytes()
    ext = image_path.suffix.lower().lstrip(".") or "png"
    if ext not in ("jpg", "jpeg", "png"):
        with Image.open(io.BytesIO(raw_bytes)) as im:
            ext = (im.format or "PNG").lower()
    return _normalize_image_bytes(raw_bytes, ext)


def extract_pdf_cover_image(
    doc: pymupdf.Document,
    page_num: int = 1,
    allow_rasterize: bool = False,
) -> tuple[bytes, str] | None:
    """Extract a prominent embedded cover image from page_num, optionally rasterizing the page."""
    if page_num < 1 or page_num > len(doc):
        raise ValueError(f"Cover page {page_num} out of range (1..{len(doc)})")

    page = doc[page_num - 1]
    page_rect = page.rect
    page_area = max(1.0, float(page_rect.width * page_rect.height))
    non_ws_chars = len(re.sub(r"\s+", "", page.get_text("text") or ""))
    min_coverage = 0.35 if non_ws_chars < 60 else 0.55

    best_score = (0.0, 0)
    best_xref = 0
    for info in page.get_image_info(xrefs=True):
        xref = int(info.get("xref", 0))
        bbox = info.get("bbox")
        if xref <= 0 or not bbox:
            continue
        pw = int(info.get("width", 0))
        ph = int(info.get("height", 0))
        if pw < 64 or ph < 64:
            continue
        clipped = pymupdf.Rect(bbox) & page_rect
        if clipped.is_empty:
            continue
        coverage = float(clipped.width * clipped.height) / page_area
        if coverage < min_coverage:
            continue
        score = (coverage, pw * ph)
        if score > best_score:
            best_score = score
            best_xref = xref

    if best_xref > 0:
        extracted = doc.extract_image(best_xref)
        if extracted and extracted.get("image"):
            return _normalize_image_bytes(
                bytes(extracted["image"]),
                str(extracted.get("ext", "png")),
            )

    if allow_rasterize:
        target_dpi = min(400, max(250, round(1600.0 * 72.0 / max(1.0, float(page_rect.width)))))
        pix = page.get_pixmap(dpi=target_dpi, alpha=False)
        return pix.tobytes("png"), "png"

    return None


def extract_page_images(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    allow_full_page: bool = False,
) -> list[PageImage]:
    """Extract embedded non-background raster images positioned on a page."""
    page_area = max(1.0, float(page.rect.width * page.rect.height))
    seen_xrefs: set[int] = set()
    images: list[PageImage] = []

    for info in page.get_image_info(xrefs=True):
        xref = int(info.get("xref", 0))
        bbox = info.get("bbox")
        if xref <= 0 or not bbox or xref in seen_xrefs:
            continue
        x1, y1, x2, y2 = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
        bw, bh = x2 - x1, y2 - y1
        if bw < 36 or bh < 36:
            continue
        if int(info.get("width", 0)) < 48 or int(info.get("height", 0)) < 48:
            continue
        coverage = (bw * bh) / page_area
        if not allow_full_page and coverage > 0.90:
            continue

        extracted = doc.extract_image(xref)
        if not extracted or not extracted.get("image"):
            continue
        raw_bytes, ext = _normalize_image_bytes(
            bytes(extracted["image"]),
            str(extracted.get("ext", "png")),
        )

        seen_xrefs.add(xref)
        images.append(PageImage(data=raw_bytes, ext=ext, x1=x1, y1=y1, x2=x2, y2=y2))

    images.sort(key=lambda im: (round(im.y1, 1), round(im.x1, 1)))
    return images


def extract_direct_page(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    page_num: int,
    reason: str = "clean_unicode_text",
) -> PageData:
    """Extract structured blocks, font sizes, and embedded images directly from a PDF page."""
    width = float(page.rect.width)
    height = float(page.rect.height)
    text_dict = page.get_text("dict")
    blocks: list[PageBlock] = []

    for raw_blk in text_dict.get("blocks", []):
        if raw_blk.get("type") != 0:
            continue
        page_lines: list[PageLine] = []
        for raw_ln in raw_blk.get("lines", []):
            txt, avg_sz, is_bold, is_italic = _join_line_spans(raw_ln.get("spans", []))
            if not txt:
                continue
            lb = raw_ln.get("bbox", raw_blk.get("bbox", (0.0, 0.0, 0.0, 0.0)))
            page_lines.append(
                PageLine(
                    text=txt,
                    x1=float(lb[0]),
                    y1=float(lb[1]),
                    x2=float(lb[2]),
                    y2=float(lb[3]),
                    font_size=avg_sz,
                    is_bold=is_bold,
                    is_italic=is_italic,
                    confidence=1.0,
                )
            )
        if not page_lines:
            continue
        bx1 = min(ln.x1 for ln in page_lines)
        by1 = min(ln.y1 for ln in page_lines)
        bx2 = max(ln.x2 for ln in page_lines)
        by2 = max(ln.y2 for ln in page_lines)
        sizes = [ln.font_size for ln in page_lines if ln.font_size > 0]
        blk_size = sum(sizes) / len(sizes) if sizes else 0.0
        blk_bold = sum(1 for ln in page_lines if ln.is_bold) >= (len(page_lines) / 2.0)
        blocks.append(
            PageBlock(
                lines=page_lines,
                x1=bx1,
                y1=by1,
                x2=bx2,
                y2=by2,
                avg_font_size=blk_size,
                is_bold=blk_bold,
                source=ExtractionMode.DIRECT,
            )
        )

    blocks = sort_blocks_reading_order(blocks, width)
    blocks = _coalesce_adjacent_blocks(blocks, width)
    allow_full = len(blocks) == 0
    images = extract_page_images(doc, page, allow_full_page=allow_full)

    return PageData(
        page_num=page_num,
        width=width,
        height=height,
        mode=ExtractionMode.DIRECT,
        reason=reason,
        blocks=blocks,
        images=images,
    )


def extract_tscii_page(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    page_num: int,
    reason: str = "standard_tscii",
) -> PageData:
    """Extract a TSCII-encoded PDF page directly and convert its text blocks to Unicode."""
    raw_page = extract_direct_page(doc, page, page_num, reason=reason)
    return convert_tscii_page_blocks(raw_page, reason=reason)


def render_page_for_ocr(
    page: pymupdf.Page,
    out_path: Path,
    dpi: int = 220,
    max_pixel_side: int = 2200,
) -> tuple[int, int]:
    """Render a PDF page to an RGB PNG image sized appropriately for local OCR."""
    rect = page.rect
    scale = dpi / 72.0
    max_pt = max(float(rect.width), float(rect.height), 1.0)
    if max_pt * scale > max_pixel_side:
        scale = max_pixel_side / max_pt
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(out_path))
    return int(pix.width), int(pix.height)


def extract_book_metadata(doc: pymupdf.Document, pdf_path: Path) -> BookMetadata:
    """Read title, author, publisher, and PDF outline bookmarks."""
    meta = doc.metadata or {}
    raw_title = (meta.get("title") or "").strip()
    raw_author = (meta.get("author") or "").strip()
    fallback_title = pdf_path.stem.replace("_", " ").strip() or "Tamil Book"
    title = raw_title if raw_title and raw_title.lower() != "untitled" else fallback_title
    authors = raw_author or "Unknown Author"

    toc_outline: list[tuple[int, str, int]] = []
    for item in doc.get_toc(simple=True):
        if len(item) >= 3:
            lvl, heading, pno = int(item[0]), str(item[1]).strip(), int(item[2])
            if heading and pno >= 1:
                toc_outline.append((lvl, unicodedata.normalize("NFC", heading), pno))

    return BookMetadata(
        title=unicodedata.normalize("NFC", title),
        authors=unicodedata.normalize("NFC", authors),
        publisher="",
        language="ta",
        toc_outline=toc_outline,
    )
