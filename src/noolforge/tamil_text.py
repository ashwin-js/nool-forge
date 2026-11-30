"""Tamil morphological word-wrap rejoining and text normalization."""

from __future__ import annotations

from collections import Counter
import re
import unicodedata

from noolforge.models import PageData


TAMIL_RANGE_RE = re.compile(r"[\u0B80-\u0BFF]")
TAMIL_COMBINING_PREFIX_CHARS = set(
    "\u0B82\u0BBE\u0BBF\u0BC0\u0BC1\u0BC2\u0BC6\u0BC7\u0BC8\u0BCA\u0BCB\u0BCC\u0BCD\u0BD7"
)
IMPOSSIBLE_WORD_FINAL_PULLI = set("ஞ்ந்ற்")
IMPOSSIBLE_WORD_INITIAL_TAMIL = set("ழளறணன")
IMPOSSIBLE_YA_PREFIXES = (
    "யி", "யீ", "யை", "யெ", "யே", "யொ",
    "யாது", "யானது", "யாசம", "யாளம்", "யூட்டர்", "யூக", "யோடு", "யுடன்",
)

# Bound Tamil suffixes / word tails that cannot stand as independent words after a line wrap.
BOUND_RIGHT_SUFFIXES = (
    # Plural & case suffixes
    "களில்", "களைக்", "களைச்", "களைப்", "களைத்", "களை", "களுக்கு", "களின்", "களும்", "களோ", "களா",
    "ளின்", "ளில்", "ளுக்கு", "ளை", "ளும்", "ளார்", "ளான்", "ளால்", "ளோ",
    # Present / future / past verb inflections
    "கிறேன்", "கிறான்", "கிறாள்", "கிறார்கள்", "கிறோம்", "கிறீர்கள்", "கிறது", "கின்றன",
    "கிறதா", "கிறதோ", "கிறதே", "கிறனே", "கிறீங்க", "கிறீர்களா",
    "காமலேயே", "காமல்", "கணும்", "கறாங்க", "கறது", "கின்னு", "கிட்டு", "கிட்டே",
    "விற்கு", "வோடு", "வுடன்", "வார்கள்", "வாள்", "வான்", "வேன்", "வோம்",
    "வதை", "வதால்", "வதற்கு", "வதில்", "வதினால்", "வது", "வொரு", "வையோ",
    "பவர்கள்", "பவர்", "பவள்", "பவன்", "படுகிறோம்", "படுகிறது", "பட்டேன்", "பட்டது", "பட்டார்",
    "பட்டான்", "படுத்திக்", "பிட்டிருந்தார்", "பிப்பேன்", "பித்து",
    "தாளனுடைய", "தார்கள்", "தாள்", "தார்", "தேன்", "தோம்", "தீர்களா", "தேண்டா",
    "தனம்", "தனமா", "தையும்", "திற்காகவோ", "திற்குள்", "திற்கு", "தாகணும்",
    "திருக்கிறார்", "திருக்கக்", "திருந்தான்", "திருந்தாரு", "திருப்ப",
    "டார்கள்", "டான்", "டாள்", "டார்", "டது", "டேன்", "டோம்", "டீர்கள்",
    "டிருக்க", "டிருந்த", "டிருக்கும்", "டிருப்ப", "டிய", "டோக்கள்", "டென்று", "டபத்தில்",
    # Other common wrapped bound fragments
    "காரர்கள்", "காரன்", "காரர்", "கேற்ப", "கியத்தோடு", "காக", "குள்ள", "காரு",
    "ருந்து", "ருடன்", "ரிலிருந்து", "ராஜ்யமும்",
    "பெக்டர்", "பெக்டருக்கு", "பிராயம்", "படிகளை", "மெண்டின்", "தைக்குக்",
    "பவத்தை", "பவத்", "தில்லை",
)

EXACT_BOUND_RIGHT_SUFFIXES = {
    "பட்டு", "பட்டுக்", "பட்ட", "படுத்த", "டாக", "வார்", "கிற", "யான",
}

# Incomplete stems / prefixes on the left side of a wrap that cannot stand alone.
INCOMPLETE_LEFT_PREFIXES = {
    "இப்", "அப்", "அவ்வப்", "ஒவ்", "அனு", "அல", "வித்தி", "அபிப்", "ஆரோ",
    "இன்ஸ்", "கம்ப்", "ரிப்", "ரிடை", "ஆக்ஸி", "தற்", "தொழிற்", "ஆரம்",
    "பொம்பளை", "உருப்", "அவஸ்", "நெகிழ்", "சாம்", "கம்பார்ட்", "விட்டுவிட்",
    "எழுத்", "பதிப்பித்", "உட்பட்", "மண்", "மற்றோரிடத்", "சீர்திருத்",
    "பிரதிபலித்", "பத்திரிக்கைகளுக்", "காப்பாற்", "மங்குத்",
}


def strip_outer_punct(token: str) -> tuple[str, str, str]:
    """Split leading/trailing quote and punctuation wrappers from a token."""
    lead_chars = "\"'“”‘’(["
    trail_chars = "\"'“”‘’.,;:!?()[]—-…"
    start = 0
    end = len(token)
    while start < end and token[start] in lead_chars:
        start += 1
    while end > start and token[end - 1] in trail_chars:
        end -= 1
    return token[:start], token[start:end], token[end:]


def build_clean_vocab(pages: list[PageData]) -> Counter[str]:
    """Build interior word vocabulary from tokens not touching line or cross-page wrap edges."""
    vocab: Counter[str] = Counter()
    for page in pages:
        for block_idx, block in enumerate(page.blocks):
            lines = [ln.text.strip() for ln in block.lines if ln.text.strip()]
            if not lines:
                continue
            last_idx = len(lines) - 1
            for li, line in enumerate(lines):
                words = line.split()
                for wi, word in enumerate(words):
                    # First token of a wrapped line (or top block on page) may be a cross-wrap tail
                    if wi == 0 and (li > 0 or block_idx == 0 or page.page_num > 1):
                        continue
                    # Last token without terminal punctuation may be a wrap prefix
                    if wi == len(words) - 1 and (
                        li < last_idx or word[-1] not in ".?!…”’)"
                    ):
                        continue
                    _, core, _ = strip_outer_punct(word)
                    if core:
                        vocab[core] += 1
    return vocab


def should_join_without_space(
    left_tok: str,
    right_tok: str,
    vocab: Counter[str],
    hyphen_keep_pairs: set[tuple[str, str]] | None = None,
) -> tuple[bool, str, str]:
    """Decide whether left_tok + <wrap> + right_tok is a split single word.

    Returns (join_no_space, normalized_left_tok, normalized_right_tok).
    """
    keep_pairs = hyphen_keep_pairs or set()
    _, lc, l_trail = strip_outer_punct(left_tok)
    r_lead, rc, _ = strip_outer_punct(right_tok)
    if not lc or not rc:
        return False, left_tok, right_tok

    # Rule 0: OCR comma artifact inside a broken word (e.g., 'நடந்த,' + 'தில்லை.”')
    if left_tok.endswith(",") and not r_lead:
        bare_left = left_tok[:-1]
        if bare_left and TAMIL_RANGE_RE.match(bare_left[-1]) and rc == "தில்லை":
            return True, bare_left, right_tok

    # Rule 1: Hyphenated line wraps
    if left_tok.endswith("-") and not l_trail[:-1]:
        if (left_tok, rc) in keep_pairs:
            return True, left_tok, right_tok
        if re.match(r"^[A-Za-z]+-$", left_tok) and re.match(r"^[A-Za-z]+$", rc):
            return True, left_tok, right_tok
        if TAMIL_RANGE_RE.search(left_tok) and TAMIL_RANGE_RE.search(rc):
            return True, left_tok[:-1], right_tok

    # If left token ended with sentence/clause punctuation or quote, never merge words.
    if left_tok[-1] in ".?!,;:\"”’…)":
        return False, left_tok, right_tok
    if r_lead:
        return False, left_tok, right_tok

    # Rule 2: right starts with Tamil combining vowel sign or pulli.
    if rc[0] in TAMIL_COMBINING_PREFIX_CHARS:
        return True, left_tok, right_tok

    # Rule 3: left ends with a Tamil consonant+pulli that cannot terminate a Tamil word.
    if lc.endswith("\u0bcd") and len(lc) >= 2:
        if lc[-2] in IMPOSSIBLE_WORD_FINAL_PULLI:
            return True, left_tok, right_tok
        if lc[-2] == "ங" and rc.startswith(("க", "ங")):
            return True, left_tok, right_tok

    # Rule 4: right starts with Tamil characters/prefixes that never begin standalone Tamil words.
    if rc[0] in IMPOSSIBLE_WORD_INITIAL_TAMIL:
        return True, left_tok, right_tok
    if rc.startswith(IMPOSSIBLE_YA_PREFIXES):
        return True, left_tok, right_tok
    if rc.startswith("யு") and not rc.startswith(("யுத்த", "யுக")):
        return True, left_tok, right_tok

    # Rule 5: Corpus interior vocabulary proof (unless both halves exist independently).
    joined = lc + rc
    if joined in vocab and not (lc in vocab and rc in vocab):
        return True, left_tok, right_tok

    # Rule 6: Incomplete left stem or unambiguous bound Tamil suffix on the right.
    if lc in INCOMPLETE_LEFT_PREFIXES:
        return True, left_tok, right_tok
    if rc in EXACT_BOUND_RIGHT_SUFFIXES and not (lc in vocab and rc in vocab):
        return True, left_tok, right_tok
    if any(rc.startswith(suf) for suf in BOUND_RIGHT_SUFFIXES):
        if not (lc in vocab and rc in vocab):
            return True, left_tok, right_tok

    return False, left_tok, right_tok


def join_wrapped_lines(
    lines: list[str],
    vocab: Counter[str],
    audit: list[tuple[str, str, str]],
    hyphen_keep_pairs: set[tuple[str, str]] | None = None,
) -> str:
    """Join wrapped print lines from one paragraph, rejoining mid-word splits."""
    cleaned_lines = [ln.strip() for ln in lines if ln.strip()]
    if not cleaned_lines:
        return ""
    acc = cleaned_lines[0]
    for nxt in cleaned_lines[1:]:
        l_parts = acc.rsplit(" ", 1)
        r_parts = nxt.split(" ", 1)
        lw = l_parts[-1]
        rw = r_parts[0]
        join_no_space, new_lw, new_rw = should_join_without_space(
            lw, rw, vocab, hyphen_keep_pairs=hyphen_keep_pairs
        )
        l_prefix = (l_parts[0] + " ") if len(l_parts) > 1 else ""
        r_suffix = (" " + r_parts[1]) if len(r_parts) > 1 else ""
        if join_no_space:
            merged = new_lw + new_rw
            audit.append((lw, rw, merged))
            acc = l_prefix + merged + r_suffix
        else:
            acc = l_prefix + new_lw + " " + new_rw + r_suffix
    return acc


def normalize_tamil_text(
    text: str,
    literal_fixes: list[tuple[str, str]] | None = None,
) -> str:
    """Normalize Tamil Unicode, punctuation spacing, and stray OCR symbols."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = text.replace("\u200b", "").replace("\ufeff", "").replace("\u00ad", "")
    text = text.replace("\u2009", " ").replace("\u2011", "-").replace("\u2012", "–")

    if literal_fixes:
        for old, new in literal_fixes:
            text = text.replace(old, new)

    # Strip stray backticks attached to Tamil letters from OCR punctuation confusion
    text = re.sub(r"(?<=[\u0B80-\u0BFF])`|`(?=[\u0B80-\u0BFF])", "", text)

    # Collapse whitespace
    text = re.sub(r"[ \t]+", " ", text).strip()

    # Remove stray spaces before punctuation (except opening ellipsis at start)
    text = re.sub(r"(?<!^)\s+([,;:.?!])", r"\1", text)

    # Normalize double dots '..' -> '...' (while keeping single '.' and existing '...')
    text = re.sub(r"(?<!\.)\.\.(?!\.)", "...", text)

    # Normalize paired single quotes used as double quotes
    text = text.replace("‘‘", "“").replace("’’", "”")

    # Add space after comma/colon/semicolon when followed directly by Tamil letter
    text = re.sub(r"([,;])([\u0B80-\u0BFF])", r"\1 \2", text)
    text = re.sub(r":([\u0B80-\u0BFF])", r": \1", text)

    # Add space between English word and Tamil helper verb when missing
    text = re.sub(r"([A-Za-z]{2,})(பண்ண|செய்ய|ஆகி|இரு)", r"\1 \2", text)

    # Remove trailing/leading square ornament symbols merged into paragraphs
    text = re.sub(r"\s*[☐□](?:\s*[☐□])*\s*$", "", text)
    text = re.sub(r"^\s*[☐□](?:\s*[☐□])*\s*", "", text)

    return text.strip()
