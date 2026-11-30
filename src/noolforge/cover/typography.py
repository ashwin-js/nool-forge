"""Script-aware Tamil + English typography layout, HarfBuzz shaping measurement, and SVG rendering."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from html import escape
from pathlib import Path
import re

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from noolforge.cover.palette import FoilPalette, normalize_key
from noolforge.styles import resolve_cover_font_files

TAMIL_CHAR_RE = re.compile(r"[\u0B80-\u0BFF]")

FONT_FAMILIES: dict[str, str] = {
    "noto-serif-tamil": "Noto Serif Tamil",
    "noto-sans-tamil": "Noto Sans Tamil",
    "noto-serif": "Noto Serif",
    "cormorant-garamond": "Cormorant Garamond",
}

FONT_CHOICES: tuple[str, ...] = ("auto", *FONT_FAMILIES.keys())

_FONT_FILENAMES: dict[tuple[str, bool], str] = {
    ("Noto Serif Tamil", False): "NotoSerifTamil-Regular.ttf",
    ("Noto Serif Tamil", True): "NotoSerifTamil-Bold.ttf",
    ("Noto Sans Tamil", False): "NotoSansTamil-Regular.ttf",
    ("Noto Sans Tamil", True): "NotoSansTamil-Bold.ttf",
    ("Noto Serif", False): "NotoSerif-Regular.ttf",
    ("Noto Serif", True): "NotoSerif-Bold.ttf",
    ("Cormorant Garamond", False): "CormorantGaramond-Regular.ttf",
    ("Cormorant Garamond", True): "CormorantGaramond-Bold.ttf",
}


@dataclass(frozen=True)
class TextRun:
    """Contiguous single-font shaped run within a line."""

    text: str
    font_family: str
    width: float
    bold: bool


def contains_tamil(text: str) -> bool:
    """Return True if text contains any Unicode Tamil codepoint."""
    return bool(TAMIL_CHAR_RE.search(text))


def resolve_font_choice(name: str | None) -> str:
    """Validate and normalize a CLI/config cover font identifier."""
    if not name:
        return "auto"
    key = name.strip().lower().replace("_", "-").replace(" ", "-")
    if key in FONT_CHOICES:
        return key
    for k, fam in FONT_FAMILIES.items():
        if normalize_key(fam) == normalize_key(name):
            return k
    raise ValueError(f"Unknown cover font '{name}'. Available: {', '.join(FONT_CHOICES)}")


@lru_cache(maxsize=16)
def _load_font_resources(
    family: str,
    bold: bool,
    fonts_dir_str: str | None = None,
) -> tuple[hb.Font, set[int], int]:
    """Load HarfBuzz font, Unicode cmap codepoints, and UPEM (cached)."""
    target_name = _FONT_FILENAMES[(family, bold)]
    fonts_dir = Path(fonts_dir_str) if fonts_dir_str else None
    font_path: Path | None = None
    for candidate in resolve_cover_font_files(fonts_dir):
        if candidate.name == target_name:
            font_path = candidate
            break
    if font_path is None:
        raise FileNotFoundError(f"Bundled font '{target_name}' not found")

    raw = font_path.read_bytes()
    blob = hb.Blob(raw)
    face = hb.Face(blob)
    hb_font = hb.Font(face)
    tt = TTFont(font_path)
    cmap = set(tt.getBestCmap() or ())
    upem = int(tt["head"].unitsPerEm)
    tt.close()
    return hb_font, cmap, upem


def _resolve_script_fonts(
    font_choice: str,
    default_latin: str,
    default_tamil: str,
) -> tuple[str, str]:
    """Return (latin_family, tamil_family) for a user font choice and preset defaults."""
    choice = resolve_font_choice(font_choice)
    if choice == "auto":
        return default_latin, default_tamil
    fam = FONT_FAMILIES[choice]
    if "Tamil" in fam:
        return default_latin, fam
    return fam, default_tamil


def _measure_single_font(
    text: str,
    family: str,
    font_size: float,
    bold: bool,
    fonts_dir: Path | None = None,
) -> float:
    """Shape text with HarfBuzz in a single font family and return pixel advance width."""
    if not text:
        return 0.0
    hb_font, _, upem = _load_font_resources(family, bold, str(fonts_dir) if fonts_dir else None)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf)
    advances = sum(pos.x_advance for pos in (buf.glyph_positions or ()))
    return advances * (font_size / max(1, upem))


def _pick_char_font(
    ch: str,
    latin_family: str,
    tamil_family: str,
    current_family: str,
    bold: bool,
    fonts_dir: Path | None,
) -> str:
    """Choose font family for character ch while avoiding unnecessary script switches."""
    cp = ord(ch)
    if 0x0B80 <= cp <= 0x0BFF:
        return tamil_family
    if ch.isspace():
        _, cur_cmap, _ = _load_font_resources(
            current_family, bold, str(fonts_dir) if fonts_dir else None
        )
        return current_family if cp in cur_cmap else latin_family

    _, cur_cmap, _ = _load_font_resources(
        current_family, bold, str(fonts_dir) if fonts_dir else None
    )
    if cp in cur_cmap:
        return current_family

    _, lat_cmap, _ = _load_font_resources(
        latin_family, bold, str(fonts_dir) if fonts_dir else None
    )
    if cp in lat_cmap:
        return latin_family

    _, tam_cmap, _ = _load_font_resources(
        tamil_family, bold, str(fonts_dir) if fonts_dir else None
    )
    if cp in tam_cmap:
        return tamil_family
    return current_family


def split_script_runs(
    text: str,
    latin_family: str,
    tamil_family: str,
    font_size: float,
    bold: bool = False,
    fonts_dir: Path | None = None,
) -> list[TextRun]:
    """Split a line into contiguous single-font runs measured with HarfBuzz."""
    if not text:
        return []
    initial_family = tamil_family if contains_tamil(text) and not any(
        ("A" <= c <= "Z" or "a" <= c <= "z") for c in text
    ) else (tamil_family if contains_tamil(text.lstrip()[:1]) else latin_family)

    buckets: list[tuple[str, list[str]]] = []
    cur_fam = initial_family
    for ch in text:
        fam = _pick_char_font(ch, latin_family, tamil_family, cur_fam, bold, fonts_dir)
        cur_fam = fam
        if buckets and buckets[-1][0] == fam:
            buckets[-1][1].append(ch)
        else:
            buckets.append((fam, [ch]))

    runs: list[TextRun] = []
    for fam, chars in buckets:
        seg = "".join(chars)
        w = _measure_single_font(seg, fam, font_size, bold, fonts_dir)
        runs.append(TextRun(text=seg, font_family=fam, width=w, bold=bold))
    return runs


def measure_text_width(
    text: str,
    latin_family: str,
    tamil_family: str,
    font_size: float,
    bold: bool = False,
    fonts_dir: Path | None = None,
) -> float:
    """Return exact total shaped advance width for a potentially mixed-script line."""
    return sum(
        run.width
        for run in split_script_runs(text, latin_family, tamil_family, font_size, bold, fonts_dir)
    )


def wrap_text_lines(
    text: str,
    max_width: float,
    latin_family: str,
    tamil_family: str,
    font_size: float,
    bold: bool = False,
    fonts_dir: Path | None = None,
) -> list[str]:
    """Wrap text cleanly at word boundaries using shaped HarfBuzz widths."""
    cleaned = text.strip()
    if not cleaned:
        return []

    wrapped: list[str] = []
    for raw_para in cleaned.splitlines():
        words = raw_para.split()
        if not words:
            continue
        lines: list[str] = []
        current: list[str] = []
        for word in words:
            trial = " ".join([*current, word])
            if current and measure_text_width(
                trial, latin_family, tamil_family, font_size, bold, fonts_dir
            ) > max_width:
                lines.append(" ".join(current))
                current = [word]
            else:
                current.append(word)
        if current:
            lines.append(" ".join(current))

        # Rebalance 2-line split when second line is a short single orphan word
        if len(lines) == 2 and len(lines[1].split()) == 1 and len(lines[0].split()) >= 3:
            all_words = lines[0].split() + lines[1].split()
            mid = len(all_words) // 2
            cand_a = " ".join(all_words[:mid])
            cand_b = " ".join(all_words[mid:])
            if (
                measure_text_width(cand_a, latin_family, tamil_family, font_size, bold, fonts_dir) <= max_width
                and measure_text_width(cand_b, latin_family, tamil_family, font_size, bold, fonts_dir) <= max_width
            ):
                lines = [cand_a, cand_b]

        wrapped.extend(lines)
    return wrapped


def fit_text_block(
    text: str,
    max_width: float,
    max_height: float,
    latin_family: str,
    tamil_family: str,
    *,
    min_size: float,
    max_size: float,
    bold: bool = False,
    line_height_mult: float = 1.28,
    max_lines: int = 4,
    fonts_dir: Path | None = None,
) -> tuple[list[str], float]:
    """Binary-search largest font size so wrapped lines fit cleanly within (max_width, max_height)."""
    cleaned = text.strip()
    if not cleaned:
        return [], min_size

    def _fits(sz: float) -> tuple[bool, list[str]]:
        lines = wrap_text_lines(
            cleaned, max_width, latin_family, tamil_family, sz, bold, fonts_dir
        )
        if not lines or len(lines) > max_lines:
            return False, lines
        if len(lines) * sz * line_height_mult > max_height:
            return False, lines
        max_w = max(
            measure_text_width(ln, latin_family, tamil_family, sz, bold, fonts_dir)
            for ln in lines
        )
        return max_w <= max_width, lines

    lo, hi = min_size, max_size
    best_size = min_size
    best_lines = wrap_text_lines(
        cleaned, max_width, latin_family, tamil_family, min_size, bold, fonts_dir
    )

    for _ in range(16):
        mid = (lo + hi) / 2.0
        ok, lines = _fits(mid)
        if ok:
            best_size = mid
            best_lines = lines
            lo = mid
        else:
            hi = mid

    # Final clamp if a single unbreakable token exceeds max_width even at min_size
    widest = max(
        (measure_text_width(ln, latin_family, tamil_family, best_size, bold, fonts_dir) for ln in best_lines),
        default=0.0,
    )
    if widest > max_width > 0:
        best_size = max(14.0, best_size * (max_width / widest) * 0.96)

    return best_lines, round(best_size, 2)


def _render_svg_line(
    line: str,
    center_x: float,
    baseline_y: float,
    font_size: float,
    fill: str,
    latin_family: str,
    tamil_family: str,
    *,
    bold: bool = False,
    letter_spacing: float = 0.0,
    fonts_dir: Path | None = None,
) -> str:
    """Render one line as a single `<text>` or cleanly aligned script-run `<text>` nodes."""
    runs = split_script_runs(line, latin_family, tamil_family, font_size, bold, fonts_dir)
    weight_attr = ' font-weight="bold"' if bold else ' font-weight="normal"'
    if len(runs) <= 1:
        fam = runs[0].font_family if runs else latin_family
        ls_attr = (
            f' letter-spacing="{letter_spacing:.1f}"'
            if letter_spacing > 0 and not contains_tamil(line)
            else ""
        )
        return (
            f'  <text x="{center_x:.1f}" y="{baseline_y:.1f}" text-anchor="middle" '
            f'fill="{fill}" font-family="{escape(fam)}" font-size="{font_size:.1f}"'
            f'{weight_attr}{ls_attr}>{escape(line)}</text>'
        )

    total_w = sum(r.width for r in runs)
    cursor_x = center_x - total_w / 2.0
    parts: list[str] = []
    for run in runs:
        parts.append(
            f'  <text x="{cursor_x:.1f}" y="{baseline_y:.1f}" text-anchor="start" '
            f'fill="{fill}" font-family="{escape(run.font_family)}" '
            f'font-size="{font_size:.1f}"{weight_attr}>{escape(run.text)}</text>'
        )
        cursor_x += run.width
    return "\n".join(parts)


def render_typography_layer(
    *,
    title: str,
    authors: str,
    subtitle: str,
    publisher: str,
    safe_text_box: tuple[float, float, float, float],
    palette: FoilPalette,
    font_choice: str,
    default_latin_font: str,
    default_tamil_font: str,
    fonts_dir: Path | None = None,
) -> str:
    """Layout and render Title, Subtitle, Divider, Author(s), and Publisher SVG elements."""
    bx, by, bw, bh = safe_text_box
    cx = bx + bw / 2.0
    latin_fam, tamil_fam = _resolve_script_fonts(font_choice, default_latin_font, default_tamil_font)

    # Allocate hierarchical budget inside safe_text_box
    has_sub = bool(subtitle.strip())
    has_auth = bool(authors.strip())
    has_pub = bool(publisher.strip())

    pub_reserve = 78.0 if has_pub else 0.0
    main_avail_h = max(240.0, bh - pub_reserve)

    title_max_h = main_avail_h * (0.48 if has_sub else 0.56)
    title_lines, title_sz = fit_text_block(
        title.strip() or "Untitled Book",
        max_width=bw * 0.94,
        max_height=title_max_h,
        latin_family=latin_fam,
        tamil_family=tamil_fam,
        min_size=40.0,
        max_size=122.0,
        bold=True,
        line_height_mult=1.26,
        max_lines=4,
        fonts_dir=fonts_dir,
    )
    title_lh = title_sz * 1.26
    title_h = len(title_lines) * title_lh

    sub_lines: list[str] = []
    sub_sz = 36.0
    sub_lh = 44.0
    sub_h = 0.0
    if has_sub:
        sub_lines, sub_sz = fit_text_block(
            subtitle.strip(),
            max_width=bw * 0.86,
            max_height=main_avail_h * 0.16,
            latin_family=latin_fam,
            tamil_family=tamil_fam,
            min_size=26.0,
            max_size=min(48.0, title_sz * 0.54),
            bold=False,
            line_height_mult=1.28,
            max_lines=2,
            fonts_dir=fonts_dir,
        )
        sub_lh = sub_sz * 1.28
        sub_h = len(sub_lines) * sub_lh

    auth_lines: list[str] = []
    auth_sz = 46.0
    auth_lh = 58.0
    auth_h = 0.0
    if has_auth:
        auth_lines, auth_sz = fit_text_block(
            authors.strip(),
            max_width=bw * 0.88,
            max_height=main_avail_h * 0.22,
            latin_family=latin_fam,
            tamil_family=tamil_fam,
            min_size=30.0,
            max_size=min(64.0, title_sz * 0.65),
            bold=True,
            line_height_mult=1.26,
            max_lines=2,
            fonts_dir=fonts_dir,
        )
        auth_lh = auth_sz * 1.26
        auth_h = len(auth_lines) * auth_lh

    gap_title_sub = 24.0 if has_sub else 0.0
    gap_divider = 56.0 if has_auth else 0.0
    total_stack_h = title_h + gap_title_sub + sub_h + gap_divider + auth_h

    cursor_y = by + max(16.0, (main_avail_h - total_stack_h) / 2.0)
    elements: list[str] = []

    # 1. Title
    for ln in title_lines:
        baseline = cursor_y + title_sz * 0.86
        elements.append(
            _render_svg_line(
                ln,
                cx,
                baseline,
                title_sz,
                "url(#foil-text)",
                latin_fam,
                tamil_fam,
                bold=True,
                fonts_dir=fonts_dir,
            )
        )
        cursor_y += title_lh

    # 2. Subtitle
    if sub_lines:
        cursor_y += gap_title_sub
        for ln in sub_lines:
            baseline = cursor_y + sub_sz * 0.86
            elements.append(
                _render_svg_line(
                    ln,
                    cx,
                    baseline,
                    sub_sz,
                    palette.subtitle,
                    latin_fam,
                    tamil_fam,
                    bold=False,
                    fonts_dir=fonts_dir,
                )
            )
            cursor_y += sub_lh

    # 3. Ornamental Divider + Author(s)
    if auth_lines:
        div_y = cursor_y + gap_divider * 0.48
        half_w = min(210.0, bw * 0.28)
        elements.append(
            f'  <line x1="{cx - half_w:.1f}" y1="{div_y:.1f}" x2="{cx - 18:.1f}" y2="{div_y:.1f}" '
            f'stroke="url(#foil-soft)" stroke-width="2.0" opacity="0.85"/>'
        )
        elements.append(
            f'  <polygon points="{cx:.1f},{div_y - 8:.1f} {cx + 10:.1f},{div_y:.1f} '
            f'{cx:.1f},{div_y + 8:.1f} {cx - 10:.1f},{div_y:.1f}" fill="url(#foil-grad)"/>'
        )
        elements.append(
            f'  <line x1="{cx + 18:.1f}" y1="{div_y:.1f}" x2="{cx + half_w:.1f}" y2="{div_y:.1f}" '
            f'stroke="url(#foil-soft)" stroke-width="2.0" opacity="0.85"/>'
        )
        cursor_y += gap_divider
        for ln in auth_lines:
            baseline = cursor_y + auth_sz * 0.86
            elements.append(
                _render_svg_line(
                    ln,
                    cx,
                    baseline,
                    auth_sz,
                    palette.highlight,
                    latin_fam,
                    tamil_fam,
                    bold=True,
                    fonts_dir=fonts_dir,
                )
            )
            cursor_y += auth_lh

    # 4. Publisher footer inside bottom of safe_text_box
    if has_pub:
        pub_lines, pub_sz = fit_text_block(
            publisher.strip(),
            max_width=bw * 0.82,
            max_height=64.0,
            latin_family=latin_fam,
            tamil_family=tamil_fam,
            min_size=22.0,
            max_size=34.0,
            bold=False,
            line_height_mult=1.22,
            max_lines=1,
            fonts_dir=fonts_dir,
        )
        if pub_lines:
            pub_y = by + bh - 12.0
            elements.append(
                _render_svg_line(
                    pub_lines[0],
                    cx,
                    pub_y,
                    pub_sz,
                    palette.subtitle,
                    latin_fam,
                    tamil_fam,
                    bold=False,
                    letter_spacing=2.2,
                    fonts_dir=fonts_dir,
                )
            )

    body = "\n".join(elements)
    return f'<g id="layer-typography">\n{body}\n</g>'
