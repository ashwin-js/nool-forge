"""Tests for PDF cover extraction, rasterization, TTY fallback, and EPUB 3 cover embedding."""

import io
from pathlib import Path
import sys
import zipfile

from lxml import etree
from PIL import Image
import pymupdf

from noolforge.cli import convert_pdf_to_epub
from noolforge.models import CoverMode, OcrPolicy
from noolforge.pdf_ingest import extract_pdf_cover_image
from noolforge.styles import resolve_font_files


class _FakeTtyStdin(io.StringIO):
    def isatty(self) -> bool:
        return True


def _tamil_font_path() -> Path:
    for f in resolve_font_files():
        if "NotoSerifTamil-Regular" in f.name:
            return f
    raise RuntimeError("Bundled NotoSerifTamil-Regular.ttf not found")


def _make_cover_jpg(path: Path, color: tuple[int, int, int] = (120, 40, 45)) -> bytes:
    im = Image.new("RGB", (400, 640), color)
    im.save(path, format="JPEG", quality=92)
    return path.read_bytes()


def test_extract_cover_page1_with_start_page_skipping_front_matter(tmp_path: Path):
    font_path = _tamil_font_path()
    cover_jpg = tmp_path / "src_cover.jpg"
    _make_cover_jpg(cover_jpg)

    pdf_path = tmp_path / "book_with_cover.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=640)
    p1.insert_image(p1.rect, filename=str(cover_jpg))
    p1.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p1.insert_text((30, 590), "அட்டைப் பக்க உரை", fontname="NotoTamil", fontsize=10)

    p2 = doc.new_page(width=400, height=640)
    p2.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p2.insert_textbox(
        pymupdf.Rect(40, 80, 360, 400),
        "1. முதல் அத்தியாயம்\nஇது புத்தகத்தின் முதல் பக்கம்.",
        fontname="NotoTamil",
        fontsize=14,
    )
    doc.save(str(pdf_path))
    doc.close()

    out_epub = tmp_path / "out.epub"
    res = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        start_page=2,
        title="சோதனை நூல்",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build",
    )

    assert res.cover_source == "pdf"
    with zipfile.ZipFile(out_epub, "r") as zf:
        names = set(zf.namelist())
        assert "OEBPS/images/cover.jpg" in names
        opf_root = etree.fromstring(zf.read("OEBPS/content.opf"))
        opf_ns = {"opf": "http://www.idpf.org/2007/opf"}
        cover_item = opf_root.xpath("//opf:item[@id='cover-image']", namespaces=opf_ns)
        assert len(cover_item) == 1
        assert cover_item[0].get("properties") == "cover-image"
        assert cover_item[0].get("href") == "images/cover.jpg"
        assert cover_item[0].get("media-type") == "image/jpeg"
        meta_cover = opf_root.xpath("//opf:meta[@name='cover']", namespaces=opf_ns)
        assert len(meta_cover) == 1
        assert meta_cover[0].get("content") == "cover-image"

        cover_xhtml = zf.read("OEBPS/xhtml/cover.xhtml").decode("utf-8")
        assert "../images/cover.jpg" in cover_xhtml
        ch1 = zf.read("OEBPS/xhtml/ch_001.xhtml").decode("utf-8")
        assert "அட்டைப் பக்க உரை" not in ch1
        assert "இது புத்தகத்தின் முதல் பக்கம்." in ch1


def test_explicit_cover_page_rasterizes_vector_art(tmp_path: Path):
    font_path = _tamil_font_path()
    pdf_path = tmp_path / "vector_cover.pdf"

    doc = pymupdf.open()
    p1 = doc.new_page(width=420, height=620)
    p1.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p1.insert_textbox(
        pymupdf.Rect(40, 80, 380, 400),
        "முன்னுரை: இது தமிழ் புத்தகத்தின் முதல் உரைப் பக்கம் ஆகும்.",
        fontname="NotoTamil",
        fontsize=14,
    )

    p2 = doc.new_page(width=420, height=620)
    p2.draw_rect(pymupdf.Rect(20, 20, 400, 600), color=(0.75, 0.58, 0.2), fill=(0.15, 0.25, 0.18), width=4)
    p2.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p2.insert_textbox(
        pymupdf.Rect(60, 220, 360, 340),
        "நூல் தலைப்பு — வெக்டர் அட்டைப் பக்கம்",
        fontname="NotoTamil",
        fontsize=22,
    )
    doc.save(str(pdf_path))
    doc.close()

    with pymupdf.open(pdf_path) as check_doc:
        assert extract_pdf_cover_image(check_doc, page_num=1, allow_rasterize=False) is None

    out_epub = tmp_path / "vector_out.epub"
    res = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        cover_page=2,
        ocr_policy=OcrPolicy.NEVER,
        title="வெக்டர் அட்டை",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build",
    )

    assert res.cover_source == "pdf"
    with zipfile.ZipFile(out_epub, "r") as zf:
        assert "OEBPS/images/cover.png" in zf.namelist()
        with Image.open(io.BytesIO(zf.read("OEBPS/images/cover.png"))) as im:
            assert im.width >= 1400
            assert im.height > im.width


def test_non_tty_fallback_generates_1600x2560_cover(tmp_path: Path):
    font_path = _tamil_font_path()
    pdf_path = tmp_path / "plain_text.pdf"

    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p1.insert_textbox(pymupdf.Rect(50, 80, 500, 300), "உரை மட்டுமே உள்ள பக்கம்.", fontname="NotoTamil", fontsize=14)
    doc.save(str(pdf_path))
    doc.close()

    out_epub = tmp_path / "auto_gen.epub"
    res = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        cover_mode=CoverMode.AUTO,
        cover_preset="Minimal Vintage",
        cover_seed=11,
        title="தானியங்கி அட்டை",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build",
    )

    assert res.cover_source == "generated"
    assert res.cover_seed == 11
    with zipfile.ZipFile(out_epub, "r") as zf:
        cover_bytes = zf.read("OEBPS/images/cover.png")
        with Image.open(io.BytesIO(cover_bytes)) as im:
            assert im.size == (1600, 2560)


def test_tty_interactive_prompt_extracts_page_or_generates(tmp_path: Path, monkeypatch):
    font_path = _tamil_font_path()
    cover_jpg = tmp_path / "p2_art.jpg"
    _make_cover_jpg(cover_jpg, color=(20, 60, 100))

    pdf_path = tmp_path / "tty_book.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=600)
    p1.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p1.insert_textbox(
        pymupdf.Rect(40, 80, 360, 300),
        "முதல் பக்கம் உரை: இது சோதனைப் புத்தகத்தின் உரைப் பக்கம்.",
        fontname="NotoTamil",
        fontsize=14,
    )
    p2 = doc.new_page(width=400, height=600)
    p2.insert_image(p2.rect, filename=str(cover_jpg))
    doc.save(str(pdf_path))
    doc.close()

    # Case 1: User enters "2"
    monkeypatch.setattr(sys, "stdin", _FakeTtyStdin("2\n"))
    out1 = tmp_path / "tty_page2.epub"
    res1 = convert_pdf_to_epub(
        pdf_path,
        out1,
        cover_mode=CoverMode.AUTO,
        ocr_policy=OcrPolicy.NEVER,
        title="TTY சோதனை",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build1",
    )
    assert res1.cover_source == "pdf"
    with zipfile.ZipFile(out1, "r") as zf:
        assert "OEBPS/images/cover.jpg" in zf.namelist()

    # Case 2: User presses Enter -> generates procedural cover
    monkeypatch.setattr(sys, "stdin", _FakeTtyStdin("\n"))
    out2 = tmp_path / "tty_gen.epub"
    res2 = convert_pdf_to_epub(
        pdf_path,
        out2,
        cover_mode=CoverMode.AUTO,
        ocr_policy=OcrPolicy.NEVER,
        cover_preset="Victorian Classic",
        cover_seed=55,
        title="TTY உருவாக்கம்",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build2",
    )
    assert res2.cover_source == "generated"
    assert res2.cover_seed == 55
    with zipfile.ZipFile(out2, "r") as zf:
        with Image.open(io.BytesIO(zf.read("OEBPS/images/cover.png"))) as im:
            assert im.size == (1600, 2560)
