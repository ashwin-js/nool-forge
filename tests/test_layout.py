"""Tests for layout reconstruction (headers, chapters, poems, lists, cross-page merges)."""

from noolforge.layout import build_nodes
from noolforge.models import (
    BookMetadata,
    ExtractionMode,
    PageBlock,
    PageData,
    PageLine,
)


def _blk(
    lines: list[tuple[str, float, float, float, float, float]],
    source: ExtractionMode = ExtractionMode.DIRECT,
    is_bold: bool = False,
) -> PageBlock:
    page_lines = [
        PageLine(text=t, x1=x1, y1=y1, x2=x2, y2=y2, font_size=fs, is_bold=is_bold)
        for t, x1, y1, x2, y2, fs in lines
    ]
    return PageBlock(
        lines=page_lines,
        x1=min(l.x1 for l in page_lines),
        y1=min(l.y1 for l in page_lines),
        x2=max(l.x2 for l in page_lines),
        y2=max(l.y2 for l in page_lines),
        avg_font_size=sum(l.font_size for l in page_lines) / len(page_lines),
        is_bold=is_bold,
        source=source,
    )


def test_layout_strips_running_headers_and_merges_cross_page():
    pages = []
    for pno in (1, 2, 3):
        blocks = [
            # Running header repeating across all 3 pages in top 10%
            _blk([(f"நூல் தலைப்பு  {pno}", 150, 20, 450, 35, 10)]),
            # Page number at bottom
            _blk([(str(pno), 290, 750, 310, 765, 10)]),
        ]
        if pno == 1:
            blocks.append(_blk([("அத்தியாயம் 1: தொடக்கம்", 160, 120, 440, 150, 18)], is_bold=True))
            blocks.append(
                _blk([
                    ("காலை நேரம் அவர் குறிப்", 72, 190, 520, 206, 12),
                ])
            )
        elif pno == 2:
            blocks.append(
                _blk([
                    ("பிட்டிருந்தார் என்று எல்லோரும்", 72, 120, 520, 136, 12),
                    ("நினைத்தார்கள். அது உண்மை.", 72, 140, 360, 156, 12),
                ])
            )
        else:
            # Poem stanza (narrow right margin across 3+ lines)
            blocks.append(
                _blk([
                    ("வானம் பொழிகிறது", 90, 140, 260, 156, 12),
                    ("பூமி சிரிக்கிறது", 90, 162, 250, 178, 12),
                    ("தென்றல் வீசுகிறது", 90, 184, 255, 200, 12),
                ])
            )
            # Ordered list
            blocks.append(
                _blk([
                    ("1. முதல் விதி", 72, 260, 220, 276, 12),
                    ("2. இரண்டாம் விதி", 72, 282, 240, 298, 12),
                ])
            )
        pages.append(
            PageData(page_num=pno, width=600, height=800, mode=ExtractionMode.DIRECT, reason="test", blocks=blocks)
        )

    meta = BookMetadata(title="சோதனை நூல்", authors="ஆசிரியர்")
    nodes, _, audit = build_nodes(pages, meta)

    kinds = [n.kind for n in nodes]
    assert "h1" in kinds
    assert "poem" in kinds
    assert "ol" in kinds

    # Cross-page split word குறிப் + பிட்டிருந்தார் merged cleanly
    p_nodes = [n for n in nodes if n.kind == "p"]
    assert len(p_nodes) == 1
    assert "குறிப்பிட்டிருந்தார்" in p_nodes[0].text
    assert any(m == "குறிப்பிட்டிருந்தார்" for _, _, m in audit)

    # Running header & page numbers stripped
    all_text = " ".join(n.text for n in nodes)
    assert "நூல் தலைப்பு" not in all_text


def test_layout_never_promotes_stray_combining_mark_or_bullet_to_heading():
    pages = [
        PageData(
            page_num=1,
            width=600,
            height=800,
            mode=ExtractionMode.TSCII,
            reason="hybrid_pdf_tscii",
            blocks=[
                _blk([("ி", 290, 80, 310, 110, 22)], is_bold=True),
                _blk([("•", 290, 120, 310, 150, 22)], is_bold=True),
                _blk([("புதிய வார்ப்புகள் (1965)", 150, 180, 450, 210, 20)], is_bold=True),
                _blk([
                    ("இது முதல் பத்தி. தமிழ் இலக்கியம் மிக வளமானது.", 72, 240, 520, 256, 12),
                    ("இரண்டாவது வரி தொடர்ந்து இங்கே வருகிறது.", 72, 260, 520, 276, 12),
                    ("மூன்றாவது வரி இத்துடன் முடிகிறது.", 72, 280, 410, 296, 12),
                ]),
            ],
        )
    ]
    nodes, _, _ = build_nodes(pages, BookMetadata(title="சோதனை", authors="ஆசிரியர்"))
    headings = [n.text for n in nodes if n.kind in ("h1", "h2")]
    assert headings == ["புதிய வார்ப்புகள் (1965)"]
