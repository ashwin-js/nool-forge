"""Unit tests for dual-mode PaddleOCR engine, provider resolution, parsing, and caching."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf
import pytest

from noolforge.models import ExtractionMode, OcrMode, OcrProvider, PageBlock, PageImage, PageLine
from noolforge.ocr_engine import (
    OCR_CACHE_VERSION,
    OcrConfig,
    OcrSegment,
    PaddleOcrEngine,
    _has_blocks_inside,
    parse_baidu_jsonl_pages,
    parse_openparser_payload,
    parse_paddle_ocr_result,
    resolve_ocr_backend,
    segments_to_blocks,
)


class _FakeResultWrapper:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.json = {"res": payload}


class _FakeHttpResponse:
    def __init__(
        self,
        status_code: int = 200,
        json_data: dict[str, Any] | None = None,
        text: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._json = json_data
        self.text = text or (json.dumps(json_data) if json_data is not None else "")
        self.content = self.text.encode("utf-8")
        self.headers = headers or {}

    def json(self) -> dict[str, Any]:
        assert self._json is not None
        return self._json


class _FakeSession:
    def __init__(
        self,
        post_handler: Any,
        get_handler: Any,
    ) -> None:
        self._post_handler = post_handler
        self._get_handler = get_handler
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.gets: list[str] = []

    def post(self, url: str, **kwargs: Any) -> _FakeHttpResponse:
        self.posts.append((url, kwargs))
        return self._post_handler(url, **kwargs)

    def get(self, url: str, **kwargs: Any) -> _FakeHttpResponse:
        self.gets.append(url)
        return self._get_handler(url, **kwargs)


def test_resolve_ocr_backend_defaults_and_env_precedence():
    # Default with no env tokens -> local PP-OCRv5
    res = resolve_ocr_backend(OcrConfig(), environ={})
    assert res.backend == "local"
    assert res.model == "PP-OCRv5_mobile_det+ta_PP-OCRv5_mobile_rec"

    # OpenParser token only -> openparser
    res_op = resolve_ocr_backend(OcrConfig(), environ={"OPENPARSER_API_KEY": "op_123"})
    assert res_op.backend == "openparser"
    assert res_op.model == "paddleocr-vl-1.6"
    assert res_op.token == "op_123"

    # Baidu token aliases -> baidu
    for var in ("AISTUDIO_ACCESS_TOKEN", "BAIDU_AISTUDIO_TOKEN", "PADDLEOCR_ACCESS_TOKEN"):
        res_bd = resolve_ocr_backend(OcrConfig(), environ={var: "bd_tok"})
        assert res_bd.backend == "baidu"
        assert res_bd.model == "PaddleOCR-VL-1.6"
        assert res_bd.token_env == var

    # Both set -> Baidu wins by default
    both_env = {"AISTUDIO_ACCESS_TOKEN": "bd_tok", "OPENPARSER_API_KEY": "op_tok"}
    assert resolve_ocr_backend(OcrConfig(), environ=both_env).backend == "baidu"

    # Explicit overrides
    assert resolve_ocr_backend(OcrConfig(mode=OcrMode.LOCAL), environ=both_env).backend == "local"
    assert resolve_ocr_backend(OcrConfig(provider=OcrProvider.OPENPARSER), environ=both_env).backend == "openparser"

    # Missing required token errors
    with pytest.raises(RuntimeError, match="no API token"):
        resolve_ocr_backend(OcrConfig(mode=OcrMode.API), environ={})
    with pytest.raises(RuntimeError, match="OPENPARSER_API_KEY"):
        resolve_ocr_backend(OcrConfig(provider=OcrProvider.OPENPARSER), environ={"AISTUDIO_ACCESS_TOKEN": "bd"})
    with pytest.raises(RuntimeError, match="AISTUDIO_ACCESS_TOKEN"):
        resolve_ocr_backend(OcrConfig(provider=OcrProvider.BAIDU), environ={"OPENPARSER_API_KEY": "op"})


def test_parse_paddle_ocr_result_scales_and_filters_scores():
    # Image is 1200x1600, PDF page is 600x800 (2x scale)
    wrapped = _FakeResultWrapper(
        {
            "rec_texts": ["தமிழ்", "noise", "நூல்"],
            "rec_scores": [0.97, 0.20, 0.94],
            "dt_polys": [
                np.array([[100, 200], [260, 200], [260, 240], [100, 240]]),
                np.array([[300, 200], [360, 200], [360, 240], [300, 240]]),
                [[280, 200], [420, 200], [420, 240], [280, 240]],
            ],
        }
    )
    segs = parse_paddle_ocr_result(
        wrapped,
        page_width=600.0,
        page_height=800.0,
        img_width=1200,
        img_height=1600,
        score_thres=0.35,
    )
    assert len(segs) == 2
    assert segs[0].text == "தமிழ்"
    assert segs[0].x1 == 50.0 and segs[0].y1 == 100.0
    assert segs[0].x2 == 130.0 and segs[0].y2 == 120.0
    assert segs[1].text == "நூல்"

    # Also supports rec_boxes [x1, y1, x2, y2] fallback
    dict_payload = {
        "rec_texts": ["கதை"],
        "rec_scores": [0.95],
        "rec_boxes": [[100, 200, 300, 240]],
    }
    segs2 = parse_paddle_ocr_result(dict_payload, 600.0, 800.0, 1200, 1600, score_thres=0.35)
    assert len(segs2) == 1
    assert segs2[0].x1 == 50.0 and segs2[0].x2 == 150.0

    # Prefer rec_polys over unfiltered dt_polys when both are present
    filtered_payload = {
        "rec_texts": ["இரண்டாம்"],
        "rec_scores": [0.96],
        "dt_polys": [
            [[10, 10], [80, 10], [80, 30], [10, 30]],
            [[200, 300], [400, 300], [400, 340], [200, 340]],
        ],
        "rec_polys": [
            [[200, 300], [400, 300], [400, 340], [200, 340]],
        ],
    }
    segs3 = parse_paddle_ocr_result(filtered_payload, 600.0, 800.0, 1200, 1600, score_thres=0.35)
    assert len(segs3) == 1
    assert segs3[0].x1 == 100.0 and segs3[0].y1 == 150.0


def test_segments_to_blocks_splits_paragraphs_and_columns():
    # Two-column layout: left column (x: 40..240) and right column (x: 340..540)
    segs = [
        OcrSegment("இடது1", 0.95, 40, 100, 150, 120),
        OcrSegment("பத்தி", 0.95, 160, 100, 240, 120),
        OcrSegment("வலது1", 0.95, 340, 100, 440, 120),
        OcrSegment("பத்தி", 0.95, 450, 100, 540, 120),
        OcrSegment("இடது2", 0.95, 40, 126, 150, 146),
        OcrSegment("வரி", 0.95, 160, 126, 230, 146),
        OcrSegment("வலது2", 0.95, 340, 126, 440, 146),
        OcrSegment("வரி", 0.95, 450, 126, 530, 146),
    ]
    blocks = segments_to_blocks(segs, page_width=600.0, page_height=800.0)

    assert len(blocks) == 2
    assert all(b.source == ExtractionMode.OCR for b in blocks)
    assert "இடது1 பத்தி" in blocks[0].text and "இடது2 வரி" in blocks[0].text
    assert "வலது1 பத்தி" in blocks[1].text and "வலது2 வரி" in blocks[1].text


def test_parse_baidu_jsonl_pages_layout_and_ocr_results():
    jsonl = "\n".join(
        [
            json.dumps(
                {
                    "result": {
                        "dataInfo": {"pages": [{"width": 1200, "height": 1600}]},
                        "layoutParsingResults": [
                            {
                                "prunedResult": {
                                    "parsing_res_list": [
                                        {
                                            "block_label": "doc_title",
                                            "block_bbox": [200, 100, 1000, 180],
                                            "block_content": "# அத்தியாயம் 1",
                                        },
                                        {
                                            "block_label": "image",
                                            "block_bbox": [200, 200, 1000, 600],
                                            "block_content": "",
                                        },
                                        {
                                            "block_label": "text",
                                            "block_bbox": [120, 640, 1080, 760],
                                            "block_content": "முதல் வரி\nஇரண்டாம் வரி",
                                        },
                                    ]
                                }
                            }
                        ],
                    }
                },
                ensure_ascii=False,
            ),
            json.dumps(
                {
                    "result": {
                        "ocrResults": [
                            {
                                "prunedResult": {
                                    "width": 1200,
                                    "height": 1600,
                                    "rec_texts": ["இரண்டாவது பக்கம்"],
                                    "rec_scores": [0.98],
                                    "dt_polys": [[[120, 160], [600, 160], [600, 210], [120, 210]]],
                                }
                            }
                        ]
                    }
                },
                ensure_ascii=False,
            ),
        ]
    )

    pages = parse_baidu_jsonl_pages(jsonl, [(600.0, 800.0, 1200, 1600), (600.0, 800.0, 1200, 1600)])
    assert len(pages) == 2

    p1_blocks = pages[0]
    assert len(p1_blocks) == 2
    assert p1_blocks[0].is_bold is True
    assert p1_blocks[0].text == "அத்தியாயம் 1"
    assert p1_blocks[0].x1 == 100.0 and p1_blocks[0].y1 == 50.0
    assert p1_blocks[1].lines[0].text == "முதல் வரி"
    assert p1_blocks[1].lines[1].text == "இரண்டாம் வரி"

    p2_blocks = pages[1]
    assert len(p2_blocks) == 1
    assert p2_blocks[0].text == "இரண்டாவது பக்கம்"


def test_parse_openparser_payload_with_reading_order():
    payload = {
        "output_format": "openparser@1",
        "pages": [
            {
                "number": 1,
                "width": 1200,
                "height": 1600,
                "unit": "pixel",
                "reading_order": ["el_title", "el_body"],
            }
        ],
        "elements": [
            {
                "id": "el_body",
                "kind": "text",
                "role": "paragraph",
                "text": "இது தமிழ் கதை.",
                "locations": [
                    {"page_number": 1, "bbox": {"left": 120, "top": 240, "right": 900, "bottom": 320}}
                ],
                "confidence": {"score": 0.96},
            },
            {
                "id": "el_title",
                "kind": "text",
                "role": "heading",
                "text": "தலைப்பு",
                "locations": [
                    {"page_number": 1, "bbox": {"left": 300, "top": 100, "right": 900, "bottom": 160}}
                ],
                "confidence": {"score": 0.99},
            },
            {
                "id": "el_low",
                "kind": "text",
                "role": "paragraph",
                "text": "garbage",
                "locations": [
                    {"page_number": 1, "bbox": {"left": 120, "top": 400, "right": 300, "bottom": 430}}
                ],
                "confidence": {"score": 0.12},
            },
        ],
    }

    pages = parse_openparser_payload(payload, [(600.0, 800.0, 1200, 1600)], score_thres=0.35)
    assert len(pages) == 1
    blocks = pages[0]
    assert len(blocks) == 2
    assert blocks[0].text == "தலைப்பு"
    assert blocks[0].is_bold is True
    assert blocks[0].x1 == 150.0 and blocks[0].y1 == 50.0
    assert blocks[1].text == "இது தமிழ் கதை."


def _make_blank_pdf(tmp_path: Path, n_pages: int = 1) -> Path:
    pdf_path = tmp_path / "scan.pdf"
    doc = pymupdf.open()
    for _ in range(n_pages):
        doc.new_page(width=400, height=600)
    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


def test_baidu_api_submit_poll_download_and_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AISTUDIO_ACCESS_TOKEN", "baidu_secret_tok")
    monkeypatch.delenv("OPENPARSER_API_KEY", raising=False)

    poll_calls = 0

    def _post(url: str, **kwargs: Any) -> _FakeHttpResponse:
        assert kwargs["headers"]["Authorization"] == "bearer baidu_secret_tok"
        assert kwargs["data"]["model"] == "PaddleOCR-VL-1.6"
        return _FakeHttpResponse(200, {"code": 0, "data": {"jobId": "job-123"}})

    def _get(url: str, **kwargs: Any) -> _FakeHttpResponse:
        nonlocal poll_calls
        if url.endswith("/job-123"):
            poll_calls += 1
            if poll_calls == 1:
                return _FakeHttpResponse(200, {"code": 0, "data": {"state": "running"}})
            return _FakeHttpResponse(
                200,
                {
                    "code": 0,
                    "data": {
                        "state": "done",
                        "resultUrl": {"jsonUrl": "https://cdn.example/result.jsonl"},
                    },
                },
            )
        assert url == "https://cdn.example/result.jsonl"
        jsonl = json.dumps(
            {
                "result": {
                    "dataInfo": {"pages": [{"width": 400, "height": 600}]},
                    "layoutParsingResults": [
                        {
                            "prunedResult": {
                                "parsing_res_list": [
                                    {
                                        "block_label": "text",
                                        "block_bbox": [40, 80, 360, 140],
                                        "block_content": "தமிழ் பக்கம்",
                                    }
                                ]
                            }
                        }
                    ],
                }
            },
            ensure_ascii=False,
        )
        return _FakeHttpResponse(200, text=jsonl)

    session = _FakeSession(_post, _get)
    engine = PaddleOcrEngine(
        config=OcrConfig(api_poll_interval_s=0.0, use_cache=True),
        cache_dir=tmp_path / "cache",
        session=session,  # type: ignore[arg-type]
    )

    pdf_path = _make_blank_pdf(tmp_path)
    with pymupdf.open(pdf_path) as doc:
        page_data = engine.process_page(
            doc, doc[0], 1, pdf_fingerprint="abc123def456", scratch_dir=tmp_path / "scratch"
        )
        assert page_data.blocks[0].text == "தமிழ் பக்கம்"
        assert len(session.posts) == 1

        # Second call loads from v2 cache with zero network requests
        page_data2 = engine.process_page(
            doc, doc[0], 1, pdf_fingerprint="abc123def456", scratch_dir=tmp_path / "scratch"
        )
        assert page_data2.blocks[0].text == "தமிழ் பக்கம்"
        assert len(session.posts) == 1


def test_openparser_api_sync_and_async_202(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("AISTUDIO_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("BAIDU_AISTUDIO_TOKEN", raising=False)
    monkeypatch.delenv("PADDLEOCR_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("OPENPARSER_API_KEY", "op_secret_key")

    pdf_path = _make_blank_pdf(tmp_path)
    doc_payload = {
        "output_format": "openparser@1",
        "pages": [{"number": 1, "width": 400, "height": 600, "unit": "pixel"}],
        "elements": [
            {
                "id": "e1",
                "kind": "text",
                "role": "paragraph",
                "text": "ஓபன்பார்சர் சோதனை",
                "locations": [
                    {"page_number": 1, "bbox": {"left": 30, "top": 60, "right": 350, "bottom": 110}}
                ],
                "confidence": {"score": 0.97},
            }
        ],
    }

    # Test 202 async fallback -> GET /jobs/{id}
    def _post_202(url: str, **kwargs: Any) -> _FakeHttpResponse:
        assert url == "https://api.openparser.dev/parse"
        assert kwargs["headers"]["Authorization"] == "Bearer op_secret_key"
        assert "Idempotency-Key" in kwargs["headers"]
        return _FakeHttpResponse(202, {"job_id": "opj_99"})

    def _get_202(url: str, **kwargs: Any) -> _FakeHttpResponse:
        assert url == "https://api.openparser.dev/jobs/opj_99"
        return _FakeHttpResponse(200, {"status": "succeeded", "result": doc_payload})

    session = _FakeSession(_post_202, _get_202)
    engine = PaddleOcrEngine(
        config=OcrConfig(api_poll_interval_s=0.0, use_cache=False),
        session=session,  # type: ignore[arg-type]
    )
    with pymupdf.open(pdf_path) as doc:
        res = engine.process_page(doc, doc[0], 1, pdf_fingerprint="fp1", scratch_dir=tmp_path / "scratch")
    assert res.blocks[0].text == "ஓபன்பார்சர் சோதனை"


def test_stale_v1_ocr_tamil_cache_is_invalidated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("AISTUDIO_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("OPENPARSER_API_KEY", raising=False)

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    fp = "deadbeef1234"
    stale_cache = cache_dir / f"page_0001_{fp[:12]}.json"
    stale_cache.write_text(
        json.dumps(
            {
                "page_num": 1,
                "dpi": 150,
                "recognize_thres": 0.55,
                "words": [
                    {"text": "பழைய_தவறு", "confidence": 0.8, "x1": 10, "y1": 10, "x2": 90, "y2": 30, "line_num": 1}
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class _StubLocal:
        def __init__(self) -> None:
            self.calls = 0

        def predict(self, _path: str) -> list[dict[str, Any]]:
            self.calls += 1
            return [
                {
                    "res": {
                        "rec_texts": ["புதிய தமிழ் உரை"],
                        "rec_scores": [0.99],
                        "dt_polys": [[[40, 60], [320, 60], [320, 95], [40, 95]]],
                    }
                }
            ]

    stub = _StubLocal()
    engine = PaddleOcrEngine(config=OcrConfig(dpi=150, use_cache=True), cache_dir=cache_dir)
    engine._local_ocr = stub

    pdf_path = _make_blank_pdf(tmp_path)
    with pymupdf.open(pdf_path) as doc:
        page_data = engine.process_page(doc, doc[0], 1, pdf_fingerprint=fp, scratch_dir=tmp_path / "scratch")

    assert stub.calls == 1
    assert page_data.blocks[0].text == "புதிய தமிழ் உரை"
    new_payload = json.loads(stale_cache.read_text(encoding="utf-8"))
    assert new_payload["cache_version"] == OCR_CACHE_VERSION
    assert new_payload["backend"] == "local"


def test_has_blocks_inside_distinguishes_scan_from_illustration():
    scan_bg = PageImage(data=b"x", ext="png", x1=0, y1=0, x2=600, y2=800)
    figure_only = PageImage(data=b"x", ext="png", x1=100, y1=400, x2=500, y2=700)
    blocks = [
        PageBlock(
            lines=[PageLine(text="தமிழ்", x1=60, y1=100, x2=140, y2=120, font_size=14, confidence=0.95)],
            x1=60,
            y1=100,
            x2=140,
            y2=120,
            avg_font_size=14,
            source=ExtractionMode.OCR,
        )
    ]

    assert _has_blocks_inside(scan_bg, blocks) is True
    assert _has_blocks_inside(figure_only, blocks) is False
