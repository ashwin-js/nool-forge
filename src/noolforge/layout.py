"""Document-agnostic layout reconstruction from unified PageData into ContentNodes."""

from __future__ import annotations

from collections import Counter
import re
from statistics import median
import unicodedata

from noolforge.models import (
    BookMetadata,
    BookProfile,
    ContentNode,
    ExtractionMode,
    PageBlock,
    PageData,
    PageImage,
    PageLine,
)
from noolforge.tamil_text import (
    build_clean_vocab,
    join_wrapped_lines,
    normalize_tamil_text,
    should_join_without_space,
)


CHAPTER_KEYWORD_RE = re.compile(
    r"^(?:அத்தியாயம்|பகுதி|இயல்|பாடம்|படலம்|காதை|முன்னுரை|என்னுரை|பதிப்புரை|"
    r"அணிந்துரை|நன்றியுரை|முடிவுரை|பின்னுரை|பொருளடக்கம்|Chapter|Part)\b",
    re.IGNORECASE,
)
ORDERED_ITEM_RE = re.compile(r"^(\d{1,2})\.\s+(.+)$")
BULLET_ITEM_RE = re.compile(r"^[•●▪➢➤\-]\s+(.+)$")
DATELINE_RE = re.compile(r"^\(\d{1,2}[-./]\d{1,2}[-./]\d{2,4}\)$")


def is_ornament_or_page_num(text: str) -> bool:
    """Return True for standalone page numbers, printer marks, combining-only fragments, or ornaments."""
    s = text.strip()
    if not s:
        return True
    if not any(unicodedata.category(ch)[0] in ("L", "N") for ch in s):
        return True
    if set(s) <= set("☐*•—-_❖· \t"):
        return True
    if re.fullmatch(r"[‘'\"(\[\s]*\d{1,4}[.,\s\)\]]*", s):
        return True
    if re.fullmatch(r"(?:பக்கம்|page|p\.?)\s*\d{1,4}", s, re.IGNORECASE):
        return True
    if re.fullmatch(r"[\u0BE6-\u0BEF]{1,4}", s):  # Tamil numerals
        return True
    if s in {"૩૩"} or re.fullmatch(r"உ\.-\d+", s):
        return True
    return False


def _is_section_ornament(text: str) -> bool:
    s = text.strip()
    return bool(s) and set(s) <= set("☐*•—-_❖· \t") and any(c in "*❖•☐" for c in s)


def _norm_margin_template(text: str) -> str:
    s = re.sub(r"\d+", "#", text.strip())
    s = re.sub(r"\s+", " ", s)
    return s.lower()


def _collect_margin_noise(pages: list[PageData]) -> set[str]:
    """Identify recurring running headers/footers across pages."""
    counts: Counter[str] = Counter()
    for page in pages:
        seen_on_page: set[str] = set()
        for blk in page.blocks:
            if len(blk.lines) > 2:
                continue
            in_top = blk.y2 <= 0.10 * page.height
            in_bot = blk.y1 >= 0.90 * page.height
            if not (in_top or in_bot):
                continue
            txt = " ".join(ln.text.strip() for ln in blk.lines if ln.text.strip())
            if not txt or len(txt) > 90:
                continue
            tmpl = _norm_margin_template(txt)
            if tmpl and tmpl not in seen_on_page:
                counts[tmpl] += 1
                seen_on_page.add(tmpl)
    return {tmpl for tmpl, cnt in counts.items() if cnt >= 3}


def _compute_body_metrics(
    pages: list[PageData],
) -> tuple[dict[ExtractionMode, float], dict[ExtractionMode, float], float, float]:
    """Compute per-source body font sizes/line heights and typical body text margins."""
    sizes_by_mode: dict[ExtractionMode, list[float]] = {
        ExtractionMode.DIRECT: [],
        ExtractionMode.OCR: [],
    }
    heights_by_mode: dict[ExtractionMode, list[float]] = {
        ExtractionMode.DIRECT: [],
        ExtractionMode.OCR: [],
    }
    x1_samples: list[float] = []
    x2_samples: list[float] = []
    page_widths: list[float] = []

    for page in pages:
        page_widths.append(page.width)
        for blk in page.blocks:
            if blk.y2 <= 0.10 * page.height or blk.y1 >= 0.90 * page.height:
                continue
            if blk.width >= 0.40 * page.width:
                x1_samples.append(blk.x1)
                x2_samples.append(blk.x2)
            for ln in blk.lines:
                if len(ln.text.strip()) < 6:
                    continue
                bucket = ExtractionMode.OCR if blk.source == ExtractionMode.OCR else ExtractionMode.DIRECT
                if ln.font_size > 0:
                    sizes_by_mode.setdefault(bucket, []).append(ln.font_size)
                if ln.height > 0:
                    heights_by_mode.setdefault(bucket, []).append(ln.height)

    body_size: dict[ExtractionMode, float] = {}
    body_height: dict[ExtractionMode, float] = {}
    for mode in (ExtractionMode.DIRECT, ExtractionMode.OCR):
        body_size[mode] = median(sizes_by_mode[mode]) if sizes_by_mode[mode] else 12.0
        body_height[mode] = median(heights_by_mode[mode]) if heights_by_mode[mode] else 14.0
    body_size[ExtractionMode.TSCII] = body_size[ExtractionMode.DIRECT]
    body_height[ExtractionMode.TSCII] = body_height[ExtractionMode.DIRECT]

    med_pw = median(page_widths) if page_widths else 600.0
    x1_sorted = sorted(x1_samples)
    x2_sorted = sorted(x2_samples)
    body_x1 = x1_sorted[round(0.15 * (len(x1_sorted) - 1))] if x1_sorted else 0.12 * med_pw
    body_x2 = x2_sorted[round(0.85 * (len(x2_sorted) - 1))] if x2_sorted else 0.88 * med_pw
    if body_x2 <= body_x1 + 50:
        body_x1, body_x2 = 0.12 * med_pw, 0.88 * med_pw
    return body_size, body_height, body_x1, body_x2


def _split_block_paragraphs(block: PageBlock, median_line_height: float) -> list[list[str]]:
    """Split a PageBlock into paragraph line groups via blank lines, vertical gaps, or indents."""
    lines = [ln for ln in block.lines if ln.text.strip()]
    if not lines:
        return []
    if len(lines) == 1:
        return [[lines[0].text.strip()]]

    gaps = [
        lines[i].y1 - lines[i - 1].y2
        for i in range(1, len(lines))
        if lines[i].y1 > lines[i - 1].y2
    ]
    typical_gap = median(gaps) if gaps else 0.25 * median_line_height
    gap_threshold = max(typical_gap * 1.65, median_line_height * 0.65)

    groups: list[list[str]] = [[lines[0].text.strip()]]
    for i in range(1, len(lines)):
        prev = lines[i - 1]
        cur = lines[i]
        v_gap = cur.y1 - prev.y2
        indented = (cur.x1 - block.x1) > max(10.0, 0.85 * median_line_height)
        prev_short_terminal = (
            prev.x2 < (block.x2 - 0.12 * max(block.width, 1.0))
            and prev.text.strip().endswith((".", "?", "!", "…", "”", "’", ")", "]"))
        )
        if v_gap > gap_threshold or (indented and prev_short_terminal):
            groups.append([cur.text.strip()])
        else:
            groups[-1].append(cur.text.strip())
    return groups


def _is_poem_block(
    block: PageBlock,
    body_x1: float,
    body_x2: float,
) -> bool:
    """Detect verse stanzas from consistently narrow, unsplit multi-line geometry."""
    non_empty = [ln for ln in block.lines if ln.text.strip()]
    if len(non_empty) < 3:
        return False
    body_w = max(100.0, body_x2 - body_x1)
    max_x2 = max(ln.x2 for ln in non_empty)
    min_x1 = min(ln.x1 for ln in non_empty)
    # Every line stops noticeably before the right body margin and isn't right-aligned byline
    if max_x2 < body_x1 + 0.78 * body_w and min_x1 < body_x1 + 0.35 * body_w:
        # Exclude ordered/bulleted lists
        if sum(1 for ln in non_empty if ORDERED_ITEM_RE.match(ln.text.strip()) or BULLET_ITEM_RE.match(ln.text.strip())) >= 2:
            return False
        return True
    return False


def _detect_byline_or_dateline(block: PageBlock, page: PageData, text: str) -> str | None:
    """Detect right-aligned signature/byline or date attribution."""
    s = text.strip()
    if not s or len(s) > 65 or "\n" in s:
        return None
    if DATELINE_RE.fullmatch(s):
        return "dateline"
    if s.startswith("—") and len(s) <= 45:
        return "byline"
    if block.x1 > 0.58 * page.width and block.width < 0.42 * page.width:
        return "dateline" if re.search(r"\d", s) else "byline"
    return None


def _match_outline_heading(
    text: str,
    page_num: int,
    toc_outline: list[tuple[int, str, int]],
) -> tuple[int, str] | None:
    """Match block text against PDF bookmarks on the same page."""
    if not toc_outline:
        return None
    norm = re.sub(r"\s+", "", text).lower()
    if not norm:
        return None
    for lvl, title, pno in toc_outline:
        if pno != page_num:
            continue
        tnorm = re.sub(r"\s+", "", title).lower()
        if tnorm and (norm == tnorm or norm in tnorm or tnorm in norm):
            return (1 if lvl <= 1 else 2), title
    return None


def _classify_heading(
    block: PageBlock,
    page: PageData,
    clean_text: str,
    mode_body_size: float,
    body_x1: float,
    body_x2: float,
    toc_outline: list[tuple[int, str, int]],
) -> str | None:
    """Return 'h1', 'h2', or None for a block based on outline, scale, and geometry."""
    if not clean_text or len(clean_text) < 2 or len(block.lines) > 3 or len(clean_text) > 120:
        return None
    if _is_section_ornament(clean_text) or is_ornament_or_page_num(clean_text):
        return None
    if DATELINE_RE.fullmatch(clean_text) or clean_text.startswith("—"):
        return None

    outline_hit = _match_outline_heading(clean_text, page.page_num, toc_outline)
    if outline_hit is not None:
        return "h1" if outline_hit[0] == 1 else "h2"

    if clean_text.endswith((",", ";")):
        return None
    # Long full sentence ending with period is prose, not a heading
    if clean_text.endswith(".") and len(clean_text) > 65 and not CHAPTER_KEYWORD_RE.match(clean_text):
        return None

    size_ratio = (block.avg_font_size / mode_body_size) if mode_body_size > 0 and block.avg_font_size > 0 else 1.0
    centered = (
        abs(block.center_x - page.width / 2.0) < 0.08 * page.width
        and block.x1 > body_x1 + 0.05 * page.width
        and block.x2 < body_x2 - 0.05 * page.width
    )

    if size_ratio >= 1.28:
        return "h1"
    if CHAPTER_KEYWORD_RE.match(clean_text) and len(clean_text) <= 85:
        return "h1"
    if re.match(r"^\d{1,3}\.\s+\S+", clean_text) and len(block.lines) == 1 and len(clean_text) <= 75:
        if centered or block.is_bold or size_ratio >= 1.10:
            return "h1"
    if size_ratio >= 1.13:
        return "h2"
    if block.is_bold and len(clean_text) <= 75 and not clean_text.endswith("."):
        return "h2"
    if centered and len(block.lines) <= 2 and len(clean_text) <= 70 and not clean_text.endswith("."):
        return "h1" if (block.y1 < 0.28 * page.height and size_ratio >= 1.10) else "h2"
    return None


def _parse_list_block(
    lines: list[str],
    vocab: Counter[str],
    audit: list[tuple[str, str, str]],
    profile: BookProfile,
) -> tuple[str, int, list[str]] | None:
    """Detect and parse ordered or bulleted list blocks."""
    stripped = [ln.strip() for ln in lines if ln.strip()]
    if len(stripped) < 2:
        return None

    ord_hits = [ORDERED_ITEM_RE.match(ln) for ln in stripped]
    if sum(1 for m in ord_hits if m) >= 2:
        groups: list[list[str]] = []
        cur: list[str] = []
        start_num = 1
        first_seen = False
        for ln in stripped:
            m = ORDERED_ITEM_RE.match(ln)
            if m:
                num = int(m.group(1))
                if not first_seen and not groups and not cur:
                    start_num = num
                    first_seen = True
                if cur:
                    groups.append(cur)
                cur = [m.group(2)]
            else:
                cur.append(ln)
        if cur:
            groups.append(cur)
        items = [
            normalize_tamil_text(
                join_wrapped_lines(g, vocab, audit, hyphen_keep_pairs=profile.hyphen_keep_pairs),
                literal_fixes=profile.literal_fixes,
            )
            for g in groups
        ]
        items = [it for it in items if it]
        if items:
            return "ol", start_num, items

    bul_hits = [BULLET_ITEM_RE.match(ln) for ln in stripped]
    if sum(1 for m in bul_hits if m) >= 2:
        groups = []
        cur = []
        for ln in stripped:
            m = BULLET_ITEM_RE.match(ln)
            if m:
                if cur:
                    groups.append(cur)
                cur = [m.group(1)]
            else:
                cur.append(ln)
        if cur:
            groups.append(cur)
        items = [
            normalize_tamil_text(
                join_wrapped_lines(g, vocab, audit, hyphen_keep_pairs=profile.hyphen_keep_pairs),
                literal_fixes=profile.literal_fixes,
            )
            for g in groups
        ]
        items = [it for it in items if it]
        if items:
            return "ul", 1, items

    return None


def build_nodes(
    pages: list[PageData],
    metadata: BookMetadata,
    profile: BookProfile | None = None,
) -> tuple[list[ContentNode], list[PageImage], list[tuple[str, str, str]]]:
    """Convert unified PageData sequence into semantic ContentNodes and image assets."""
    active_profile = profile or BookProfile()
    active_pages = [
        p
        for p in pages
        if p.mode != ExtractionMode.BLANK and p.page_num not in active_profile.skip_pages
    ]

    vocab = build_clean_vocab(active_pages)
    margin_noise = _collect_margin_noise(active_pages)
    body_sizes, body_heights, body_x1, body_x2 = _compute_body_metrics(active_pages)

    audit: list[tuple[str, str, str]] = []
    nodes: list[ContentNode] = []
    ordered_images: list[PageImage] = []
    chapter_counter = 0

    for page in active_pages:
        items_on_page: list[tuple[float, float, str, PageBlock | PageImage]] = []
        for blk in page.blocks:
            items_on_page.append((blk.y1, blk.x1, "block", blk))
        for img in page.images:
            items_on_page.append((img.y1, img.x1, "image", img))
        items_on_page.sort(key=lambda it: (round(it[0], 1), round(it[1], 1)))

        used_override_on_page = False
        pending_img_y2: float | None = None

        for _, _, kind, obj in items_on_page:
            if kind == "image":
                assert isinstance(obj, PageImage)
                ordered_images.append(obj)
                img_idx = len(ordered_images)
                nodes.append(
                    ContentNode(
                        kind="figure",
                        img_src=f"images/fig_{img_idx:03d}.{obj.ext}",
                        img_alt=obj.alt,
                        page_num=page.page_num,
                    )
                )
                pending_img_y2 = obj.y2
                continue

            assert isinstance(obj, PageBlock)
            raw_lines = [ln.text.strip() for ln in obj.lines if ln.text.strip()]
            if not raw_lines:
                continue
            raw_joined = " ".join(raw_lines)
            norm_joined = normalize_tamil_text(raw_joined, literal_fixes=active_profile.literal_fixes)

            # Drop recurring margin headers/footers and page numbers
            in_margin = len(obj.lines) <= 2 and (
                obj.y2 <= 0.10 * page.height or obj.y1 >= 0.90 * page.height
            )
            if in_margin and _norm_margin_template(raw_joined) in margin_noise:
                continue
            if _is_section_ornament(norm_joined):
                nodes.append(ContentNode(kind="hr", page_num=page.page_num))
                pending_img_y2 = None
                continue
            if is_ornament_or_page_num(norm_joined):
                continue

            # Attach short caption right below a figure
            if (
                pending_img_y2 is not None
                and nodes
                and nodes[-1].kind == "figure"
                and not nodes[-1].caption
                and 0 <= (obj.y1 - pending_img_y2) <= 42.0
                and len(norm_joined) <= 120
                and len(raw_lines) <= 2
            ):
                nodes[-1].caption = norm_joined
                pending_img_y2 = None
                continue
            pending_img_y2 = None

            # Book profile chapter override on page
            if page.page_num in active_profile.chapter_title_overrides and not used_override_on_page:
                override_title, override_id = active_profile.chapter_title_overrides[page.page_num]
                # Consume first heading-like block if it matches/replaces chapter title
                if len(raw_lines) <= 3 and len(norm_joined) <= 120:
                    nodes.append(
                        ContentNode(
                            kind="h1",
                            text=override_title,
                            node_id=override_id,
                            page_num=page.page_num,
                        )
                    )
                    used_override_on_page = True
                    continue

            mode_body_size = body_sizes.get(obj.source, 12.0)
            mode_line_h = body_heights.get(obj.source, 14.0)

            # Headings
            heading_kind = _classify_heading(
                obj,
                page,
                norm_joined,
                mode_body_size,
                body_x1,
                body_x2,
                metadata.toc_outline,
            )
            if heading_kind == "h1":
                chapter_counter += 1
                nodes.append(
                    ContentNode(
                        kind="h1",
                        text=norm_joined,
                        node_id=f"ch-{chapter_counter:03d}",
                        page_num=page.page_num,
                    )
                )
                continue
            if heading_kind == "h2":
                nodes.append(ContentNode(kind="h2", text=norm_joined, page_num=page.page_num))
                continue

            # Lists
            parsed_list = _parse_list_block(raw_lines, vocab, audit, active_profile)
            if parsed_list is not None:
                list_kind, start_num, items = parsed_list
                nodes.append(
                    ContentNode(
                        kind=list_kind,
                        items=items,
                        start=start_num,
                        page_num=page.page_num,
                    )
                )
                continue

            # Poems / verse
            if _is_poem_block(obj, body_x1, body_x2):
                stanza_lines = [
                    normalize_tamil_text(ln, literal_fixes=active_profile.literal_fixes)
                    for ln in raw_lines
                ]
                stanza_lines = [ln for ln in stanza_lines if ln]
                if stanza_lines:
                    nodes.append(ContentNode(kind="poem", lines=stanza_lines, page_num=page.page_num))
                continue

            # Bylines / datelines
            role = _detect_byline_or_dateline(obj, page, norm_joined)
            if role in ("byline", "dateline"):
                nodes.append(ContentNode(kind=role, text=norm_joined, page_num=page.page_num))
                continue

            # Prose paragraphs
            para_groups = _split_block_paragraphs(obj, mode_line_h)
            for grp in para_groups:
                grp_raw = "\n".join(grp)
                has_trailing_ornament = bool(re.search(r"☐\s*$", grp_raw))
                joined = normalize_tamil_text(
                    join_wrapped_lines(
                        grp,
                        vocab,
                        audit,
                        hyphen_keep_pairs=active_profile.hyphen_keep_pairs,
                    ),
                    literal_fixes=active_profile.literal_fixes,
                )
                if not joined or is_ornament_or_page_num(joined):
                    continue
                nodes.append(ContentNode(kind="p", text=joined, page_num=page.page_num))
                if has_trailing_ornament:
                    nodes.append(ContentNode(kind="hr", page_num=page.page_num))

    # Cross-page paragraph merging
    merged_nodes: list[ContentNode] = []
    for node in nodes:
        if (
            merged_nodes
            and merged_nodes[-1].kind == "p"
            and node.kind == "p"
            and merged_nodes[-1].page_num != node.page_num
            and merged_nodes[-1].text
            and node.text
            and merged_nodes[-1].text[-1] not in ".?!…”’)]"
            and not re.match(r"^(கேள்வி|பதில்|விடை|வினா|\d+\.)\s*[:.]", node.text)
        ):
            prev = merged_nodes[-1]
            l_parts = prev.text.rsplit(" ", 1)
            r_parts = node.text.split(" ", 1)
            lw, rw = l_parts[-1], r_parts[0]
            join_no_space, new_lw, new_rw = should_join_without_space(
                lw,
                rw,
                vocab,
                hyphen_keep_pairs=active_profile.hyphen_keep_pairs,
            )
            l_prefix = (l_parts[0] + " ") if len(l_parts) > 1 else ""
            r_suffix = (" " + r_parts[1]) if len(r_parts) > 1 else ""
            if join_no_space:
                merged_tok = new_lw + new_rw
                audit.append((lw, rw, merged_tok))
                prev.text = l_prefix + merged_tok + r_suffix
            else:
                prev.text = l_prefix + new_lw + " " + new_rw + r_suffix
            prev.page_num = node.page_num
        else:
            merged_nodes.append(node)

    # Deduplicate consecutive <hr> separators
    final_nodes: list[ContentNode] = []
    for node in merged_nodes:
        if node.kind == "hr" and final_nodes and final_nodes[-1].kind == "hr":
            continue
        final_nodes.append(node)

    return final_nodes, ordered_images, audit
