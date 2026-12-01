"""Shared data models and intermediate representations for NoolForge."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
from pathlib import Path


class ExtractionMode(str, Enum):
    """Per-page extraction path chosen by the PDF classifier."""

    DIRECT = "direct"
    TSCII = "tscii"
    OCR = "ocr"
    BLANK = "blank"


class OcrPolicy(str, Enum):
    """User-selectable policy controlling when OCR is invoked."""

    AUTO = "auto"
    ALWAYS = "always"
    NEVER = "never"


class OcrMode(str, Enum):
    """Execution mode for the PaddleOCR engine."""

    AUTO = "auto"
    LOCAL = "local"
    API = "api"


class OcrProvider(str, Enum):
    """Cloud OCR provider selection when API mode is active."""

    AUTO = "auto"
    BAIDU = "baidu"
    OPENPARSER = "openparser"


class CoverMode(str, Enum):
    """Cover sourcing mode for EPUB generation."""

    AUTO = "auto"
    PDF = "pdf"
    GENERATE = "generate"
    NONE = "none"


@dataclass
class PageLine:
    """A single visual text line with PDF-point bounding box and font metadata."""

    text: str
    x1: float
    y1: float
    x2: float
    y2: float
    font_size: float = 0.0
    is_bold: bool = False
    is_italic: bool = False
    confidence: float = 1.0

    @property
    def height(self) -> float:
        return max(0.0, self.y2 - self.y1)

    @property
    def width(self) -> float:
        return max(0.0, self.x2 - self.x1)

    @property
    def center_x(self) -> float:
        return (self.x1 + self.x2) / 2.0


@dataclass
class PageBlock:
    """A contiguous block of lines on a page (paragraph, heading, poem, list, etc.)."""

    lines: list[PageLine]
    x1: float
    y1: float
    x2: float
    y2: float
    avg_font_size: float = 0.0
    is_bold: bool = False
    source: ExtractionMode = ExtractionMode.DIRECT

    @property
    def text(self) -> str:
        return "\n".join(ln.text for ln in self.lines if ln.text.strip())

    @property
    def width(self) -> float:
        return max(0.0, self.x2 - self.x1)

    @property
    def height(self) -> float:
        return max(0.0, self.y2 - self.y1)

    @property
    def center_x(self) -> float:
        return (self.x1 + self.x2) / 2.0


@dataclass
class PageImage:
    """An embedded or cropped non-text illustration positioned on a page."""

    data: bytes
    ext: str  # "jpg" or "png"
    x1: float
    y1: float
    x2: float
    y2: float
    alt: str = "விளக்கப் படம்"


@dataclass
class PageData:
    """Normalized page representation produced by direct PDF extraction or PaddleOCR."""

    page_num: int  # 1-based page number
    width: float
    height: float
    mode: ExtractionMode
    reason: str
    blocks: list[PageBlock] = field(default_factory=list)
    images: list[PageImage] = field(default_factory=list)


@dataclass
class BookMetadata:
    """Document-level metadata and optional PDF outline."""

    title: str
    authors: str
    publisher: str = ""
    subtitle: str = ""
    language: str = "ta"
    identifier: str = ""
    toc_outline: list[tuple[int, str, int]] = field(default_factory=list)  # (level, title, 1-based page)
    cover_image: tuple[bytes, str] | None = None


@dataclass
class BookProfile:
    """Optional per-book overrides loaded from JSON."""

    start_page: int = 1
    chapter_title_overrides: dict[int, tuple[str, str]] = field(default_factory=dict)
    literal_fixes: list[tuple[str, str]] = field(default_factory=list)
    hyphen_keep_pairs: set[tuple[str, str]] = field(default_factory=set)
    skip_pages: set[int] = field(default_factory=set)
    colophon_lines: list[str] = field(default_factory=list)


@dataclass
class ContentNode:
    """Semantic book node ready for XHTML / EPUB 3 rendering."""

    kind: str  # h1, h2, p, byline, dateline, poem, hr, ol, ul, figure
    text: str = ""
    lines: list[str] = field(default_factory=list)
    items: list[str] = field(default_factory=list)
    start: int = 1
    img_src: str = ""
    img_alt: str = ""
    caption: str = ""
    node_id: str = ""
    page_num: int = 0


def load_book_profile(profile_path: Path | None) -> BookProfile:
    """Load optional book-specific override JSON if provided."""
    if profile_path is None:
        return BookProfile()
    raw = json.loads(profile_path.read_text(encoding="utf-8"))

    chapter_overrides: dict[int, tuple[str, str]] = {}
    for k, v in raw.get("chapter_title_overrides", {}).items():
        if isinstance(v, list) and len(v) >= 2:
            chapter_overrides[int(k)] = (str(v[0]), str(v[1]))
        elif isinstance(v, str):
            chapter_overrides[int(k)] = (v, f"ch-{int(k):03d}")

    literal_fixes = [
        (str(pair[0]), str(pair[1]))
        for pair in raw.get("literal_fixes", [])
        if isinstance(pair, list) and len(pair) >= 2
    ]
    hyphen_keep_pairs = {
        (str(pair[0]), str(pair[1]))
        for pair in raw.get("hyphen_keep_pairs", [])
        if isinstance(pair, list) and len(pair) >= 2
    }
    start_page = int(raw.get("start_page", 1))
    skip_pages = {int(p) for p in raw.get("skip_pages", [])}
    colophon_lines = [str(x) for x in raw.get("colophon_lines", []) if str(x).strip()]

    return BookProfile(
        start_page=start_page,
        chapter_title_overrides=chapter_overrides,
        literal_fixes=literal_fixes,
        hyphen_keep_pairs=hyphen_keep_pairs,
        skip_pages=skip_pages,
        colophon_lines=colophon_lines,
    )
