"""Local Tamil OCR engine wrapper around gnana70/tamil_ocr (ocr_tamil)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from statistics import median
from typing import Any
import unicodedata

import pymupdf

from noolforge.models import ExtractionMode, PageBlock, PageData, PageImage, PageLine
from noolforge.pdf_ingest import extract_page_images, render_page_for_ocr, sort_blocks_reading_order


@dataclass
class OcrWord:
    """Single word detection from ocr_tamil scaled to PDF page coordinates."""

    text: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float
    line_num: int


@dataclass
class OcrConfig:
    """Configuration options for local ocr_tamil inference."""

    dpi: int = 220
    device: str = "auto"  # "auto" | "cpu" | "cuda"
    batch_size: int = 32
    recognize_thres: float = 0.55
    tamil_model_path: str | None = None
    detect_model_path: str | None = None
    use_cache: bool = True


def _poly_to_rect(poly: Any) -> tuple[float, float, float, float]:
    xs = [float(pt[0]) for pt in poly]
    ys = [float(pt[1]) for pt in poly]
    return min(xs), min(ys), max(xs), max(ys)


def parse_ocr_details(
    raw_items: list[Any],
    page_width: float,
    page_height: float,
    img_width: int,
    img_height: int,
) -> list[OcrWord]:
    """Parse ocr_tamil details=2 items into PDF-coordinate OcrWord objects."""
    sx = page_width / max(1, img_width)
    sy = page_height / max(1, img_height)
    words: list[OcrWord] = []

    for item in raw_items:
        if not isinstance(item, (list, tuple)) or len(item) < 3:
            continue
        raw_text, conf, meta = item[0], item[1], item[2]
        text = unicodedata.normalize("NFC", str(raw_text or "")).strip()
        if not text:
            continue
        if not isinstance(meta, (list, tuple)) or len(meta) < 2:
            continue
        poly, line_num = meta[0], int(meta[1])
        x1, y1, x2, y2 = _poly_to_rect(poly)
        words.append(
            OcrWord(
                text=text,
                confidence=float(conf),
                x1=x1 * sx,
                y1=y1 * sy,
                x2=x2 * sx,
                y2=y2 * sy,
                line_num=line_num,
            )
        )
    return words


def _words_to_lines(words: list[OcrWord], page_width: float) -> list[PageLine]:
    """Group detected words into horizontal PageLines, splitting wide column gutters."""
    if not words:
        return []

    by_row: dict[int, list[OcrWord]] = {}
    for w in words:
        by_row.setdefault(w.line_num, []).append(w)

    lines: list[PageLine] = []
    for line_num in sorted(by_row):
        row_words = sorted(by_row[line_num], key=lambda w: (w.x1, w.y1))
        heights = [max(4.0, w.y2 - w.y1) for w in row_words]
        row_h = median(heights) if heights else 12.0
        gutter_threshold = max(4.0 * row_h, 0.14 * page_width)

        segments: list[list[OcrWord]] = [[row_words[0]]]
        for w in row_words[1:]:
            prev = segments[-1][-1]
            if (w.x1 - prev.x2) > gutter_threshold:
                segments.append([w])
            else:
                segments[-1].append(w)

        for seg in segments:
            text = " ".join(w.text for w in seg if w.text)
            if not text.strip():
                continue
            x1 = min(w.x1 for w in seg)
            y1 = min(w.y1 for w in seg)
            x2 = max(w.x2 for w in seg)
            y2 = max(w.y2 for w in seg)
            avg_conf = sum(w.confidence for w in seg) / len(seg)
            est_font_size = 0.78 * max(4.0, y2 - y1)
            lines.append(
                PageLine(
                    text=text,
                    x1=x1,
                    y1=y1,
                    x2=x2,
                    y2=y2,
                    font_size=est_font_size,
                    is_bold=False,
                    is_italic=False,
                    confidence=avg_conf,
                )
            )
    return lines


def words_to_blocks(
    words: list[OcrWord],
    page_width: float,
    page_height: float,
) -> list[PageBlock]:
    """Reconstruct PageBlocks from OCR word boxes preserving columns and paragraph breaks."""
    lines = _words_to_lines(words, page_width)
    if not lines:
        return []

    heights = [max(4.0, ln.height) for ln in lines]
    med_h = median(heights) if heights else 12.0

    # Group lines that share horizontal column bands and vertical proximity
    lines_sorted = sorted(lines, key=lambda ln: (round(ln.y1, 1), round(ln.x1, 1)))
    blocks: list[PageBlock] = []

    def _finish_block(seg_lines: list[PageLine]) -> PageBlock:
        bx1 = min(ln.x1 for ln in seg_lines)
        by1 = min(ln.y1 for ln in seg_lines)
        bx2 = max(ln.x2 for ln in seg_lines)
        by2 = max(ln.y2 for ln in seg_lines)
        avg_sz = sum(ln.font_size for ln in seg_lines) / len(seg_lines)
        return PageBlock(
            lines=seg_lines,
            x1=bx1,
            y1=by1,
            x2=bx2,
            y2=by2,
            avg_font_size=avg_sz,
            is_bold=False,
            source=ExtractionMode.OCR,
        )

    # First cluster into column-coherent sequences
    mid_x = page_width / 2.0
    left_lines = [ln for ln in lines_sorted if ln.x2 <= mid_x + 0.04 * page_width]
    right_lines = [ln for ln in lines_sorted if ln.x1 >= mid_x - 0.04 * page_width]
    other_lines = [ln for ln in lines_sorted if ln not in left_lines and ln not in right_lines]

    is_two_col = False
    if len(left_lines) >= 2 and len(right_lines) >= 2:
        l_top, l_bot = min(ln.y1 for ln in left_lines), max(ln.y2 for ln in left_lines)
        r_top, r_bot = min(ln.y1 for ln in right_lines), max(ln.y2 for ln in right_lines)
        overlap = min(l_bot, r_bot) - max(l_top, r_top)
        if overlap > 0.25 * min(l_bot - l_top, r_bot - r_top):
            is_two_col = True

    if is_two_col:
        sequences = [
            sorted([ln for ln in other_lines if ln.y2 <= min(l_top, r_top) + 10], key=lambda l: (l.y1, l.x1)),
            sorted(left_lines, key=lambda l: (l.y1, l.x1)),
            sorted(right_lines, key=lambda l: (l.y1, l.x1)),
            sorted([ln for ln in other_lines if ln.y2 > min(l_top, r_top) + 10], key=lambda l: (l.y1, l.x1)),
        ]
    else:
        sequences = [lines_sorted]

    for seq in sequences:
        if not seq:
            continue
        cur_lines: list[PageLine] = [seq[0]]
        for ln in seq[1:]:
            prev = cur_lines[-1]
            v_gap = ln.y1 - prev.y2
            min_h = max(4.0, min(prev.height, ln.height))
            h_diff_ratio = abs(ln.height - prev.height) / min_h
            # Start new block on large vertical gap or strong font height shift
            if v_gap > max(0.85 * med_h, 1.6 * min_h) or h_diff_ratio > 0.42:
                blocks.append(_finish_block(cur_lines))
                cur_lines = [ln]
            else:
                cur_lines.append(ln)
        if cur_lines:
            blocks.append(_finish_block(cur_lines))

    return sort_blocks_reading_order(blocks, page_width)


def _has_words_inside(img: PageImage, words: list[OcrWord]) -> bool:
    """Return True if any recognized OCR word center falls inside the image bounds."""
    for w in words:
        cx = (w.x1 + w.x2) / 2.0
        cy = (w.y1 + w.y2) / 2.0
        if img.x1 <= cx <= img.x2 and img.y1 <= cy <= img.y2:
            return True
    return False


class TamilOcrEngine:
    """Lazy wrapper around ocr_tamil.ocr.OCR with disk caching."""

    def __init__(self, config: OcrConfig | None = None, cache_dir: Path | None = None) -> None:
        self.config = config or OcrConfig()
        self.cache_dir = cache_dir
        self._ocr: Any = None

    def _ensure_model(self) -> Any:
        if self._ocr is not None:
            return self._ocr

        import torch
        from ocr_tamil.ocr import OCR

        if self.config.device == "cpu":
            enable_cuda = False
        elif self.config.device == "cuda":
            enable_cuda = True
        else:
            enable_cuda = torch.cuda.is_available()

        try:
            self._ocr = OCR(
                detect=True,
                tamil_model_path=self.config.tamil_model_path,
                detect_model_path=self.config.detect_model_path,
                enable_cuda=enable_cuda,
                batch_size=self.config.batch_size,
                details=2,
                recognize_thres=self.config.recognize_thres,
            )
        except Exception as exc:
            raise RuntimeError(
                "Failed to initialize local ocr_tamil engine. Ensure CRAFT and PARSeq model "
                "weights are reachable or pass --tamil-model-path / --detect-model-path."
            ) from exc
        return self._ocr

    def _cache_path(self, pdf_fingerprint: str, page_num: int) -> Path | None:
        if not self.config.use_cache or self.cache_dir is None:
            return None
        return self.cache_dir / f"page_{page_num:04d}_{pdf_fingerprint[:12]}.json"

    def process_page(
        self,
        doc: pymupdf.Document,
        page: pymupdf.Page,
        page_num: int,
        pdf_fingerprint: str,
        scratch_dir: Path,
        reason: str = "ocr_fallback",
    ) -> PageData:
        """Run local ocr_tamil on a PDF page (or load from disk cache) and return PageData."""
        page_w = float(page.rect.width)
        page_h = float(page.rect.height)
        cache_file = self._cache_path(pdf_fingerprint, page_num)

        words: list[OcrWord] | None = None
        if cache_file is not None and cache_file.is_file():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if (
                    cached.get("dpi") == self.config.dpi
                    and cached.get("recognize_thres") == self.config.recognize_thres
                ):
                    words = [OcrWord(**w) for w in cached.get("words", [])]
            except (OSError, ValueError, TypeError):
                words = None

        if words is None:
            img_path = scratch_dir / f"ocr_page_{page_num:04d}.png"
            try:
                img_w, img_h = render_page_for_ocr(page, img_path, dpi=self.config.dpi)
                ocr = self._ensure_model()
                raw_batches = ocr.predict([str(img_path)])
                raw_items = raw_batches[0] if raw_batches else []
                words = parse_ocr_details(raw_items, page_w, page_h, img_w, img_h)
            finally:
                img_path.unlink(missing_ok=True)

            if cache_file is not None:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                payload = {
                    "page_num": page_num,
                    "dpi": self.config.dpi,
                    "recognize_thres": self.config.recognize_thres,
                    "words": [w.__dict__ for w in words],
                }
                cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        blocks = words_to_blocks(words, page_w, page_h)

        # Preserve embedded illustrations only when no OCR words lie inside them
        # (never treat a scanned text page image as an illustration figure).
        candidates = extract_page_images(doc, page, allow_full_page=(len(blocks) == 0))
        non_text_images = [im for im in candidates if not _has_words_inside(im, words)]

        return PageData(
            page_num=page_num,
            width=page_w,
            height=page_h,
            mode=ExtractionMode.OCR,
            reason=reason,
            blocks=blocks,
            images=non_text_images,
        )


def compute_pdf_fingerprint(pdf_path: Path) -> str:
    """Compute a fast stable content fingerprint for OCR cache invalidation."""
    h = hashlib.sha256()
    size = pdf_path.stat().st_size
    h.update(str(size).encode("utf-8"))
    with pdf_path.open("rb") as fh:
        h.update(fh.read(1024 * 1024))
    return h.hexdigest()
