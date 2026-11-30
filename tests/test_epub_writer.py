"""Tests for pure-Python EPUB 3 packaging and OCF/XML compliance."""

from pathlib import Path
import zipfile

from lxml import etree

from noolforge.epub_writer import write_epub3
from noolforge.models import BookMetadata, ContentNode
from noolforge.styles import resolve_font_files


def test_write_epub3_valid_ocf_and_navigation(tmp_path: Path):
    nodes = [
        ContentNode(kind="h1", text="1. முதல் அத்தியாயம்", node_id="ch-001", page_num=1),
        ContentNode(kind="h2", text="பிரிவு ஒன்று", page_num=1),
        ContentNode(kind="p", text="தமிழ் வாழ்க. இது முதல் பத்தி.", page_num=1),
        ContentNode(kind="poem", lines=["வான் நின்று", "உலகம் வழங்கி"], page_num=1),
        ContentNode(kind="h1", text="2. இரண்டாம் அத்தியாயம்", node_id="ch-002", page_num=2),
        ContentNode(kind="p", text="இது இரண்டாவது அத்தியாயம்.", page_num=2),
    ]
    fonts = resolve_font_files()
    meta = BookMetadata(title="தமிழ் சோதனை", authors="சுஜாதா", publisher="நூல் பதிப்பகம்")
    out_epub = tmp_path / "test_book.epub"

    write_epub3(out_epub, nodes, images=[], font_files=fonts, metadata=meta)
    assert out_epub.is_file()

    with zipfile.ZipFile(out_epub, "r") as zf:
        names = zf.namelist()
        # OCF requirement: mimetype must be first and uncompressed
        assert names[0] == "mimetype"
        info = zf.getinfo("mimetype")
        assert info.compress_type == zipfile.ZIP_STORED
        assert zf.read("mimetype") == b"application/epub+zip"

        required = {
            "META-INF/container.xml",
            "OEBPS/content.opf",
            "OEBPS/nav.xhtml",
            "OEBPS/toc.ncx",
            "OEBPS/styles/styles.css",
            "OEBPS/xhtml/cover.xhtml",
            "OEBPS/xhtml/toc.xhtml",
            "OEBPS/xhtml/ch_001.xhtml",
            "OEBPS/xhtml/ch_002.xhtml",
        }
        assert required <= set(names)

        # Every XML/XHTML entry must parse cleanly
        for name in names:
            if name.endswith((".xml", ".opf", ".ncx", ".xhtml")):
                etree.fromstring(zf.read(name))

        # Check all bundled fonts embedded
        embedded_fonts = [n for n in names if n.startswith("OEBPS/fonts/") and n.endswith(".ttf")]
        assert len(embedded_fonts) == len(fonts)

        # Verify nav.xhtml anchor links resolve inside chapter XHTMLs
        nav_root = etree.fromstring(zf.read("OEBPS/nav.xhtml"))
        ns = {"x": "http://www.w3.org/1999/xhtml"}
        for a in nav_root.xpath("//x:nav[@id='toc']//x:a", namespaces=ns):
            href = a.get("href", "")
            path_part, _, frag = href.partition("#")
            target_root = etree.fromstring(zf.read(f"OEBPS/{path_part}"))
            if frag:
                assert target_root.xpath(f"//*[@id='{frag}']")
