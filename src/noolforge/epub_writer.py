"""Pure-Python Kindle-friendly EPUB 3 packager and HTML preview generator."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import shutil
import uuid
import zipfile

from lxml import etree

from noolforge.models import BookMetadata, BookProfile, ContentNode, PageImage
from noolforge.styles import (
    render_colophon_body,
    render_cover_body,
    render_css,
    render_nodes_fragment,
)


@dataclass
class _ChapterDoc:
    filename: str  # relative to OEBPS/, e.g., "xhtml/ch_001.xhtml"
    title: str
    anchor_id: str
    nodes: list[ContentNode]
    subheadings: list[tuple[str, str]] = field(default_factory=list)  # (anchor_id, title)


def _wrap_xhtml(title: str, body_html: str, language: str, css_href: str) -> bytes:
    doc_str = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE html>\n"
        f'<html xmlns="http://www.w3.org/1999/xhtml" '
        f'xmlns:epub="http://www.idpf.org/2007/ops" '
        f'xml:lang="{escape(language)}" lang="{escape(language)}">\n'
        "<head>\n"
        '  <meta charset="UTF-8"/>\n'
        f"  <title>{escape(title)}</title>\n"
        f'  <link rel="stylesheet" type="text/css" href="{escape(css_href)}"/>\n'
        "</head>\n"
        "<body>\n"
        f"{body_html}\n"
        "</body>\n"
        "</html>\n"
    )
    raw = doc_str.encode("utf-8")
    # Validate well-formed XML before writing to EPUB
    etree.fromstring(raw)
    return raw


def _split_chapters(nodes: list[ContentNode], book_title: str) -> list[_ChapterDoc]:
    """Split ContentNode stream at top-level h1 chapter boundaries."""
    chapters: list[_ChapterDoc] = []
    preamble: list[ContentNode] = []
    cur_nodes: list[ContentNode] = []
    cur_title = ""
    cur_id = ""
    sec_counter = 0

    for node in nodes:
        if node.kind == "h1":
            if cur_nodes:
                idx = len(chapters) + 1
                chapters.append(
                    _ChapterDoc(
                        filename=f"xhtml/ch_{idx:03d}.xhtml",
                        title=cur_title,
                        anchor_id=cur_id,
                        nodes=cur_nodes,
                    )
                )
            elif preamble:
                chapters.append(
                    _ChapterDoc(
                        filename="xhtml/ch_000.xhtml",
                        title=book_title,
                        anchor_id="ch-000",
                        nodes=preamble,
                    )
                )
                preamble = []
            cur_title = node.text
            cur_id = node.node_id or f"ch-{len(chapters) + 1:03d}"
            node.node_id = cur_id
            cur_nodes = [node]
        else:
            if cur_nodes:
                cur_nodes.append(node)
            else:
                preamble.append(node)

    if cur_nodes:
        idx = len(chapters) + 1
        chapters.append(
            _ChapterDoc(
                filename=f"xhtml/ch_{idx:03d}.xhtml",
                title=cur_title,
                anchor_id=cur_id,
                nodes=cur_nodes,
            )
        )
    elif preamble:
        chapters.append(
            _ChapterDoc(
                filename="xhtml/ch_001.xhtml",
                title=book_title,
                anchor_id="ch-001",
                nodes=preamble,
            )
        )

    # Collect subheadings (h2) with stable anchors
    for ch in chapters:
        for node in ch.nodes:
            if node.kind == "h2":
                sec_counter += 1
                sec_id = node.node_id or f"sec-{sec_counter:04d}"
                node.node_id = sec_id
                ch.subheadings.append((sec_id, node.text))

    return chapters


def _render_nav_xhtml(
    metadata: BookMetadata,
    chapters: list[_ChapterDoc],
    include_inline_toc: bool,
) -> bytes:
    toc_items: list[str] = []
    for ch in chapters:
        href = f"{ch.filename}#{ch.anchor_id}" if ch.anchor_id else ch.filename
        if ch.subheadings:
            sub_lis = "\n".join(
                f'          <li><a href="{escape(ch.filename)}#{escape(sid)}">{escape(stitle)}</a></li>'
                for sid, stitle in ch.subheadings
            )
            toc_items.append(
                f'      <li><a href="{escape(href)}">{escape(ch.title)}</a>\n'
                f"        <ol>\n{sub_lis}\n        </ol>\n      </li>"
            )
        else:
            toc_items.append(f'      <li><a href="{escape(href)}">{escape(ch.title)}</a></li>')

    if not toc_items:
        toc_items.append(f'      <li><a href="xhtml/cover.xhtml">{escape(metadata.title)}</a></li>')

    landmarks = [
        '      <li><a epub:type="cover" href="xhtml/cover.xhtml">Cover</a></li>',
    ]
    if include_inline_toc:
        landmarks.append('      <li><a epub:type="toc" href="xhtml/toc.xhtml">Table of Contents</a></li>')
    if chapters:
        landmarks.append(
            f'      <li><a epub:type="bodymatter" href="{escape(chapters[0].filename)}">Start Reading</a></li>'
        )

    body = (
        '<nav epub:type="toc" id="toc">\n'
        "  <h1>உள்ளே உள்ளவை</h1>\n"
        "  <ol>\n"
        + "\n".join(toc_items)
        + "\n  </ol>\n"
        "</nav>\n"
        '<nav epub:type="landmarks" id="landmarks" hidden="">\n'
        "  <h2>Landmarks</h2>\n"
        "  <ol>\n"
        + "\n".join(landmarks)
        + "\n  </ol>\n"
        "</nav>"
    )
    return _wrap_xhtml(metadata.title, body, metadata.language, "styles/styles.css")


def _render_toc_ncx(book_uid: str, metadata: BookMetadata, chapters: list[_ChapterDoc]) -> bytes:
    play_order = 0
    nav_points: list[str] = []

    def next_order() -> int:
        nonlocal play_order
        play_order += 1
        return play_order

    for ch in chapters:
        ch_order = next_order()
        ch_src = f"{ch.filename}#{ch.anchor_id}" if ch.anchor_id else ch.filename
        children_xml: list[str] = []
        for sid, stitle in ch.subheadings:
            s_order = next_order()
            children_xml.append(
                f'      <navPoint id="np-{s_order}" playOrder="{s_order}">\n'
                f"        <navLabel><text>{escape(stitle)}</text></navLabel>\n"
                f'        <content src="{escape(ch.filename)}#{escape(sid)}"/>\n'
                "      </navPoint>"
            )
        nested = ("\n" + "\n".join(children_xml) + "\n    ") if children_xml else ""
        nav_points.append(
            f'    <navPoint id="np-{ch_order}" playOrder="{ch_order}">\n'
            f"      <navLabel><text>{escape(ch.title)}</text></navLabel>\n"
            f'      <content src="{escape(ch_src)}"/>{nested}'
            "</navPoint>"
        )

    if not nav_points:
        o = next_order()
        nav_points.append(
            f'    <navPoint id="np-{o}" playOrder="{o}">\n'
            f"      <navLabel><text>{escape(metadata.title)}</text></navLabel>\n"
            '      <content src="xhtml/cover.xhtml"/>\n'
            "    </navPoint>"
        )

    ncx_str = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
        "  <head>\n"
        f'    <meta name="dtb:uid" content="{escape(book_uid)}"/>\n'
        '    <meta name="dtb:depth" content="2"/>\n'
        '    <meta name="dtb:totalPageCount" content="0"/>\n'
        '    <meta name="dtb:maxPageNumber" content="0"/>\n'
        "  </head>\n"
        f"  <docTitle><text>{escape(metadata.title)}</text></docTitle>\n"
        "  <navMap>\n"
        + "\n".join(nav_points)
        + "\n  </navMap>\n"
        "</ncx>\n"
    )
    raw = ncx_str.encode("utf-8")
    etree.fromstring(raw)
    return raw


def _render_content_opf(
    book_uid: str,
    metadata: BookMetadata,
    spine_items: list[tuple[str, str]],
    image_items: list[tuple[str, str, str, str | None]],
    font_items: list[tuple[str, str, str]],
    include_inline_toc: bool,
    first_chapter_href: str,
    cover_image_id: str | None = None,
) -> bytes:
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pub_el = (
        f"\n    <dc:publisher>{escape(metadata.publisher)}</dc:publisher>"
        if metadata.publisher
        else ""
    )
    cover_meta_el = (
        f'\n    <meta name="cover" content="{escape(cover_image_id)}"/>'
        if cover_image_id
        else ""
    )

    manifest_lines = [
        '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '    <item id="css" href="styles/styles.css" media-type="text/css"/>',
    ]
    for item_id, href in spine_items:
        manifest_lines.append(
            f'    <item id="{escape(item_id)}" href="{escape(href)}" media-type="application/xhtml+xml"/>'
        )
    for item_id, href, media_type, props in image_items:
        props_attr = f' properties="{escape(props)}"' if props else ""
        manifest_lines.append(
            f'    <item id="{escape(item_id)}" href="{escape(href)}" media-type="{escape(media_type)}"{props_attr}/>'
        )
    for item_id, href, media_type in font_items:
        manifest_lines.append(
            f'    <item id="{escape(item_id)}" href="{escape(href)}" media-type="{escape(media_type)}"/>'
        )

    spine_lines = [f'    <itemref idref="{escape(item_id)}"/>' for item_id, _ in spine_items]

    guide_lines = [
        '    <reference type="cover" title="Cover" href="xhtml/cover.xhtml"/>',
    ]
    if include_inline_toc:
        guide_lines.append(
            '    <reference type="toc" title="Table of Contents" href="xhtml/toc.xhtml"/>'
        )
    if first_chapter_href:
        guide_lines.append(
            f'    <reference type="text" title="Start" href="{escape(first_chapter_href)}"/>'
        )

    opf_str = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" '
        'unique-identifier="bookid" version="3.0" '
        f'xml:lang="{escape(metadata.language)}">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'    <dc:identifier id="bookid">{escape(book_uid)}</dc:identifier>\n'
        f"    <dc:title>{escape(metadata.title)}</dc:title>\n"
        f"    <dc:creator>{escape(metadata.authors)}</dc:creator>\n"
        f"    <dc:language>{escape(metadata.language)}</dc:language>{pub_el}{cover_meta_el}\n"
        f'    <meta property="dcterms:modified">{modified}</meta>\n'
        "  </metadata>\n"
        "  <manifest>\n"
        + "\n".join(manifest_lines)
        + "\n  </manifest>\n"
        '  <spine toc="ncx">\n'
        + "\n".join(spine_lines)
        + "\n  </spine>\n"
        "  <guide>\n"
        + "\n".join(guide_lines)
        + "\n  </guide>\n"
        "</package>\n"
    )
    raw = opf_str.encode("utf-8")
    etree.fromstring(raw)
    return raw


def write_preview_artifacts(
    work_dir: Path,
    nodes: list[ContentNode],
    images: list[PageImage],
    font_files: list[Path],
    metadata: BookMetadata,
    audit: list[tuple[str, str, str]],
    profile: BookProfile | None = None,
) -> Path:
    """Stage clean.html, styles.css, images/, fonts/, and word_joins_audit.txt for inspection."""
    images_dir = work_dir / "images"
    fonts_out_dir = work_dir / "fonts"
    work_dir.mkdir(parents=True, exist_ok=True)
    images_dir.mkdir(parents=True, exist_ok=True)

    for idx, img in enumerate(images, 1):
        (images_dir / f"fig_{idx:03d}.{img.ext}").write_bytes(img.data)

    if metadata.cover_image is not None:
        cover_bytes, cover_ext = metadata.cover_image
        norm_ext = "jpg" if cover_ext.lower() in ("jpg", "jpeg") else "png"
        (images_dir / f"cover.{norm_ext}").write_bytes(cover_bytes)

    staged_fonts: list[Path] = []
    if font_files:
        fonts_out_dir.mkdir(parents=True, exist_ok=True)
        for fp in font_files:
            dst = fonts_out_dir / fp.name
            shutil.copy2(fp, dst)
            staged_fonts.append(dst)

    (work_dir / "styles.css").write_text(
        render_css(staged_fonts, font_url_prefix="fonts/"),
        encoding="utf-8",
    )

    chapters = [n for n in nodes if n.kind == "h1" and n.node_id]
    toc_html = ""
    if chapters:
        toc_items = "\n".join(
            f'    <li><a href="#{escape(ch.node_id)}">{escape(ch.text)}</a></li>'
            for ch in chapters
        )
        toc_html = (
            '<nav class="inline-toc" id="toc-page">\n'
            '  <h2 class="section-title">உள்ளே உள்ளவை</h2>\n'
            f"  <ol>\n{toc_items}\n  </ol>\n"
            "</nav>"
        )

    body_parts = [render_cover_body(metadata, img_prefix=""), render_colophon_body(metadata, profile)]
    if toc_html:
        body_parts.append(toc_html)
    body_parts.append(render_nodes_fragment(nodes, img_prefix=""))

    clean_html = (
        "<!DOCTYPE html>\n"
        f'<html lang="{escape(metadata.language)}" xml:lang="{escape(metadata.language)}" '
        'xmlns="http://www.w3.org/1999/xhtml">\n'
        "<head>\n"
        '  <meta charset="UTF-8"/>\n'
        f"  <title>{escape(metadata.title)}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="styles.css"/>\n'
        "</head>\n"
        "<body>\n"
        + "\n".join(body_parts)
        + "\n</body>\n</html>\n"
    )
    clean_path = work_dir / "clean.html"
    clean_path.write_text(clean_html, encoding="utf-8")

    audit_path = work_dir / "word_joins_audit.txt"
    audit_path.write_text(
        "".join(f"{lw} + {rw} -> {merged}\n" for lw, rw, merged in audit),
        encoding="utf-8",
    )
    return clean_path


def write_epub3(
    output_epub: Path,
    nodes: list[ContentNode],
    images: list[PageImage],
    font_files: list[Path],
    metadata: BookMetadata,
    profile: BookProfile | None = None,
) -> Path:
    """Package ContentNodes, images, and Noto Tamil fonts into a Kindle-friendly EPUB 3."""
    book_uid = metadata.identifier or f"urn:uuid:{uuid.uuid4()}"
    chapters = _split_chapters(nodes, metadata.title)
    h1_chapters = [ch for ch in chapters if any(n.kind == "h1" for n in ch.nodes)]
    include_inline_toc = len(h1_chapters) > 0

    xhtml_files: dict[str, bytes] = {}
    spine_items: list[tuple[str, str]] = []

    # 1. Cover & colophon
    xhtml_files["xhtml/cover.xhtml"] = _wrap_xhtml(
        metadata.title,
        render_cover_body(metadata, img_prefix="../"),
        metadata.language,
        "../styles/styles.css",
    )
    spine_items.append(("cover", "xhtml/cover.xhtml"))

    xhtml_files["xhtml/colophon.xhtml"] = _wrap_xhtml(
        metadata.title, render_colophon_body(metadata, profile), metadata.language, "../styles/styles.css"
    )
    spine_items.append(("colophon", "xhtml/colophon.xhtml"))

    # 2. Inline TOC (if chapters were detected)
    if include_inline_toc:
        toc_lis = "\n".join(
            f'    <li><a href="{escape(Path(ch.filename).name)}#{escape(ch.anchor_id)}">'
            f"{escape(ch.title)}</a></li>"
            for ch in h1_chapters
        )
        toc_body = (
            '<nav class="inline-toc" id="toc-page">\n'
            '  <h2 class="section-title">உள்ளே உள்ளவை</h2>\n'
            f"  <ol>\n{toc_lis}\n  </ol>\n"
            "</nav>"
        )
        xhtml_files["xhtml/toc.xhtml"] = _wrap_xhtml(
            "உள்ளே உள்ளவை", toc_body, metadata.language, "../styles/styles.css"
        )
        spine_items.append(("inline-toc", "xhtml/toc.xhtml"))

    # 3. Chapter XHTMLs
    for idx, ch in enumerate(chapters, 1):
        frag = render_nodes_fragment(ch.nodes, img_prefix="../")
        xhtml_files[ch.filename] = _wrap_xhtml(
            ch.title or metadata.title, frag, metadata.language, "../styles/styles.css"
        )
        spine_items.append((f"chapter-{idx:03d}", ch.filename))

    # 4. Assets (CSS, images, fonts)
    css_bytes = render_css(font_files, font_url_prefix="../fonts/").encode("utf-8")

    image_items: list[tuple[str, str, str, str | None]] = []
    image_payloads: dict[str, bytes] = {}
    cover_image_id: str | None = None
    if metadata.cover_image is not None:
        cover_bytes, cover_ext = metadata.cover_image
        norm_ext = "jpg" if cover_ext.lower() in ("jpg", "jpeg") else "png"
        cover_href = f"images/cover.{norm_ext}"
        cover_media = "image/jpeg" if norm_ext == "jpg" else "image/png"
        cover_image_id = "cover-image"
        image_items.append((cover_image_id, cover_href, cover_media, "cover-image"))
        image_payloads[cover_href] = cover_bytes

    for idx, img in enumerate(images, 1):
        href = f"images/fig_{idx:03d}.{img.ext}"
        media_type = "image/jpeg" if img.ext == "jpg" else "image/png"
        image_items.append((f"img-{idx:03d}", href, media_type, None))
        image_payloads[href] = img.data

    font_items: list[tuple[str, str, str]] = []
    font_payloads: dict[str, bytes] = {}
    for idx, fp in enumerate(sorted(font_files, key=lambda p: p.name), 1):
        href = f"fonts/{fp.name}"
        media_type = "font/otf" if fp.suffix.lower() == ".otf" else "font/ttf"
        font_items.append((f"font-{idx:02d}", href, media_type))
        font_payloads[href] = fp.read_bytes()

    nav_bytes = _render_nav_xhtml(metadata, h1_chapters or chapters, include_inline_toc)
    ncx_bytes = _render_toc_ncx(book_uid, metadata, h1_chapters or chapters)
    opf_bytes = _render_content_opf(
        book_uid=book_uid,
        metadata=metadata,
        spine_items=spine_items,
        image_items=image_items,
        font_items=font_items,
        include_inline_toc=include_inline_toc,
        first_chapter_href=chapters[0].filename if chapters else "xhtml/cover.xhtml",
        cover_image_id=cover_image_id,
    )

    container_xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        b"  <rootfiles>\n"
        b'    <rootfile full-path="OEBPS/content.opf" '
        b'media-type="application/oebps-package+xml"/>\n'
        b"  </rootfiles>\n"
        b"</container>\n"
    )

    output_epub.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_epub, "w") as zf:
        # OCF specification requires mimetype as the first uncompressed entry
        zf.writestr("mimetype", b"application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container_xml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/content.opf", opf_bytes, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/nav.xhtml", nav_bytes, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/toc.ncx", ncx_bytes, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/styles/styles.css", css_bytes, compress_type=zipfile.ZIP_DEFLATED)
        for rel_path, payload in xhtml_files.items():
            zf.writestr(f"OEBPS/{rel_path}", payload, compress_type=zipfile.ZIP_DEFLATED)
        for rel_path, payload in image_payloads.items():
            zf.writestr(f"OEBPS/{rel_path}", payload, compress_type=zipfile.ZIP_DEFLATED)
        for rel_path, payload in font_payloads.items():
            zf.writestr(f"OEBPS/{rel_path}", payload, compress_type=zipfile.ZIP_DEFLATED)

    return output_epub
