"""TSCII (standard 1.7 and hybrid PDF-TSCII) detection and Unicode conversion."""

from __future__ import annotations

import re
import unicodedata

from tamil.txt2unicode.encode2unicode import tscii2unicode

from noolforge.models import ExtractionMode, PageBlock, PageData, PageLine
from noolforge.tamil_text import TAMIL_COMBINING_PREFIX_CHARS, TAMIL_RANGE_RE, strip_outer_punct


# Raw C1 byte -> cp1252 character mapping for glyphs where open-tamil tscii2utf8 uses cp1252
_RAW_C1_TO_CP1252 = {
    "\x82": "‚",
    "\x83": "ƒ",
    "\x84": "„",
    "\x85": "…",
    "\x86": "†",
    "\x87": "‡",
    "\x88": "ˆ",
    "\x89": "‰",
    "\x8a": "Š",
    "\x8b": "‹",
    "\x8c": "Œ",
    "\x91": "‘",
    "\x92": "’",
    "\x93": "“",
    "\x94": "”",
    "\x99": "™",
    "\x9b": "›",
    "\x9c": "œ",
    "\x9f": "Ÿ",
}
_CP1252_TSCII_SET = set(_RAW_C1_TO_CP1252.values())

# Valid TSCII 1.7 character slots in 0x80..0xFE (plus cp1252 equivalents)
_VALID_STANDARD_TSCII_EXT = (
    set(range(0x80, 0xA0))
    | set(range(0xA1, 0xAA))
    | set(range(0xAA, 0xFF))
)

# Hybrid PDF-TSCII (e.g. Pustaka / broken-ToUnicode TSCII PDFs) deterministic glyph map
_HYBRID_GLYPH_MAP: dict[str, str] = {
    "L": "க்ஷ",
    "M": "க்",
    "N": "ங்",
    "O": "ச்",
    "P": "ஜ்",
    "Q": "ஞ்",
    "R": "ட்",
    "S": "ண்",
    "T": "த்",
    "U": "ந்",
    "V": "ன்",
    "W": "ப்",
    "X": "ம்",
    "Y": "ய்",
    "Z": "ர்",
    "[": "ற்",
    "\\": "ல்",
    "]": "ள்",
    "^": "ழ்",
    "_": "வ்",
    "a": "ஷ்",
    "b": "ஸ்",
    "c": "ஹ்",
    "e": "கு",
    "f": "கூ",
    "g": "ஙு",
    "h": "ஙூ",
    "j": "சு",
    "k": "சூ",
    "l": "ஞு",
    "m": "ஞூ",
    "n": "டி",
    "o": "டீ",
    "p": "டு",
    "q": "டூ",
    "r": "ணு",
    "s": "ணூ",
    "t": "து",
    "u": "தூ",
    "v": "நு",
    "w": "நூ",
    "x": "னு",
    "y": "னூ",
    "z": "பீ",
    "{": "பு",
    "|": "பூ",
    "}": "மு",
    "~": "மூ",
    "\x80": "யு",
    "\x81": "யூ",
    "\x82": "ரு",
    "\x83": "ரூ",
    "\x84": "று",
    "\x85": "றூ",
    "\x86": "லி",
    "\x87": "லீ",
    "\x88": "லு",
    "\x89": "லூ",
    "\x8a": "ளு",
    "\x8b": "ளு",
    "\x8c": "ழு",
    "\x8d": "ழூ",
    "\x8e": "வீ",
    "\x8f": "வு",
    "\x90": "வூ",
    "\x91": "ஸி",
    "\x92": "ஸீ",
    "\x94": "ி",
    "\x95": "ி",
    "\x96": "ி",
}

_HYBRID_TRIGGER_RE = re.compile(r"[\u0B80-\u0BFF\x80-\x96\\\]\^_`{\|}~]")
_HYBRID_CORRUPT_RE = re.compile(
    r"[\u0B80-\u0BFF][A-Za-z]"
    r"|[A-Za-z][\u0B80-\u0BFF].*[A-Za-z]"
    r"|[\\[\]{}|^~_<>•„‚ƒ†‡ˆŠ‹ŒŽ]"
)
_TAMIL_BASE_CONSONANT = r"(?:க்ஷ|[\u0B95-\u0BB9])"
_STANDARD_TSCII_FONT_RE = re.compile(r"(?:^|[^a-z])(tscii|tsc[-_]?)(?![a-z])", re.IGNORECASE)


def _prep_for_open_tamil_tscii(text: str) -> str:
    """Translate raw C1 bytes into the cp1252 glyphs expected by open-tamil's tscii2unicode."""
    return "".join(_RAW_C1_TO_CP1252.get(ch, ch) for ch in text)


def convert_standard_tscii(text: str) -> str:
    """Convert standard 8-bit / cp1252 TSCII 1.7 text to NFC Unicode Tamil."""
    prepped = _prep_for_open_tamil_tscii(text)
    converted = tscii2unicode(prepped)
    return unicodedata.normalize("NFC", converted)


def is_standard_tscii(raw_text: str, font_names: set[str] | None = None) -> bool:
    """Return True if text appears to be standard TSCII 1.7 encoded."""
    non_ws = re.sub(r"\s+", "", raw_text)
    if not non_ws or TAMIL_RANGE_RE.search(non_ws):
        return False

    ext_chars = [
        ch
        for ch in non_ws
        if ord(ch) >= 128
    ]
    has_tsc_font = any(
        _STANDARD_TSCII_FONT_RE.search(fn.split("+", 1)[-1])
        for fn in (font_names or set())
    )

    if not ext_chars and not has_tsc_font:
        return False

    valid_tscii_ext = sum(
        1
        for ch in ext_chars
        if ord(ch) in _VALID_STANDARD_TSCII_EXT or ch in _CP1252_TSCII_SET
    )
    if ext_chars and (valid_tscii_ext / len(ext_chars)) < 0.85:
        return False
    if not has_tsc_font and (len(ext_chars) / len(non_ws)) < 0.05:
        return False

    converted = convert_standard_tscii(raw_text)
    conv_non_ws = re.sub(r"\s+", "", converted)
    tamil_count = len(TAMIL_RANGE_RE.findall(conv_non_ws))
    if tamil_count < 3 or (tamil_count / max(1, len(conv_non_ws))) < 0.25:
        return False

    # Confirm converted words are well-ordered (no combining vowel signs starting words)
    tamil_cores = []
    for tok in converted.split():
        _, core, _ = strip_outer_punct(tok)
        if core and TAMIL_RANGE_RE.search(core):
            tamil_cores.append(core)
    if tamil_cores:
        bad_prefix = sum(1 for c in tamil_cores if c[0] in TAMIL_COMBINING_PREFIX_CHARS)
        if bad_prefix / len(tamil_cores) > 0.05:
            return False

    return True


def _is_normal_english_word(tok: str) -> bool:
    alpha = "".join(ch for ch in tok if ch.isalpha())
    return (
        len(alpha) >= 3
        and alpha.islower()
        and any(v in alpha for v in "aeiou")
        and not re.search(r"[bcdfghjklmnpqrstvwxyz]{3,}", alpha)
    )


def _convert_hybrid_token(tok: str, tamil_line: bool) -> str:
    if tok in {"\x94", "\x95", "\x96"}:
        return "•"

    has_trigger = bool(_HYBRID_TRIGGER_RE.search(tok))
    if not has_trigger:
        if not (
            tamil_line
            and any(ch in _HYBRID_GLYPH_MAP for ch in tok)
            and all(ch in _HYBRID_GLYPH_MAP or not ch.isalpha() for ch in tok)
            and not _is_normal_english_word(tok)
        ):
            return tok

    out = "".join(_HYBRID_GLYPH_MAP.get(ch, ch) for ch in tok)
    # When AU length mark (\u0BD7) precedes a Tamil vowel sign/pulli, it stands for base ள (\u0BB3).
    out = re.sub(r"\u0BD7(?=[\u0BBE-\u0BCD])", "\u0BB3", out)
    out = re.sub(rf"\u0BC6({_TAMIL_BASE_CONSONANT})\u0BBE", "\\1\u0BCA", out)
    out = re.sub(rf"\u0BC7({_TAMIL_BASE_CONSONANT})\u0BBE", "\\1\u0BCB", out)
    out = re.sub(rf"\u0BC6({_TAMIL_BASE_CONSONANT})\u0BD7(?![\u0BBE-\u0BCD])", "\\1\u0BCC", out)
    out = re.sub(rf"([\u0BC6\u0BC7\u0BC8])({_TAMIL_BASE_CONSONANT})", r"\2\1", out)
    return unicodedata.normalize("NFC", out)


def convert_hybrid_pdf_tscii(text: str) -> str:
    """Convert hybrid PDF-TSCII (partial Unicode + C1/ASCII glyph slots) to Unicode Tamil."""
    converted_lines: list[str] = []
    for line in text.splitlines():
        parts = re.split(r"(\s+)", line)
        word_toks = [p for p in parts if p and not p.isspace()]
        tamil_hits = sum(1 for t in word_toks if _HYBRID_TRIGGER_RE.search(t))
        tamil_line = tamil_hits >= max(1, len(word_toks) // 2)
        converted_lines.append(
            "".join(p if p.isspace() else _convert_hybrid_token(p, tamil_line) for p in parts)
        )
    return "\n".join(converted_lines)


def is_hybrid_pdf_tscii(raw_text: str) -> bool:
    """Detect hybrid PDF-TSCII encoding and verify conversion cleans C1/visual anomalies."""
    non_ws = re.sub(r"\s+", "", raw_text)
    if not non_ws or TAMIL_RANGE_RE.search(non_ws) is None:
        return False
    if any(ord(ch) < 32 for ch in non_ws):
        return False

    c1_glyphs = sum(1 for ch in non_ws if 0x80 <= ord(ch) <= 0x96)
    tokens = raw_text.split()
    tamil_cores = []
    for tok in tokens:
        _, core, _ = strip_outer_punct(tok)
        if core and TAMIL_RANGE_RE.search(core):
            tamil_cores.append(core)

    visual_prefix = sum(1 for c in tamil_cores if c[0] in TAMIL_COMBINING_PREFIX_CHARS)
    mixed_corrupt = sum(1 for c in tamil_cores if _HYBRID_CORRUPT_RE.search(c))

    looks_hybrid = (
        c1_glyphs >= 2
        or (len(tamil_cores) >= 3 and visual_prefix >= 2)
        or (len(tamil_cores) >= 3 and mixed_corrupt >= 3 and (mixed_corrupt / len(tamil_cores)) > 0.05)
    )
    if not looks_hybrid:
        return False

    # Confirm conversion eliminates C1 controls and produces valid Tamil without leftover visual prefixes
    converted = convert_hybrid_pdf_tscii(raw_text)
    conv_non_ws = re.sub(r"\s+", "", converted)
    remaining_c1 = sum(1 for ch in conv_non_ws if 0x7F <= ord(ch) <= 0x9F)
    if remaining_c1 > 0:
        return False

    conv_tamil_cores = []
    for tok in converted.split():
        _, core, _ = strip_outer_punct(tok)
        if core and TAMIL_RANGE_RE.search(core):
            conv_tamil_cores.append(core)
    if not conv_tamil_cores:
        return False

    remaining_vis = sum(1 for c in conv_tamil_cores if c[0] in TAMIL_COMBINING_PREFIX_CHARS)
    return (remaining_vis / len(conv_tamil_cores)) <= 0.02


def detect_tscii_kind(raw_text: str, font_names: set[str] | None = None) -> str | None:
    """Return 'hybrid_pdf_tscii', 'standard_tscii', or None."""
    if is_hybrid_pdf_tscii(raw_text):
        return "hybrid_pdf_tscii"
    if is_standard_tscii(raw_text, font_names):
        return "standard_tscii"
    return None


def convert_tscii_page_blocks(page: PageData, reason: str) -> PageData:
    """Convert all text lines in a PageData extracted from a TSCII PDF into Unicode Tamil."""
    converter = convert_hybrid_pdf_tscii if "hybrid" in reason else convert_standard_tscii
    converted_blocks: list[PageBlock] = []
    for blk in page.blocks:
        new_lines = [
            PageLine(
                text=converter(ln.text),
                x1=ln.x1,
                y1=ln.y1,
                x2=ln.x2,
                y2=ln.y2,
                font_size=ln.font_size,
                is_bold=ln.is_bold,
                is_italic=ln.is_italic,
                confidence=ln.confidence,
            )
            for ln in blk.lines
        ]
        converted_blocks.append(
            PageBlock(
                lines=new_lines,
                x1=blk.x1,
                y1=blk.y1,
                x2=blk.x2,
                y2=blk.y2,
                avg_font_size=blk.avg_font_size,
                is_bold=blk.is_bold,
                source=ExtractionMode.TSCII,
            )
        )
    return PageData(
        page_num=page.page_num,
        width=page.width,
        height=page.height,
        mode=ExtractionMode.TSCII,
        reason=reason,
        blocks=converted_blocks,
        images=page.images,
    )
