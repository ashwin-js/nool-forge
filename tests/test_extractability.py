"""Tests for per-page PDF Tamil extractability classification."""

from pathlib import Path

import pymupdf

from noolforge.models import ExtractionMode, OcrPolicy
from noolforge.pdf_ingest import classify_page_extractability
from noolforge.styles import resolve_font_files


def _tamil_font_path() -> Path:
    fonts = resolve_font_files()
    for f in fonts:
        if "NotoSerifTamil-Regular" in f.name:
            return f
    raise RuntimeError("Bundled NotoSerifTamil-Regular.ttf not found")


def test_classify_clean_unicode_tamil_and_english_direct():
    font_path = _tamil_font_path()
    doc = pymupdf.open()

    # Page 1: Clean Unicode Tamil
    p1 = doc.new_page()
    p1.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p1.insert_textbox(
        pymupdf.Rect(50, 50, 540, 400),
        "தமிழ் இலக்கியம் மிகப் பழமையானதும் வளமானதும் ஆகும். " * 4,
        fontname="NotoTamil",
        fontsize=14,
    )
    mode1, _ = classify_page_extractability(p1, OcrPolicy.AUTO)
    assert mode1 == ExtractionMode.DIRECT

    # Page 2: Clean English preface + valid Tamil-English hybrid words (must not false-trigger OCR)
    p2 = doc.new_page()
    p2.insert_font(fontname="Noto-Tamil", fontfile=str(font_path))
    p2.insert_textbox(
        pymupdf.Rect(50, 50, 540, 400),
        "This translated edition preserves the original Tamil structure. installபண்ண Trainக்கு செல்லவும். " * 2,
        fontname="Noto-Tamil",
        fontsize=12,
    )
    mode2, _ = classify_page_extractability(p2, OcrPolicy.AUTO)
    assert mode2 == ExtractionMode.DIRECT

    # Page 3: Blank page
    p3 = doc.new_page()
    mode3, _ = classify_page_extractability(p3, OcrPolicy.AUTO)
    assert mode3 == ExtractionMode.BLANK


def test_classify_scanned_and_legacy_encoded_pages_require_ocr(tmp_path: Path):
    font_path = _tamil_font_path()

    # Create rasterized image of Tamil text to embed as scanned page
    src = pymupdf.open()
    sp = src.new_page(width=400, height=600)
    sp.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    sp.insert_textbox(
        pymupdf.Rect(30, 40, 370, 500),
        "அத்தியாயம் 1\nதமிழ் புத்தகம் படிக்க மிகவும் இனிமையானது.",
        fontname="NotoTamil",
        fontsize=16,
    )
    scan_png = tmp_path / "scan.png"
    sp.get_pixmap(dpi=150, alpha=False).save(str(scan_png))
    src.close()

    doc = pymupdf.open()

    # Page 1: Pure image scan (no text layer)
    p_scan = doc.new_page(width=400, height=600)
    p_scan.insert_image(p_scan.rect, filename=str(scan_png))
    m_scan, r_scan = classify_page_extractability(p_scan, OcrPolicy.AUTO)
    assert m_scan == ExtractionMode.OCR
    assert "no_extractable_text" in r_scan

    # Page 2: Scan image + sparse scanner watermark overlay
    p_wm = doc.new_page(width=400, height=600)
    p_wm.insert_image(p_wm.rect, filename=str(scan_png))
    p_wm.insert_text((40, 580), "Digitized by Archive", fontsize=8)
    m_wm, r_wm = classify_page_extractability(p_wm, OcrPolicy.AUTO)
    assert m_wm == ExtractionMode.OCR
    assert "scanned_image" in r_wm

    # Page 3: Corrupted Unicode / PUA / CID references
    p_pua = doc.new_page()
    p_pua.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p_pua.insert_textbox(
        pymupdf.Rect(50, 50, 500, 300),
        "(cid:12) (cid:45) \ufffd\ue001\ue002 corrupted glyphs (cid:99) \ufffd\ue003\ufffd\ue004 " * 4,
        fontname="NotoTamil",
        fontsize=12,
    )
    m_pua, r_pua = classify_page_extractability(p_pua, OcrPolicy.AUTO)
    assert m_pua == ExtractionMode.OCR
    assert "corrupted" in r_pua

    # Page 4: Legacy Bamini-like ASCII encoding (mid-word semicolons & vowelless tokens)
    p_legacy = doc.new_page()
    p_legacy.insert_textbox(
        pymupdf.Rect(50, 50, 500, 300),
        "jkpo; ehL nghUs; mwpT nkhop gz;ghL gjtp ntsp jkpoh; kdk; " * 3,
        fontsize=12,
    )
    m_legacy, _ = classify_page_extractability(p_legacy, OcrPolicy.AUTO)
    assert m_legacy == ExtractionMode.OCR

    # Page 5: Hybrid PDF-TSCII visual-order + Mei/Ukaram glyphs -> TSCII
    p_tscii = doc.new_page()
    p_tscii.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p_tscii.insert_textbox(
        pymupdf.Rect(50, 50, 500, 300),
        "ெஜயகாUதV ெதாeW{ ைம ெசா\\ேற நUதவனTத " * 3,
        fontname="NotoTamil",
        fontsize=12,
    )
    m_tscii, r_tscii = classify_page_extractability(p_tscii, OcrPolicy.AUTO)
    assert m_tscii == ExtractionMode.TSCII
    assert r_tscii == "hybrid_pdf_tscii"

    # Page 6: Standard TSCII 1.7 encoded page -> TSCII
    p_std_tscii = doc.new_page()
    p_std_tscii.insert_textbox(
        pymupdf.Rect(50, 50, 500, 300),
        "¾¢ÕìÌÈû ¦¸¡ §¸¡ ¦¸ª ¾¢ÕìÌÈû ¦¸¡ §¸¡ " * 3,
        fontsize=12,
    )
    m_std, r_std = classify_page_extractability(p_std_tscii, OcrPolicy.AUTO)
    assert m_std == ExtractionMode.TSCII
    assert r_std == "standard_tscii"

    # Policy overrides (re-fetch live page handles after new_page calls)
    assert classify_page_extractability(doc[0], OcrPolicy.NEVER)[0] == ExtractionMode.DIRECT
    assert classify_page_extractability(doc[3], OcrPolicy.ALWAYS)[0] == ExtractionMode.OCR
