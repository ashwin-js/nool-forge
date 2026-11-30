"""Unit tests for ocr_tamil details=2 parsing and spatial block reconstruction."""

import numpy as np

from noolforge.models import ExtractionMode, PageImage
from noolforge.ocr_engine import OcrWord, _has_words_inside, parse_ocr_details, words_to_blocks


def test_parse_ocr_details_scales_to_pdf_points():
    # Image is 1200x1600, PDF page is 600x800 (2x scale)
    raw = [
        ("தமிழ்", 0.97, (np.array([[100, 200], [260, 200], [260, 240], [100, 240]]), 1)),
        ("", 0.0, (np.array([[300, 200], [400, 200], [400, 240], [300, 240]]), 1)),
        ("நூல்", 0.95, ([[280, 200], [420, 200], [420, 240], [280, 240]], 1)),
    ]
    words = parse_ocr_details(raw, page_width=600.0, page_height=800.0, img_width=1200, img_height=1600)
    assert len(words) == 2
    assert words[0].text == "தமிழ்"
    assert words[0].x1 == 50.0 and words[0].y1 == 100.0
    assert words[0].x2 == 130.0 and words[0].y2 == 120.0
    assert words[1].text == "நூல்"


def test_words_to_blocks_splits_paragraphs_and_columns():
    # Two-column layout: left column (x: 40..240) and right column (x: 340..540)
    raw = [
        # Row 1 across both columns (same line_num=1 from CRAFT y-sorting)
        ("இடது1", 0.95, ([[40, 100], [150, 100], [150, 120], [40, 120]], 1)),
        ("பத்தி", 0.95, ([[160, 100], [240, 100], [240, 120], [160, 120]], 1)),
        ("வலது1", 0.95, ([[340, 100], [440, 100], [440, 120], [340, 120]], 1)),
        ("பத்தி", 0.95, ([[450, 100], [540, 100], [540, 120], [450, 120]], 1)),
        # Row 2 across both columns
        ("இடது2", 0.95, ([[40, 126], [150, 126], [150, 146], [40, 146]], 2)),
        ("வரி", 0.95, ([[160, 126], [230, 126], [230, 146], [160, 146]], 2)),
        ("வலது2", 0.95, ([[340, 126], [440, 126], [440, 146], [340, 146]], 2)),
        ("வரி", 0.95, ([[450, 126], [530, 126], [530, 146], [450, 146]], 2)),
    ]
    words = parse_ocr_details(raw, page_width=600.0, page_height=800.0, img_width=600, img_height=800)
    blocks = words_to_blocks(words, page_width=600.0, page_height=800.0)

    assert len(blocks) == 2
    assert all(b.source == ExtractionMode.OCR for b in blocks)
    assert "இடது1" in blocks[0].text and "இடது2" in blocks[0].text
    assert "வலது1" in blocks[1].text and "வலது2" in blocks[1].text


def test_has_words_inside_distinguishes_scan_from_illustration():
    scan_bg = PageImage(data=b"x", ext="png", x1=0, y1=0, x2=600, y2=800)
    figure_only = PageImage(data=b"x", ext="png", x1=100, y1=400, x2=500, y2=700)
    words = [OcrWord(text="தமிழ்", confidence=0.95, x1=60, y1=100, x2=140, y2=120, line_num=1)]

    assert _has_words_inside(scan_bg, words) is True
    assert _has_words_inside(figure_only, words) is False
