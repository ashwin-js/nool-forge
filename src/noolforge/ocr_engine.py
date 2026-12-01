"""Dual-mode Tamil OCR engine powered by PaddleOCR (local PP-OCRv5 or cloud APIs)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import median
import tempfile
import time
from typing import Any, Mapping
import unicodedata
import uuid

import pymupdf
import requests

from noolforge.models import (
    ExtractionMode,
    OcrMode,
    OcrProvider,
    PageBlock,
    PageData,
    PageImage,
    PageLine,
)
from noolforge.pdf_ingest import extract_page_images, render_page_for_ocr, sort_blocks_reading_order


OCR_CACHE_VERSION = 2

DEFAULT_DET_MODEL = "PP-OCRv5_mobile_det"
DEFAULT_REC_MODEL = "ta_PP-OCRv5_mobile_rec"
DEFAULT_BAIDU_MODEL = "PaddleOCR-VL-1.6"
DEFAULT_OPENPARSER_MODEL = "paddleocr-vl-1.6"

DEFAULT_BAIDU_BASE_URL = "https://paddleocr.aistudio-app.com/api/v2/ocr/jobs"
DEFAULT_OPENPARSER_BASE_URL = "https://api.openparser.dev"

BAIDU_TOKEN_ENV_VARS = (
    "AISTUDIO_ACCESS_TOKEN",
    "BAIDU_AISTUDIO_TOKEN",
    "PADDLEOCR_ACCESS_TOKEN",
)
OPENPARSER_TOKEN_ENV_VARS = ("OPENPARSER_API_KEY",)

_VISUAL_ONLY_LABELS = {"image", "figure", "chart", "seal", "figure_table"}
_HEADING_LABELS = {"doc_title", "title", "paragraph_title", "heading", "section_heading"}


@dataclass
class OcrSegment:
    """Single detected text segment or line scaled to PDF page point coordinates."""

    text: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float
    is_bold: bool = False


@dataclass
class OcrConfig:
    """Configuration options for local and cloud API PaddleOCR inference."""

    mode: OcrMode = OcrMode.AUTO
    provider: OcrProvider = OcrProvider.AUTO
    dpi: int = 220
    device: str = "auto"  # "auto" | "cpu" | "gpu" | "cuda" | "gpu:N"
    score_thres: float = 0.35
    det_model_name: str = DEFAULT_DET_MODEL
    rec_model_name: str = DEFAULT_REC_MODEL
    det_model_dir: str | None = None
    rec_model_dir: str | None = None
    rec_hf_repo: str | None = None
    use_doc_orientation: bool = False
    use_textline_orientation: bool = False
    api_model: str | None = None
    api_batch_size: int = 15
    api_timeout_s: float = 300.0
    api_poll_interval_s: float = 2.0
    baidu_base_url: str = DEFAULT_BAIDU_BASE_URL
    openparser_base_url: str = DEFAULT_OPENPARSER_BASE_URL
    use_cache: bool = True


@dataclass(frozen=True)
class ResolvedOcrBackend:
    """Resolved OCR backend selection after inspecting config and environment variables."""

    backend: str  # "local" | "baidu" | "openparser"
    model: str
    token: str | None = None
    token_env: str | None = None

    @property
    def summary(self) -> str:
        if self.backend == "local":
            return f"local ({self.model})"
        return f"api/{self.backend} ({self.model} via {self.token_env})"


def _first_env_token(environ: Mapping[str, str], names: tuple[str, ...]) -> tuple[str | None, str | None]:
    for name in names:
        val = (environ.get(name) or "").strip()
        if val:
            return val, name
    return None, None


def resolve_ocr_backend(
    config: OcrConfig,
    environ: Mapping[str, str] | None = None,
) -> ResolvedOcrBackend:
    """Resolve whether OCR executes via local PaddleOCR, Baidu AI Studio, or OpenParser."""
    env = os.environ if environ is None else environ
    mode = OcrMode(config.mode)
    provider = OcrProvider(config.provider)

    det_label = config.det_model_dir or config.det_model_name
    rec_label = config.rec_model_dir or config.rec_hf_repo or config.rec_model_name
    local_backend = ResolvedOcrBackend(
        backend="local",
        model=f"{det_label}+{rec_label}",
    )

    if mode == OcrMode.LOCAL:
        return local_backend

    baidu_tok, baidu_env = _first_env_token(env, BAIDU_TOKEN_ENV_VARS)
    op_tok, op_env = _first_env_token(env, OPENPARSER_TOKEN_ENV_VARS)

    if provider == OcrProvider.BAIDU:
        if not baidu_tok:
            vars_list = ", ".join(BAIDU_TOKEN_ENV_VARS)
            raise RuntimeError(
                f"Baidu AI Studio OCR selected, but no token found in environment ({vars_list})."
            )
        return ResolvedOcrBackend(
            backend="baidu",
            model=config.api_model or DEFAULT_BAIDU_MODEL,
            token=baidu_tok,
            token_env=baidu_env,
        )

    if provider == OcrProvider.OPENPARSER:
        if not op_tok:
            vars_list = ", ".join(OPENPARSER_TOKEN_ENV_VARS)
            raise RuntimeError(
                f"OpenParser OCR selected, but no token found in environment ({vars_list})."
            )
        return ResolvedOcrBackend(
            backend="openparser",
            model=config.api_model or DEFAULT_OPENPARSER_MODEL,
            token=op_tok,
            token_env=op_env,
        )

    # provider == AUTO: Baidu AI Studio takes precedence over OpenParser if both tokens exist
    if baidu_tok:
        return ResolvedOcrBackend(
            backend="baidu",
            model=config.api_model or DEFAULT_BAIDU_MODEL,
            token=baidu_tok,
            token_env=baidu_env,
        )
    if op_tok:
        return ResolvedOcrBackend(
            backend="openparser",
            model=config.api_model or DEFAULT_OPENPARSER_MODEL,
            token=op_tok,
            token_env=op_env,
        )

    if mode == OcrMode.API:
        all_vars = ", ".join(BAIDU_TOKEN_ENV_VARS + OPENPARSER_TOKEN_ENV_VARS)
        raise RuntimeError(
            f"OCR mode 'api' requested, but no API token environment variable is set ({all_vars})."
        )

    return local_backend


def _clamp_box(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    page_width: float,
    page_height: float,
) -> tuple[float, float, float, float]:
    cx1 = max(0.0, min(float(x1), page_width))
    cy1 = max(0.0, min(float(y1), page_height))
    cx2 = max(0.0, min(float(x2), page_width))
    cy2 = max(0.0, min(float(y2), page_height))
    if cx2 < cx1:
        cx1, cx2 = cx2, cx1
    if cy2 < cy1:
        cy1, cy2 = cy2, cy1
    return cx1, cy1, cx2, cy2


def _geom_to_rect(geom: Any) -> tuple[float, float, float, float] | None:
    """Convert a PaddleOCR 4-point polygon or [x1, y1, x2, y2] box to (x1, y1, x2, y2)."""
    if geom is None:
        return None
    if hasattr(geom, "tolist"):
        geom = geom.tolist()
    if not isinstance(geom, (list, tuple)) or not geom:
        return None
    if len(geom) == 4 and all(isinstance(v, (int, float)) for v in geom):
        return float(geom[0]), float(geom[1]), float(geom[2]), float(geom[3])
    xs: list[float] = []
    ys: list[float] = []
    for pt in geom:
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            xs.append(float(pt[0]))
            ys.append(float(pt[1]))
    if not xs or not ys:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _extract_result_mapping(raw_res: Any) -> dict[str, Any]:
    """Unwrap PaddleOCR 3.x Result object or raw dict into a normalized dictionary."""
    if raw_res is None:
        return {}
    if isinstance(raw_res, dict):
        inner = raw_res.get("res")
        return dict(inner) if isinstance(inner, dict) else raw_res
    json_attr = getattr(raw_res, "json", None)
    if callable(json_attr):
        json_attr = json_attr()
    if isinstance(json_attr, dict):
        inner = json_attr.get("res")
        return dict(inner) if isinstance(inner, dict) else json_attr
    if hasattr(raw_res, "get"):
        return {
            "rec_texts": raw_res.get("rec_texts"),
            "rec_scores": raw_res.get("rec_scores"),
            "dt_polys": raw_res.get("dt_polys"),
            "rec_polys": raw_res.get("rec_polys"),
            "rec_boxes": raw_res.get("rec_boxes"),
        }
    return {}


def parse_paddle_ocr_result(
    raw_res: Any,
    page_width: float,
    page_height: float,
    img_width: int,
    img_height: int,
    score_thres: float = 0.35,
) -> list[OcrSegment]:
    """Parse PaddleOCR 3.x prediction output into PDF-coordinate OcrSegment objects."""
    data = _extract_result_mapping(raw_res)
    rec_texts = list(data.get("rec_texts") or [])
    if not rec_texts:
        return []

    raw_scores = list(data.get("rec_scores") or [])
    if len(raw_scores) < len(rec_texts):
        raw_scores.extend([1.0] * (len(rec_texts) - len(raw_scores)))

    # Prefer rec_polys / rec_boxes because PaddleOCR aligns them 1-to-1 with rec_texts
    # after score filtering and aspect-ratio batch sorting; fall back to dt_polys for mocks.
    geoms = data.get("rec_polys")
    if geoms is None or len(geoms) == 0:
        geoms = data.get("rec_boxes")
    if geoms is None or len(geoms) == 0:
        geoms = data.get("dt_polys")
    if geoms is None:
        return []
    geom_list = geoms.tolist() if hasattr(geoms, "tolist") else list(geoms)

    sx = page_width / max(1, img_width)
    sy = page_height / max(1, img_height)
    segments: list[OcrSegment] = []

    for raw_text, raw_score, geom in zip(rec_texts, raw_scores, geom_list):
        text = unicodedata.normalize("NFC", str(raw_text or "")).strip()
        if not text:
            continue
        conf = float(raw_score)
        if conf < score_thres:
            continue
        rect = _geom_to_rect(geom)
        if rect is None:
            continue
        x1, y1, x2, y2 = _clamp_box(
            rect[0] * sx,
            rect[1] * sy,
            rect[2] * sx,
            rect[3] * sy,
            page_width,
            page_height,
        )
        if x2 <= x1 or y2 <= y1:
            continue
        segments.append(
            OcrSegment(
                text=text,
                confidence=conf,
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
            )
        )

    return segments


def segments_to_lines(segments: list[OcrSegment], page_width: float) -> list[PageLine]:
    """Group detected line segments into horizontal PageLines, splitting column gutters."""
    if not segments:
        return []

    sorted_segs = sorted(segments, key=lambda s: (round(s.y1, 1), round(s.x1, 1)))
    rows: list[list[OcrSegment]] = [[sorted_segs[0]]]

    for seg in sorted_segs[1:]:
        cur_row = rows[-1]
        row_y1 = min(s.y1 for s in cur_row)
        row_y2 = max(s.y2 for s in cur_row)
        row_h = max(4.0, row_y2 - row_y1)
        seg_h = max(4.0, seg.y2 - seg.y1)
        min_h = min(row_h, seg_h)
        max_h = max(row_h, seg_h)

        overlap = min(row_y2, seg.y2) - max(row_y1, seg.y1)
        row_cy = (row_y1 + row_y2) / 2.0
        seg_cy = (seg.y1 + seg.y2) / 2.0

        same_row = max_h <= 2.2 * min_h and (
            overlap >= 0.45 * min_h or abs(seg_cy - row_cy) <= 0.45 * min_h
        )
        if same_row:
            cur_row.append(seg)
        else:
            rows.append([seg])

    lines: list[PageLine] = []
    for row in rows:
        row_sorted = sorted(row, key=lambda s: (s.x1, s.y1))
        heights = [max(4.0, s.y2 - s.y1) for s in row_sorted]
        row_h = median(heights) if heights else 12.0
        gutter_threshold = max(4.0 * row_h, 0.14 * page_width)

        groups: list[list[OcrSegment]] = [[row_sorted[0]]]
        for seg in row_sorted[1:]:
            prev = groups[-1][-1]
            if (seg.x1 - prev.x2) > gutter_threshold:
                groups.append([seg])
            else:
                groups[-1].append(seg)

        for grp in groups:
            text = " ".join(s.text for s in grp if s.text).strip()
            if not text:
                continue
            x1 = min(s.x1 for s in grp)
            y1 = min(s.y1 for s in grp)
            x2 = max(s.x2 for s in grp)
            y2 = max(s.y2 for s in grp)
            avg_conf = sum(s.confidence for s in grp) / len(grp)
            est_font_size = 0.78 * max(4.0, y2 - y1)
            is_bold = any(s.is_bold for s in grp)
            lines.append(
                PageLine(
                    text=text,
                    x1=x1,
                    y1=y1,
                    x2=x2,
                    y2=y2,
                    font_size=est_font_size,
                    is_bold=is_bold,
                    is_italic=False,
                    confidence=avg_conf,
                )
            )
    return lines


def lines_to_blocks(
    lines: list[PageLine],
    page_width: float,
    page_height: float,
) -> list[PageBlock]:
    """Reconstruct PageBlocks from OCR PageLines preserving columns and paragraph breaks."""
    del page_height
    if not lines:
        return []

    heights = [max(4.0, ln.height) for ln in lines]
    med_h = median(heights) if heights else 12.0

    lines_sorted = sorted(lines, key=lambda ln: (round(ln.y1, 1), round(ln.x1, 1)))
    blocks: list[PageBlock] = []

    def _finish_block(seg_lines: list[PageLine]) -> PageBlock:
        bx1 = min(ln.x1 for ln in seg_lines)
        by1 = min(ln.y1 for ln in seg_lines)
        bx2 = max(ln.x2 for ln in seg_lines)
        by2 = max(ln.y2 for ln in seg_lines)
        avg_sz = sum(ln.font_size for ln in seg_lines) / len(seg_lines)
        blk_bold = any(ln.is_bold for ln in seg_lines)
        return PageBlock(
            lines=seg_lines,
            x1=bx1,
            y1=by1,
            x2=bx2,
            y2=by2,
            avg_font_size=avg_sz,
            is_bold=blk_bold,
            source=ExtractionMode.OCR,
        )

    mid_x = page_width / 2.0
    left_lines = [ln for ln in lines_sorted if ln.x2 <= mid_x + 0.04 * page_width]
    right_lines = [ln for ln in lines_sorted if ln.x1 >= mid_x - 0.04 * page_width]
    other_lines = [ln for ln in lines_sorted if ln not in left_lines and ln not in right_lines]

    is_two_col = False
    l_top = r_top = 0.0
    if len(left_lines) >= 2 and len(right_lines) >= 2:
        l_top, l_bot = min(ln.y1 for ln in left_lines), max(ln.y2 for ln in left_lines)
        r_top, r_bot = min(ln.y1 for ln in right_lines), max(ln.y2 for ln in right_lines)
        overlap = min(l_bot, r_bot) - max(l_top, r_top)
        if overlap > 0.25 * min(l_bot - l_top, r_bot - r_top):
            is_two_col = True

    if is_two_col:
        split_y = min(l_top, r_top) + 10
        sequences = [
            sorted([ln for ln in other_lines if ln.y2 <= split_y], key=lambda l: (l.y1, l.x1)),
            sorted(left_lines, key=lambda l: (l.y1, l.x1)),
            sorted(right_lines, key=lambda l: (l.y1, l.x1)),
            sorted([ln for ln in other_lines if ln.y2 > split_y], key=lambda l: (l.y1, l.x1)),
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
            if v_gap > max(0.85 * med_h, 1.6 * min_h) or h_diff_ratio > 0.42:
                blocks.append(_finish_block(cur_lines))
                cur_lines = [ln]
            else:
                cur_lines.append(ln)
        if cur_lines:
            blocks.append(_finish_block(cur_lines))

    return sort_blocks_reading_order(blocks, page_width)


def segments_to_blocks(
    segments: list[OcrSegment],
    page_width: float,
    page_height: float,
) -> list[PageBlock]:
    """Convert PDF-coordinate OcrSegments directly into reading-order PageBlocks."""
    return lines_to_blocks(segments_to_lines(segments, page_width), page_width, page_height)


def _strip_heading_markdown(line: str, is_heading: bool) -> str:
    if is_heading:
        return re.sub(r"^#{1,6}\s+", "", line).strip()
    return line.strip()


def _text_to_page_block(
    text: str,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    confidence: float = 1.0,
    is_heading: bool = False,
    heading_level: int = 2,
) -> PageBlock | None:
    """Split a layout block's text into evenly distributed PageLines within [x1, y1, x2, y2]."""
    raw_lines = [
        _strip_heading_markdown(unicodedata.normalize("NFC", ln), is_heading)
        for ln in text.splitlines()
    ]
    cleaned = [ln for ln in raw_lines if ln]
    if not cleaned:
        return None

    box_h = max(8.0, y2 - y1)
    step = box_h / len(cleaned)
    est_font = 0.78 * step
    if is_heading:
        est_font = max(est_font, 16.0 if heading_level == 1 else 14.0)

    page_lines: list[PageLine] = []
    for idx, ln_text in enumerate(cleaned):
        ly1 = y1 + idx * step
        ly2 = ly1 + step
        page_lines.append(
            PageLine(
                text=ln_text,
                x1=x1,
                y1=ly1,
                x2=x2,
                y2=ly2,
                font_size=est_font,
                is_bold=is_heading,
                is_italic=False,
                confidence=confidence,
            )
        )

    return PageBlock(
        lines=page_lines,
        x1=x1,
        y1=y1,
        x2=x2,
        y2=y2,
        avg_font_size=est_font,
        is_bold=is_heading,
        source=ExtractionMode.OCR,
    )


def _markdown_fallback_blocks(
    markdown_text: str,
    page_width: float,
    page_height: float,
) -> list[PageBlock]:
    """Create fallback PageBlocks from plain/markdown text when bounding boxes are absent."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", markdown_text or "") if p.strip()]
    if not paras:
        return []

    margin_x = 0.1 * page_width
    usable_h = max(40.0, 0.8 * page_height)
    step = usable_h / len(paras)
    blocks: list[PageBlock] = []
    for idx, para in enumerate(paras):
        first_line = para.splitlines()[0].strip()
        is_h1 = first_line.startswith("# ")
        is_h2 = first_line.startswith("## ") or first_line.startswith("### ")
        is_heading = is_h1 or is_h2
        blk = _text_to_page_block(
            para,
            margin_x,
            0.1 * page_height + idx * step,
            page_width - margin_x,
            0.1 * page_height + (idx + 0.9) * step,
            is_heading=is_heading,
            heading_level=1 if is_h1 else 2,
        )
        if blk is not None:
            blocks.append(blk)
    return blocks


def _resolve_coord_dims(
    pruned: dict[str, Any],
    data_info_page: dict[str, Any] | None,
    fallback_w: float,
    fallback_h: float,
) -> tuple[float, float]:
    for src in (pruned, data_info_page or {}):
        w = src.get("width") or src.get("page_width")
        h = src.get("height") or src.get("page_height")
        if w and h and float(w) > 0 and float(h) > 0:
            return float(w), float(h)
    return max(1.0, float(fallback_w)), max(1.0, float(fallback_h))


def parse_baidu_layout_page(
    entry: dict[str, Any],
    page_width: float,
    page_height: float,
    fallback_img_w: float,
    fallback_img_h: float,
    *,
    data_info_page: dict[str, Any] | None = None,
    score_thres: float = 0.35,
) -> list[PageBlock]:
    """Parse one Baidu AI Studio layoutParsingResults or ocrResults page payload."""
    pruned = entry.get("prunedResult")
    if not isinstance(pruned, dict):
        pruned = entry

    coord_w, coord_h = _resolve_coord_dims(
        pruned,
        data_info_page,
        fallback_img_w or page_width,
        fallback_img_h or page_height,
    )

    parsing_list = pruned.get("parsing_res_list")
    if isinstance(parsing_list, list) and parsing_list:
        sx = page_width / coord_w
        sy = page_height / coord_h
        blocks: list[PageBlock] = []
        for item in parsing_list:
            if not isinstance(item, dict):
                continue
            label = str(item.get("block_label") or "text").strip().lower()
            content = str(item.get("block_content") or "").strip()
            if label in _VISUAL_ONLY_LABELS and not content:
                continue
            if not content:
                continue

            bbox = item.get("block_bbox")
            rect = _geom_to_rect(bbox)
            if rect is None:
                x1, y1, x2, y2 = 0.08 * page_width, 0.08 * page_height, 0.92 * page_width, 0.92 * page_height
            else:
                x1, y1, x2, y2 = _clamp_box(
                    rect[0] * sx,
                    rect[1] * sy,
                    rect[2] * sx,
                    rect[3] * sy,
                    page_width,
                    page_height,
                )
            if x2 <= x1 or y2 <= y1:
                continue

            is_heading = label in _HEADING_LABELS
            heading_level = 1 if label in ("doc_title", "title") else 2
            blk = _text_to_page_block(
                content,
                x1,
                y1,
                x2,
                y2,
                confidence=float(item.get("score", 1.0)),
                is_heading=is_heading,
                heading_level=heading_level,
            )
            if blk is not None:
                blocks.append(blk)
        if blocks:
            return blocks

    if pruned.get("rec_texts"):
        segments = parse_paddle_ocr_result(
            pruned,
            page_width=page_width,
            page_height=page_height,
            img_width=int(round(coord_w)),
            img_height=int(round(coord_h)),
            score_thres=score_thres,
        )
        return segments_to_blocks(segments, page_width, page_height)

    markdown = entry.get("markdown")
    md_text = markdown.get("text", "") if isinstance(markdown, dict) else str(markdown or "")
    if md_text.strip():
        return _markdown_fallback_blocks(md_text, page_width, page_height)
    return []


def parse_baidu_jsonl_pages(
    jsonl_text: str,
    page_dims: list[tuple[float, float, int, int]],
    *,
    score_thres: float = 0.35,
) -> list[list[PageBlock]]:
    """Parse Baidu AI Studio JSONL results into per-page PageBlock lists."""
    entries: list[tuple[dict[str, Any], dict[str, Any] | None]] = []

    for raw_line in jsonl_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            continue
        result = obj.get("result") if isinstance(obj.get("result"), dict) else obj
        data_info = result.get("dataInfo") if isinstance(result.get("dataInfo"), dict) else {}
        info_pages = data_info.get("pages") if isinstance(data_info.get("pages"), list) else []

        page_list = result.get("layoutParsingResults") or result.get("ocrResults")
        if isinstance(page_list, list):
            for idx, page_entry in enumerate(page_list):
                if not isinstance(page_entry, dict):
                    continue
                di_page = (
                    info_pages[idx]
                    if idx < len(info_pages) and isinstance(info_pages[idx], dict)
                    else (data_info if "width" in data_info and "height" in data_info else None)
                )
                entries.append((page_entry, di_page))
        elif "prunedResult" in result or "parsing_res_list" in result or "rec_texts" in result:
            di_page = info_pages[0] if info_pages and isinstance(info_pages[0], dict) else data_info
            entries.append((result, di_page))

    pages_out: list[list[PageBlock]] = []
    for idx, (pw, ph, iw, ih) in enumerate(page_dims):
        if idx >= len(entries):
            pages_out.append([])
            continue
        entry, di_page = entries[idx]
        pages_out.append(
            parse_baidu_layout_page(
                entry,
                page_width=pw,
                page_height=ph,
                fallback_img_w=iw,
                fallback_img_h=ih,
                data_info_page=di_page,
                score_thres=score_thres,
            )
        )
    return pages_out


def parse_openparser_payload(
    payload: dict[str, Any],
    page_dims: list[tuple[float, float, int, int]],
    *,
    score_thres: float = 0.35,
) -> list[list[PageBlock]]:
    """Parse an OpenParser openparser@1 JSON payload into per-page PageBlock lists."""
    pages_meta: dict[int, dict[str, Any]] = {}
    for p in payload.get("pages") or []:
        if isinstance(p, dict) and p.get("number") is not None:
            pages_meta[int(p["number"])] = p

    elements_by_id: dict[str, dict[str, Any]] = {}
    elements_by_page: dict[int, list[dict[str, Any]]] = {}

    for elem in payload.get("elements") or []:
        if not isinstance(elem, dict):
            continue
        eid = str(elem.get("id") or "")
        if eid:
            elements_by_id[eid] = elem
        locs = elem.get("locations") or []
        seen_pages: set[int] = set()
        for loc in locs:
            if not isinstance(loc, dict):
                continue
            pno = int(loc.get("page_number") or 1)
            if pno not in seen_pages:
                seen_pages.add(pno)
                elements_by_page.setdefault(pno, []).append(elem)
        if not locs:
            elements_by_page.setdefault(1, []).append(elem)

    pages_out: list[list[PageBlock]] = []
    for idx, (page_w, page_h, img_w, img_h) in enumerate(page_dims):
        page_num_1based = idx + 1
        meta = pages_meta.get(page_num_1based, {})
        unit = str(meta.get("unit") or "pixel").lower()
        raw_w = meta.get("width")
        raw_h = meta.get("height")
        if raw_w and raw_h and float(raw_w) > 0 and float(raw_h) > 0:
            coord_w, coord_h = float(raw_w), float(raw_h)
        elif unit == "point":
            coord_w, coord_h = page_w, page_h
        else:
            coord_w, coord_h = float(max(1, img_w)), float(max(1, img_h))

        sx = page_w / max(1.0, coord_w)
        sy = page_h / max(1.0, coord_h)

        # Follow explicit reading_order / element_ids when provided
        ordered_elems: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        order_ids = meta.get("reading_order") or meta.get("element_ids") or []
        for eid in order_ids:
            elem = elements_by_id.get(str(eid))
            if elem is not None and id(elem) not in seen_ids:
                seen_ids.add(id(elem))
                ordered_elems.append(elem)
        for elem in elements_by_page.get(page_num_1based, []):
            if id(elem) not in seen_ids:
                seen_ids.add(id(elem))
                ordered_elems.append(elem)

        blocks: list[PageBlock] = []
        for elem in ordered_elems:
            kind = str(elem.get("kind") or "text").strip().lower()
            role = str(elem.get("role") or "").strip().lower()
            text = unicodedata.normalize("NFC", str(elem.get("text") or "")).strip()
            if kind in _VISUAL_ONLY_LABELS and not text:
                continue
            if not text:
                continue

            conf_obj = elem.get("confidence")
            if isinstance(conf_obj, dict):
                conf = float(conf_obj.get("score", 1.0))
            elif conf_obj is not None:
                conf = float(conf_obj)
            else:
                conf = 1.0
            if conf < score_thres:
                continue

            loc_match: dict[str, Any] | None = None
            for loc in elem.get("locations") or []:
                if isinstance(loc, dict) and int(loc.get("page_number") or 1) == page_num_1based:
                    loc_match = loc
                    break
            if loc_match is None and (elem.get("locations") or []):
                first_loc = elem["locations"][0]
                if isinstance(first_loc, dict):
                    loc_match = first_loc

            bbox = loc_match.get("bbox") if isinstance(loc_match, dict) else None
            if isinstance(bbox, dict):
                x1, y1, x2, y2 = _clamp_box(
                    float(bbox.get("left", 0.0)) * sx,
                    float(bbox.get("top", 0.0)) * sy,
                    float(bbox.get("right", coord_w)) * sx,
                    float(bbox.get("bottom", coord_h)) * sy,
                    page_w,
                    page_h,
                )
            else:
                rect = _geom_to_rect(bbox)
                if rect is not None:
                    x1, y1, x2, y2 = _clamp_box(
                        rect[0] * sx,
                        rect[1] * sy,
                        rect[2] * sx,
                        rect[3] * sy,
                        page_w,
                        page_h,
                    )
                else:
                    x1, y1, x2, y2 = 0.08 * page_w, 0.08 * page_h, 0.92 * page_w, 0.92 * page_h

            if x2 <= x1 or y2 <= y1:
                continue

            is_heading = role in _HEADING_LABELS or kind == "heading"
            heading_level = 1 if role in ("title", "doc_title") else 2
            blk = _text_to_page_block(
                text,
                x1,
                y1,
                x2,
                y2,
                confidence=conf,
                is_heading=is_heading,
                heading_level=heading_level,
            )
            if blk is not None:
                blocks.append(blk)

        if not blocks and len(page_dims) == 1:
            fallback_txt = str(payload.get("markdown") or payload.get("text") or "").strip()
            if fallback_txt:
                blocks = _markdown_fallback_blocks(fallback_txt, page_w, page_h)

        pages_out.append(blocks)

    return pages_out


def _has_blocks_inside(img: PageImage, blocks: list[PageBlock]) -> bool:
    """Return True if any recognized OCR line center falls inside the image bounds."""
    for blk in blocks:
        for ln in blk.lines:
            cx = (ln.x1 + ln.x2) / 2.0
            cy = (ln.y1 + ln.y2) / 2.0
            if img.x1 <= cx <= img.x2 and img.y1 <= cy <= img.y2:
                return True
    return False


def _serialize_blocks(blocks: list[PageBlock]) -> list[dict[str, Any]]:
    serialized: list[dict[str, Any]] = []
    for blk in blocks:
        serialized.append(
            {
                "x1": blk.x1,
                "y1": blk.y1,
                "x2": blk.x2,
                "y2": blk.y2,
                "avg_font_size": blk.avg_font_size,
                "is_bold": blk.is_bold,
                "lines": [
                    {
                        "text": ln.text,
                        "x1": ln.x1,
                        "y1": ln.y1,
                        "x2": ln.x2,
                        "y2": ln.y2,
                        "font_size": ln.font_size,
                        "is_bold": ln.is_bold,
                        "is_italic": ln.is_italic,
                        "confidence": ln.confidence,
                    }
                    for ln in blk.lines
                ],
            }
        )
    return serialized


def _deserialize_blocks(raw_blocks: list[dict[str, Any]]) -> list[PageBlock]:
    blocks: list[PageBlock] = []
    for rb in raw_blocks:
        lines = [
            PageLine(
                text=str(rl["text"]),
                x1=float(rl["x1"]),
                y1=float(rl["y1"]),
                x2=float(rl["x2"]),
                y2=float(rl["y2"]),
                font_size=float(rl.get("font_size", 0.0)),
                is_bold=bool(rl.get("is_bold", False)),
                is_italic=bool(rl.get("is_italic", False)),
                confidence=float(rl.get("confidence", 1.0)),
            )
            for rl in rb.get("lines", [])
        ]
        if not lines:
            continue
        blocks.append(
            PageBlock(
                lines=lines,
                x1=float(rb["x1"]),
                y1=float(rb["y1"]),
                x2=float(rb["x2"]),
                y2=float(rb["y2"]),
                avg_font_size=float(rb.get("avg_font_size", 0.0)),
                is_bold=bool(rb.get("is_bold", False)),
                source=ExtractionMode.OCR,
            )
        )
    return blocks


def _resolve_paddle_device(device: str) -> str:
    norm = (device or "auto").strip().lower()
    if norm == "cpu":
        return "cpu"
    if norm.startswith("gpu:"):
        return norm
    if norm in ("cuda", "gpu"):
        return "gpu:0"
    import paddle

    if paddle.device.is_compiled_with_cuda() and paddle.device.cuda.device_count() > 0:
        return "gpu:0"
    return "cpu"


def _read_model_name_from_yml(model_dir: Path) -> str | None:
    yml_path = model_dir / "inference.yml"
    if not yml_path.is_file():
        return None
    try:
        import yaml

        cfg = yaml.safe_load(yml_path.read_text(encoding="utf-8"))
        if isinstance(cfg, dict):
            global_cfg = cfg.get("Global")
            if isinstance(global_cfg, dict) and global_cfg.get("model_name"):
                return str(global_cfg["model_name"])
    except Exception:
        return None
    return None


def _build_image_only_pdf(
    chunk_items: list[tuple[int, pymupdf.Page]],
    scratch_dir: Path,
    chunk_idx: int,
    dpi: int,
) -> tuple[Path, list[tuple[float, float, int, int]]]:
    """Render pages to PNGs and assemble a raster-only PDF so API parsers always run OCR."""
    scratch_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = scratch_dir / f"ocr_api_chunk_{chunk_idx:03d}.pdf"
    page_dims: list[tuple[float, float, int, int]] = []

    chunk_doc = pymupdf.open()
    try:
        for page_num, src_page in chunk_items:
            pw = float(src_page.rect.width)
            ph = float(src_page.rect.height)
            tmp_png = scratch_dir / f"_chunk_{chunk_idx:03d}_p{page_num:04d}.png"
            try:
                iw, ih = render_page_for_ocr(src_page, tmp_png, dpi=dpi)
                dst_page = chunk_doc.new_page(width=pw, height=ph)
                dst_page.insert_image(dst_page.rect, filename=str(tmp_png))
                page_dims.append((pw, ph, iw, ih))
            finally:
                tmp_png.unlink(missing_ok=True)
        chunk_doc.save(str(pdf_path))
    finally:
        chunk_doc.close()

    return pdf_path, page_dims


class PaddleOcrEngine:
    """Dual-mode Tamil OCR engine supporting local PaddleOCR and Baidu/OpenParser APIs."""

    def __init__(
        self,
        config: OcrConfig | None = None,
        cache_dir: Path | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.config = config or OcrConfig()
        self.cache_dir = cache_dir
        self._session = session
        self._local_ocr: Any = None
        self._resolved: ResolvedOcrBackend | None = None

    def resolve_backend(self) -> ResolvedOcrBackend:
        """Resolve and cache the active OCR backend (local, baidu, or openparser)."""
        if self._resolved is None:
            self._resolved = resolve_ocr_backend(self.config)
        return self._resolved

    def _http_session(self) -> requests.Session:
        if self._session is None:
            self._session = requests.Session()
        return self._session

    def _ensure_local_model(self) -> Any:
        if self._local_ocr is not None:
            return self._local_ocr

        os.environ.setdefault("PADDLE_PDX_MODEL_SOURCE", "huggingface")
        if not os.environ.get("PADDLE_PDX_CACHE_HOME"):
            default_cache = Path.home() / ".paddlex"
            try:
                (default_cache / "temp").mkdir(parents=True, exist_ok=True)
            except OSError:
                os.environ["PADDLE_PDX_CACHE_HOME"] = str(
                    Path(tempfile.gettempdir()) / "noolforge_paddlex"
                )
        from paddleocr import PaddleOCR

        rec_model_dir = self.config.rec_model_dir
        rec_model_name = self.config.rec_model_name
        if not rec_model_dir and self.config.rec_hf_repo:
            from huggingface_hub import snapshot_download

            rec_model_dir = snapshot_download(repo_id=self.config.rec_hf_repo)
            detected_name = _read_model_name_from_yml(Path(rec_model_dir))
            if detected_name:
                rec_model_name = detected_name

        device = _resolve_paddle_device(self.config.device)
        kwargs: dict[str, Any] = {
            "text_detection_model_name": self.config.det_model_name,
            "text_recognition_model_name": rec_model_name,
            "use_doc_orientation_classify": self.config.use_doc_orientation,
            "use_doc_unwarping": False,
            "use_textline_orientation": self.config.use_textline_orientation,
            "text_rec_score_thresh": self.config.score_thres,
            "device": device,
        }
        if self.config.det_model_dir:
            kwargs["text_detection_model_dir"] = self.config.det_model_dir
        if rec_model_dir:
            kwargs["text_recognition_model_dir"] = rec_model_dir

        try:
            self._local_ocr = PaddleOCR(**kwargs)
        except Exception as exc:
            raise RuntimeError(
                f"Failed to initialize local PaddleOCR ({self.config.det_model_name} + "
                f"{rec_model_name}). Ensure paddlepaddle/paddleocr are installed and model weights "
                "are accessible from Hugging Face or pass --ocr-det-model-dir / --ocr-rec-model-dir."
            ) from exc
        return self._local_ocr

    def _cache_path(self, pdf_fingerprint: str, page_num: int) -> Path | None:
        if not self.config.use_cache or self.cache_dir is None:
            return None
        return self.cache_dir / f"page_{page_num:04d}_{pdf_fingerprint[:12]}.json"

    def _load_cached_blocks(
        self,
        cache_file: Path | None,
        resolved: ResolvedOcrBackend,
    ) -> list[PageBlock] | None:
        if cache_file is None or not cache_file.is_file():
            return None
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if (
                cached.get("cache_version") != OCR_CACHE_VERSION
                or cached.get("backend") != resolved.backend
                or cached.get("model") != resolved.model
                or cached.get("dpi") != self.config.dpi
            ):
                return None
            if resolved.backend == "local" and cached.get("score_thres") != self.config.score_thres:
                return None
            raw_blocks = cached.get("blocks")
            if not isinstance(raw_blocks, list):
                return None
            return _deserialize_blocks(raw_blocks)
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def _save_cached_blocks(
        self,
        cache_file: Path | None,
        page_num: int,
        resolved: ResolvedOcrBackend,
        blocks: list[PageBlock],
    ) -> None:
        if cache_file is None:
            return
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "cache_version": OCR_CACHE_VERSION,
            "page_num": page_num,
            "backend": resolved.backend,
            "model": resolved.model,
            "dpi": self.config.dpi,
            "blocks": _serialize_blocks(blocks),
        }
        if resolved.backend == "local":
            payload["score_thres"] = self.config.score_thres
        cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def _run_local_page(
        self,
        page: pymupdf.Page,
        page_num: int,
        scratch_dir: Path,
    ) -> list[PageBlock]:
        page_w = float(page.rect.width)
        page_h = float(page.rect.height)
        img_path = scratch_dir / f"ocr_page_{page_num:04d}.png"
        try:
            img_w, img_h = render_page_for_ocr(page, img_path, dpi=self.config.dpi)
            ocr = self._ensure_local_model()
            raw_results = list(ocr.predict(str(img_path)) or [])
            raw_res = raw_results[0] if raw_results else {}
            segments = parse_paddle_ocr_result(
                raw_res,
                page_width=page_w,
                page_height=page_h,
                img_width=img_w,
                img_height=img_h,
                score_thres=self.config.score_thres,
            )
            return segments_to_blocks(segments, page_w, page_h)
        finally:
            img_path.unlink(missing_ok=True)

    def _run_baidu_file(
        self,
        file_path: Path,
        page_dims: list[tuple[float, float, int, int]],
        resolved: ResolvedOcrBackend,
    ) -> list[list[PageBlock]]:
        assert resolved.token
        session = self._http_session()
        headers = {"Authorization": f"bearer {resolved.token}"}
        optional_payload = {
            "useDocOrientationClassify": self.config.use_doc_orientation,
            "useDocUnwarping": False,
            "useLayoutDetection": True,
            "useChartRecognition": False,
        }
        data = {
            "model": resolved.model,
            "optionalPayload": json.dumps(optional_payload),
        }
        mime = "application/pdf" if file_path.suffix.lower() == ".pdf" else "image/png"
        with file_path.open("rb") as fh:
            resp = session.post(
                self.config.baidu_base_url,
                headers=headers,
                data=data,
                files={"file": (file_path.name, fh, mime)},
                timeout=60,
            )
        if resp.status_code >= 400:
            raise RuntimeError(
                f"Baidu AI Studio OCR submit failed ({resp.status_code}): {resp.text[:400]}"
            )
        submit_json = resp.json()
        if submit_json.get("code") not in (None, 0):
            raise RuntimeError(f"Baidu AI Studio OCR error: {submit_json}")
        job_id = (submit_json.get("data") or {}).get("jobId")
        if not job_id:
            raise RuntimeError(f"Baidu AI Studio OCR did not return jobId: {submit_json}")

        status_url = f"{self.config.baidu_base_url.rstrip('/')}/{job_id}"
        deadline = time.monotonic() + self.config.api_timeout_s
        json_url: str | None = None

        while True:
            poll_resp = session.get(status_url, headers=headers, timeout=30)
            if poll_resp.status_code >= 400:
                raise RuntimeError(
                    f"Baidu AI Studio OCR status failed ({poll_resp.status_code}): {poll_resp.text[:400]}"
                )
            poll_json = poll_resp.json()
            poll_data = poll_json.get("data") or {}
            state = str(poll_data.get("state") or poll_data.get("status") or "").lower()
            if state == "done":
                result_url_obj = poll_data.get("resultUrl")
                if isinstance(result_url_obj, dict):
                    json_url = result_url_obj.get("jsonUrl")
                elif isinstance(result_url_obj, str):
                    json_url = result_url_obj
                json_url = json_url or poll_data.get("jsonlUrl")
                break
            if state == "failed":
                err_msg = poll_data.get("errorMsg") or poll_json.get("msg") or "Unknown error"
                raise RuntimeError(f"Baidu AI Studio OCR job {job_id} failed: {err_msg}")
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Baidu AI Studio OCR job {job_id} timed out after {self.config.api_timeout_s}s")
            time.sleep(self.config.api_poll_interval_s)

        if not json_url:
            raise RuntimeError(f"Baidu AI Studio OCR job {job_id} finished without result jsonUrl")

        dl_resp = session.get(json_url, timeout=60)
        if dl_resp.status_code >= 400:
            raise RuntimeError(
                f"Baidu AI Studio OCR result download failed ({dl_resp.status_code}): {dl_resp.text[:400]}"
            )
        return parse_baidu_jsonl_pages(dl_resp.text, page_dims, score_thres=self.config.score_thres)

    def _run_openparser_file(
        self,
        file_path: Path,
        page_dims: list[tuple[float, float, int, int]],
        resolved: ResolvedOcrBackend,
    ) -> list[list[PageBlock]]:
        assert resolved.token
        session = self._http_session()
        base = self.config.openparser_base_url.rstrip("/")
        headers = {
            "Authorization": f"Bearer {resolved.token}",
            "Idempotency-Key": str(uuid.uuid4()),
        }
        req_cfg = json.dumps(
            {
                "ocr_model": resolved.model,
                "output_format": "openparser@1",
            }
        )
        mime = "application/pdf" if file_path.suffix.lower() == ".pdf" else "image/png"
        with file_path.open("rb") as fh:
            resp = session.post(
                f"{base}/parse",
                headers=headers,
                files={
                    "request": (None, req_cfg, "application/json"),
                    "file": (file_path.name, fh, mime),
                },
                timeout=max(60.0, self.config.api_timeout_s),
            )

        if resp.status_code >= 400:
            raise RuntimeError(
                f"OpenParser OCR request failed ({resp.status_code}): {resp.text[:400]}"
            )

        payload = resp.json() if resp.content else {}
        if resp.status_code == 202:
            job_id = payload.get("job_id") or (payload.get("data") or {}).get("job_id")
            location = resp.headers.get("Location")
            if location:
                poll_url = location if location.startswith("http") else f"{base}{location}"
            elif job_id:
                poll_url = f"{base}/jobs/{job_id}"
            else:
                raise RuntimeError(f"OpenParser returned 202 without job_id or Location: {payload}")

            deadline = time.monotonic() + self.config.api_timeout_s
            poll_headers = {"Authorization": f"Bearer {resolved.token}"}
            while True:
                poll_resp = session.get(poll_url, headers=poll_headers, timeout=30)
                if poll_resp.status_code >= 400:
                    raise RuntimeError(
                        f"OpenParser job poll failed ({poll_resp.status_code}): {poll_resp.text[:400]}"
                    )
                job_data = poll_resp.json()
                status = str(job_data.get("status") or "").lower()
                if status in ("succeeded", "completed", "done"):
                    output_url = job_data.get("output_url")
                    if output_url:
                        out_resp = session.get(output_url, timeout=60)
                        if out_resp.status_code >= 400:
                            raise RuntimeError(
                                f"OpenParser output download failed ({out_resp.status_code}): {out_resp.text[:400]}"
                            )
                        payload = out_resp.json()
                    else:
                        payload = job_data.get("result") or job_data
                    break
                if status in ("failed", "error", "cancelled"):
                    raise RuntimeError(f"OpenParser job failed: {job_data.get('error') or job_data}")
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"OpenParser OCR job timed out after {self.config.api_timeout_s}s")
                time.sleep(self.config.api_poll_interval_s)

        return parse_openparser_payload(payload, page_dims, score_thres=self.config.score_thres)

    def _run_api_chunk(
        self,
        chunk_items: list[tuple[int, pymupdf.Page]],
        chunk_idx: int,
        scratch_dir: Path,
        resolved: ResolvedOcrBackend,
    ) -> dict[int, list[PageBlock]]:
        runner = self._run_baidu_file if resolved.backend == "baidu" else self._run_openparser_file
        if len(chunk_items) == 1:
            page_num, page = chunk_items[0]
            pw, ph = float(page.rect.width), float(page.rect.height)
            tmp_png = scratch_dir / f"ocr_api_page_{page_num:04d}.png"
            try:
                iw, ih = render_page_for_ocr(page, tmp_png, dpi=self.config.dpi)
                per_page = runner(tmp_png, [(pw, ph, iw, ih)], resolved)
                return {page_num: per_page[0] if per_page else []}
            finally:
                tmp_png.unlink(missing_ok=True)

        chunk_pdf, page_dims = _build_image_only_pdf(
            chunk_items,
            scratch_dir=scratch_dir,
            chunk_idx=chunk_idx,
            dpi=self.config.dpi,
        )
        try:
            per_page = runner(chunk_pdf, page_dims, resolved)
            return {
                page_num: per_page[i] if i < len(per_page) else []
                for i, (page_num, _) in enumerate(chunk_items)
            }
        finally:
            chunk_pdf.unlink(missing_ok=True)

    def _build_page_data(
        self,
        doc: pymupdf.Document,
        page: pymupdf.Page,
        page_num: int,
        blocks: list[PageBlock],
        reason: str,
    ) -> PageData:
        page_w = float(page.rect.width)
        page_h = float(page.rect.height)
        candidates = extract_page_images(doc, page, allow_full_page=(len(blocks) == 0))
        non_text_images = [im for im in candidates if not _has_blocks_inside(im, blocks)]
        return PageData(
            page_num=page_num,
            width=page_w,
            height=page_h,
            mode=ExtractionMode.OCR,
            reason=reason,
            blocks=blocks,
            images=non_text_images,
        )

    def process_pages(
        self,
        doc: pymupdf.Document,
        page_specs: list[tuple[int, pymupdf.Page, str]],
        pdf_fingerprint: str,
        scratch_dir: Path,
    ) -> dict[int, PageData]:
        """Run OCR (or load from v2 disk cache) for a batch of pages, chunking API uploads."""
        if not page_specs:
            return {}

        resolved = self.resolve_backend()
        results: dict[int, PageData] = {}
        uncached: list[tuple[int, pymupdf.Page, str, Path | None]] = []

        for page_num, page, reason in page_specs:
            cache_file = self._cache_path(pdf_fingerprint, page_num)
            blocks = self._load_cached_blocks(cache_file, resolved)
            if blocks is not None:
                results[page_num] = self._build_page_data(doc, page, page_num, blocks, reason)
            else:
                uncached.append((page_num, page, reason, cache_file))

        if not uncached:
            return results

        if resolved.backend == "local":
            for page_num, page, reason, cache_file in uncached:
                blocks = self._run_local_page(page, page_num, scratch_dir)
                self._save_cached_blocks(cache_file, page_num, resolved, blocks)
                results[page_num] = self._build_page_data(doc, page, page_num, blocks, reason)
            return results

        batch_size = max(1, int(self.config.api_batch_size))
        for chunk_idx, start in enumerate(range(0, len(uncached), batch_size), 1):
            batch = uncached[start : start + batch_size]
            chunk_items = [(pno, pg) for pno, pg, _, _ in batch]
            blocks_by_page = self._run_api_chunk(chunk_items, chunk_idx, scratch_dir, resolved)
            for page_num, page, reason, cache_file in batch:
                blocks = blocks_by_page.get(page_num, [])
                self._save_cached_blocks(cache_file, page_num, resolved, blocks)
                results[page_num] = self._build_page_data(doc, page, page_num, blocks, reason)

        return results

    def process_page(
        self,
        doc: pymupdf.Document,
        page: pymupdf.Page,
        page_num: int,
        pdf_fingerprint: str,
        scratch_dir: Path,
        reason: str = "ocr_fallback",
    ) -> PageData:
        """Run OCR on a single PDF page (or load from v2 disk cache) and return PageData."""
        processed = self.process_pages(
            doc,
            [(page_num, page, reason)],
            pdf_fingerprint=pdf_fingerprint,
            scratch_dir=scratch_dir,
        )
        return processed[page_num]


def compute_pdf_fingerprint(pdf_path: Path) -> str:
    """Compute a fast stable content fingerprint for OCR cache invalidation."""
    h = hashlib.sha256()
    size = pdf_path.stat().st_size
    h.update(str(size).encode("utf-8"))
    with pdf_path.open("rb") as fh:
        h.update(fh.read(1024 * 1024))
    return h.hexdigest()
