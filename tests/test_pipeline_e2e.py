"""End-to-end pipeline tests covering direct Unicode PDFs, TSCII, and dual-mode PaddleOCR."""

import json
from pathlib import Path
from typing import Any
import zipfile

from lxml import etree
from PIL import Image
import pytest
import pymupdf

from noolforge.cli import convert_pdf_to_epub, main
from noolforge.models import CoverMode, ExtractionMode, OcrMode, OcrPolicy
from noolforge.ocr_engine import OcrConfig, PaddleOcrEngine
from noolforge.styles import resolve_font_files


class _NeverRunOcrEngine(PaddleOcrEngine):
    def process_page(self, *args, **kwargs):  # type: ignore[override]
        raise AssertionError("OCR engine should never be invoked on extractable Unicode PDFs")

    def process_pages(self, *args, **kwargs):  # type: ignore[override]
        raise AssertionError("OCR engine should never be invoked on extractable Unicode PDFs")


class _StubLocalPaddleModel:
    def __init__(self) -> None:
        self.calls = 0

    def predict(self, _image_path: str) -> list[dict[str, Any]]:
        self.calls += 1
        return [
            {
                "res": {
                    "rec_texts": [
                        "அத்தியாயம் 1",
                        "இது ஸ்கேன் செய்யப்",
                        "பட்ட பக்கம்.",
                    ],
                    "rec_scores": [0.97, 0.94, 0.95],
                    "dt_polys": [
                        [[80, 60], [305, 60], [305, 100], [80, 100]],
                        [[60, 150], [350, 150], [350, 178], [60, 178]],
                        [[60, 185], [240, 185], [240, 213], [60, 213]],
                    ],
                }
            }
        ]


def _tamil_font_path() -> Path:
    for f in resolve_font_files():
        if "NotoSerifTamil-Regular" in f.name:
            return f
    raise RuntimeError("Bundled NotoSerifTamil-Regular.ttf not found")


def test_e2e_unicode_pdf_skips_ocr(tmp_path: Path):
    font_path = _tamil_font_path()
    pdf_path = tmp_path / "unicode_book.pdf"

    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p1.insert_textbox(pymupdf.Rect(140, 60, 460, 110), "1. தமிழ் கதை", fontname="NotoTamil", fontsize=20)
    p1.insert_textbox(
        pymupdf.Rect(60, 130, 530, 400),
        "அவர் விரைவாகக் குறிப்\nபிட்டிருந்தார். தமிழ் நூல் மிக அழகாக உள்ளது.",
        fontname="NotoTamil",
        fontsize=12,
    )
    doc.set_metadata({"title": "தமிழ் கதைகள்", "author": "சோதனை ஆசிரியர்"})
    doc.set_toc([[1, "1. தமிழ் கதை", 1]])
    doc.save(str(pdf_path))
    doc.close()

    out_epub = tmp_path / "unicode_book.epub"
    res = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        ocr_policy=OcrPolicy.AUTO,
        build_dir=tmp_path / "build",
        ocr_engine=_NeverRunOcrEngine(),
    )

    assert res.direct_pages == 1
    assert res.ocr_pages == 0
    assert out_epub.is_file()

    with zipfile.ZipFile(out_epub, "r") as zf:
        ch_text = zf.read("OEBPS/xhtml/ch_001.xhtml").decode("utf-8")
        assert "குறிப்பிட்டிருந்தார்" in ch_text
        assert "1. தமிழ் கதை" in ch_text


def test_e2e_hybrid_pdf_routes_only_scanned_page_to_ocr_and_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("AISTUDIO_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("BAIDU_AISTUDIO_TOKEN", raising=False)
    monkeypatch.delenv("PADDLEOCR_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("OPENPARSER_API_KEY", raising=False)

    font_path = _tamil_font_path()

    # Render a scanned PNG for page 1
    tmp_doc = pymupdf.open()
    sp = tmp_doc.new_page(width=400, height=550)
    sp.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    sp.insert_textbox(pymupdf.Rect(50, 50, 350, 200), "அத்தியாயம் 1", fontname="NotoTamil", fontsize=18)
    scan_png = tmp_path / "p1_scan.png"
    sp.get_pixmap(dpi=150, alpha=False).save(str(scan_png))
    tmp_doc.close()

    pdf_path = tmp_path / "hybrid_book.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=550)
    p1.insert_image(p1.rect, filename=str(scan_png))

    p2 = doc.new_page(width=400, height=550)
    p2.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p2.insert_textbox(
        pymupdf.Rect(50, 80, 350, 300),
        "இரண்டாவது பக்கம் நேரடியாக PDF-இல் இருந்து எடுக்கப்பட்டது.",
        fontname="NotoTamil",
        fontsize=12,
    )
    doc.save(str(pdf_path))
    doc.close()

    stub_model = _StubLocalPaddleModel()
    engine = PaddleOcrEngine(
        config=OcrConfig(mode=OcrMode.LOCAL, dpi=150, use_cache=True),
        cache_dir=tmp_path / "build" / "hybrid_book" / "ocr_cache",
    )
    engine._local_ocr = stub_model  # inject stub without downloading HF weights

    out_epub = tmp_path / "hybrid.epub"
    res = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        title="கலப்பு நூல்",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build",
        ocr_engine=engine,
    )

    assert res.page_modes[0][1] == ExtractionMode.OCR
    assert res.page_modes[1][1] == ExtractionMode.DIRECT
    assert res.ocr_pages == 1
    assert res.direct_pages == 1
    assert stub_model.calls == 1
    assert "local" in res.ocr_backend

    with zipfile.ZipFile(out_epub, "r") as zf:
        ch_text = zf.read("OEBPS/xhtml/ch_001.xhtml").decode("utf-8")
        assert "செய்யப்பட்ட" in ch_text
        assert "நேரடியாக PDF-இல்" in ch_text

    # Second run reuses v2 OCR disk cache without calling model again
    res2 = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        title="கலப்பு நூல்",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build",
        ocr_engine=engine,
    )
    assert res2.ocr_pages == 1
    assert stub_model.calls == 1


def test_e2e_api_mode_chunks_ocr_pages_and_skips_direct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("AISTUDIO_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("BAIDU_AISTUDIO_TOKEN", raising=False)
    monkeypatch.delenv("PADDLEOCR_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("OPENPARSER_API_KEY", "op_e2e_tok")

    font_path = _tamil_font_path()
    tmp_doc = pymupdf.open()
    sp = tmp_doc.new_page(width=400, height=550)
    sp.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    sp.insert_textbox(pymupdf.Rect(50, 50, 350, 200), "ஸ்கேன் பக்கம்", fontname="NotoTamil", fontsize=16)
    scan_png = tmp_path / "scan_p.png"
    sp.get_pixmap(dpi=150, alpha=False).save(str(scan_png))
    tmp_doc.close()

    pdf_path = tmp_path / "mixed_api.pdf"
    doc = pymupdf.open()
    # Page 1: scanned image -> OCR
    p1 = doc.new_page(width=400, height=550)
    p1.insert_image(p1.rect, filename=str(scan_png))
    # Page 2: direct Unicode -> DIRECT (must NOT go to API)
    p2 = doc.new_page(width=400, height=550)
    p2.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p2.insert_textbox(pymupdf.Rect(40, 80, 360, 250), "நேரடி பக்கம் இரண்டு.", fontname="NotoTamil", fontsize=12)
    # Page 3: scanned image -> OCR
    p3 = doc.new_page(width=400, height=550)
    p3.insert_image(p3.rect, filename=str(scan_png))
    # Page 4: legacy Bamini-like ASCII text -> OCR (uploaded as rasterized image-PDF, not raw text)
    p4 = doc.new_page(width=400, height=550)
    p4.insert_textbox(
        pymupdf.Rect(40, 80, 360, 250),
        "jkpo; ehL nghUs; mwpT nkhop gz;ghL gjtp ntsp jkpoh; kdk; " * 2,
        fontsize=12,
    )
    doc.save(str(pdf_path))
    doc.close()

    uploaded_files: list[tuple[str, int]] = []

    class _Resp:
        def __init__(self, payload: dict[str, Any]) -> None:
            self.status_code = 200
            self._payload = payload
            self.text = json.dumps(payload, ensure_ascii=False)
            self.content = self.text.encode("utf-8")
            self.headers: dict[str, str] = {}

        def json(self) -> dict[str, Any]:
            return self._payload

    class _MockSession:
        def post(self, url: str, **kwargs: Any) -> _Resp:
            assert url == "https://api.openparser.dev/parse"
            fname, fh, mime = kwargs["files"]["file"]
            raw_bytes = fh.read()
            if mime == "application/pdf":
                with pymupdf.open(stream=raw_bytes, filetype="pdf") as up_doc:
                    n_pg = len(up_doc)
                    # Rasterized image-PDF chunk must have zero embedded legacy text
                    assert all(not p.get_text("text").strip() for p in up_doc)
                uploaded_files.append((fname, n_pg))
                return _Resp(
                    {
                        "output_format": "openparser@1",
                        "pages": [
                            {"number": 1, "width": 400, "height": 550, "unit": "point"},
                            {"number": 2, "width": 400, "height": 550, "unit": "point"},
                        ],
                        "elements": [
                            {
                                "id": "p1",
                                "kind": "text",
                                "role": "heading",
                                "text": "அத்தியாயம் 1",
                                "locations": [{"page_number": 1, "bbox": {"left": 80, "top": 60, "right": 320, "bottom": 100}}],
                                "confidence": {"score": 0.98},
                            },
                            {
                                "id": "p2",
                                "kind": "text",
                                "role": "paragraph",
                                "text": "மூன்றாவது பக்கம்.",
                                "locations": [{"page_number": 2, "bbox": {"left": 40, "top": 80, "right": 350, "bottom": 120}}],
                                "confidence": {"score": 0.97},
                            },
                        ],
                    }
                )
            uploaded_files.append((fname, 1))
            return _Resp(
                {
                    "output_format": "openparser@1",
                    "pages": [{"number": 1, "width": 400, "height": 550, "unit": "point"}],
                    "elements": [
                        {
                            "id": "p4",
                            "kind": "text",
                            "role": "paragraph",
                            "text": "நான்காவது பக்கம் தமிழ்.",
                            "locations": [{"page_number": 1, "bbox": {"left": 40, "top": 80, "right": 350, "bottom": 120}}],
                            "confidence": {"score": 0.96},
                        }
                    ],
                }
            )

    engine = PaddleOcrEngine(
        config=OcrConfig(dpi=120, api_batch_size=2, use_cache=True),
        cache_dir=tmp_path / "build" / "mixed_api" / "ocr_cache",
        session=_MockSession(),  # type: ignore[arg-type]
    )
    out_epub = tmp_path / "mixed_api.epub"
    res = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        title="API சோதனை",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build",
        ocr_engine=engine,
    )

    assert res.direct_pages == 1
    assert res.ocr_pages == 3
    assert "api/openparser" in res.ocr_backend
    # 3 OCR pages batched with api_batch_size=2 -> chunk of 2 PDF pages + 1 PNG
    assert [n for _, n in uploaded_files] == [2, 1]

    with zipfile.ZipFile(out_epub, "r") as zf:
        ch_text = zf.read("OEBPS/xhtml/ch_001.xhtml").decode("utf-8")
        assert "நேரடி பக்கம் இரண்டு." in ch_text
        assert "மூன்றாவது பக்கம்." in ch_text
        assert "நான்காவது பக்கம் தமிழ்." in ch_text


def test_e2e_start_page_skips_cover_without_invoking_ocr(tmp_path: Path):
    font_path = _tamil_font_path()

    # Render a scanned book cover for page 1
    tmp_doc = pymupdf.open()
    cp = tmp_doc.new_page(width=400, height=550)
    cp.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    cp.insert_textbox(pymupdf.Rect(50, 80, 350, 220), "அட்டைப் படம்", fontname="NotoTamil", fontsize=22)
    cover_png = tmp_path / "cover_scan.png"
    cp.get_pixmap(dpi=150, alpha=False).save(str(cover_png))
    tmp_doc.close()

    pdf_path = tmp_path / "with_cover.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=550)
    p1.insert_image(p1.rect, filename=str(cover_png))

    p2 = doc.new_page(width=400, height=550)
    p2.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p2.insert_textbox(pymupdf.Rect(50, 80, 350, 300), "உரிமைப் பக்கம்", fontname="NotoTamil", fontsize=12)

    p3 = doc.new_page(width=400, height=550)
    p3.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p3.insert_textbox(
        pymupdf.Rect(50, 80, 350, 300),
        "முதல் கதை இங்கிருந்து தொடங்குகிறது.",
        fontname="NotoTamil",
        fontsize=12,
    )
    doc.save(str(pdf_path))
    doc.close()

    out_epub = tmp_path / "body_only.epub"
    res = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        start_page=3,
        title="கதைத் தொகுப்பு",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build",
        ocr_engine=_NeverRunOcrEngine(),
    )

    assert res.total_pages == 3
    assert res.blank_pages == 2
    assert res.direct_pages == 1
    assert res.ocr_pages == 0
    assert res.page_modes[0] == (1, ExtractionMode.BLANK, "before_start_page")
    assert res.page_modes[1] == (2, ExtractionMode.BLANK, "before_start_page")
    assert res.page_modes[2][1] == ExtractionMode.DIRECT

    with zipfile.ZipFile(out_epub, "r") as zf:
        ch_text = zf.read("OEBPS/xhtml/ch_001.xhtml").decode("utf-8")
        assert "முதல் கதை இங்கிருந்து தொடங்குகிறது." in ch_text
        assert "உரிமைப் பக்கம்" not in ch_text

    with pytest.raises(ValueError, match=">= 1"):
        convert_pdf_to_epub(pdf_path, out_epub, start_page=0, build_dir=tmp_path / "build")

    with pytest.raises(ValueError, match="exceeds total PDF pages"):
        convert_pdf_to_epub(pdf_path, out_epub, start_page=10, build_dir=tmp_path / "build")


def test_e2e_tscii_pdf_converts_without_ocr(tmp_path: Path):
    font_path = _tamil_font_path()
    pdf_path = tmp_path / "tscii_book.pdf"

    doc = pymupdf.open()
    # Page 1: Hybrid PDF-TSCII (like Jayakanthan / Pustaka TSCII PDFs)
    p1 = doc.new_page()
    p1.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p1.insert_textbox(pymupdf.Rect(140, 60, 460, 110), "nெரn\\ (1958)", fontname="NotoTamil", fontsize=20)
    p1.insert_textbox(
        pymupdf.Rect(60, 130, 530, 400),
        "ெஜயகாUதV ெதாeW{ ைம பSணMe. அUத அOjMfடX நUதவனX.",
        fontname="NotoTamil",
        fontsize=12,
    )
    # Page 2: Standard TSCII 1.7
    p2 = doc.new_page()
    p2.insert_textbox(
        pymupdf.Rect(60, 130, 530, 400),
        "¾¢ÕìÌÈû ¦¸¡ §¸¡ ¾¢ÕìÌÈû ¦¸¡ §¸¡ ¾¢ÕìÌÈû",
        fontsize=12,
    )
    doc.save(str(pdf_path))
    doc.close()

    out_epub = tmp_path / "tscii_book.epub"
    res = convert_pdf_to_epub(
        pdf_path,
        out_epub,
        title="TSCII சோதனை",
        authors="ஆசிரியர்",
        build_dir=tmp_path / "build",
        ocr_engine=_NeverRunOcrEngine(),
    )

    assert res.tscii_pages == 2
    assert res.ocr_pages == 0
    assert out_epub.is_file()

    with zipfile.ZipFile(out_epub, "r") as zf:
        ch1 = zf.read("OEBPS/xhtml/ch_001.xhtml").decode("utf-8")
        assert "டிரெடில் (1958)" in ch1
        assert "ஜெயகாந்தன்" in ch1
        assert "தொகுப்பு" in ch1
        assert "அச்சுக்கூடம்" in ch1
        assert "திருக்குறள் கொ கோ" in ch1
        assert not any(0x7F <= ord(c) <= 0x9F for c in ch1)


def _assert_epub_ocf_with_cover(epub_path: Path, expected_cover_entry: str) -> None:
    with zipfile.ZipFile(epub_path, "r") as zf:
        names = zf.namelist()
        assert names[0] == "mimetype"
        assert zf.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        for req in (
            "META-INF/container.xml",
            "OEBPS/content.opf",
            "OEBPS/nav.xhtml",
            "OEBPS/toc.ncx",
            "OEBPS/xhtml/cover.xhtml",
            expected_cover_entry,
        ):
            assert req in names
        for name in names:
            if name.endswith((".xml", ".opf", ".ncx", ".xhtml")):
                etree.fromstring(zf.read(name))
        opf = etree.fromstring(zf.read("OEBPS/content.opf"))
        ns = {"opf": "http://www.idpf.org/2007/opf"}
        assert opf.xpath("//opf:item[@properties='cover-image']", namespaces=ns)
        assert opf.xpath("//opf:meta[@name='cover' and @content='cover-image']", namespaces=ns)


def test_e2e_cover_mode_generate_and_pdf_ocf_compliance(tmp_path: Path):
    font_path = _tamil_font_path()
    cover_png = tmp_path / "p1_cover.png"
    Image.new("RGB", (500, 750), (35, 20, 48)).save(cover_png)

    pdf_path = tmp_path / "cover_modes.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page(width=400, height=600)
    p1.insert_image(p1.rect, filename=str(cover_png))
    p2 = doc.new_page(width=400, height=600)
    p2.insert_font(fontname="NotoTamil", fontfile=str(font_path))
    p2.insert_textbox(
        pymupdf.Rect(50, 80, 350, 400),
        "1. முதல் அத்தியாயம்\nதமிழ் புத்தகத்தின் முதல் பத்தி.",
        fontname="NotoTamil",
        fontsize=14,
    )
    doc.save(str(pdf_path))
    doc.close()

    # 1. --cover-mode pdf extracts cover image cleanly
    epub_pdf = tmp_path / "mode_pdf.epub"
    rc_pdf = main(
        [
            str(pdf_path),
            "-o",
            str(epub_pdf),
            "--start-page",
            "2",
            "--cover-mode",
            "pdf",
            "--title",
            "அட்டை சோதனை",
            "--authors",
            "ஆசிரியர்",
            "--build-dir",
            str(tmp_path / "build_pdf"),
        ]
    )
    assert rc_pdf == 0
    _assert_epub_ocf_with_cover(epub_pdf, "OEBPS/images/cover.png")

    # 2. --cover-mode generate forces procedural cover & exports standalone cover PNG
    epub_gen = tmp_path / "mode_gen.epub"
    exported_cover = tmp_path / "exported.png"
    res_gen = convert_pdf_to_epub(
        pdf_path,
        epub_gen,
        start_page=2,
        title="உருவாக்கிய அட்டை",
        authors="ஆசிரியர்",
        cover_mode=CoverMode.GENERATE,
        cover_preset="Antique Leather",
        cover_seed=21,
        export_cover=exported_cover,
        build_dir=tmp_path / "build_gen",
        ocr_engine=_NeverRunOcrEngine(),
    )
    assert res_gen.cover_source == "generated"
    assert res_gen.cover_seed == 21
    assert exported_cover.is_file()
    with Image.open(exported_cover) as im:
        assert im.size == (1600, 2560)
    _assert_epub_ocf_with_cover(epub_gen, "OEBPS/images/cover.png")

    # 3. --cover-mode none keeps typographic cover fallback
    epub_none = tmp_path / "mode_none.epub"
    res_none = convert_pdf_to_epub(
        pdf_path,
        epub_none,
        start_page=2,
        title="எழுத்து அட்டை",
        authors="ஆசிரியர்",
        cover_mode=CoverMode.NONE,
        build_dir=tmp_path / "build_none",
        ocr_engine=_NeverRunOcrEngine(),
    )
    assert res_none.cover_source == "none"
    with zipfile.ZipFile(epub_none, "r") as zf:
        assert "OEBPS/images/cover.png" not in zf.namelist()
        assert 'class="cover-page"' in zf.read("OEBPS/xhtml/cover.xhtml").decode("utf-8")
