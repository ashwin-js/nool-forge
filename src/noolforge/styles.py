"""Tamil-first EPUB 3 stylesheet and front-matter HTML helpers."""

from __future__ import annotations

from html import escape
from importlib import resources
from pathlib import Path

from noolforge.models import BookMetadata, BookProfile, ContentNode


_COVER_ONLY_FONT_PREFIXES = ("NotoSerif-", "CormorantGaramond-")


def resolve_font_files(
    fonts_dir: Path | None = None,
    *,
    include_display: bool = False,
) -> list[Path]:
    """Locate .ttf/.otf font files from explicit directory or bundled package fonts."""
    candidates: list[Path] = []
    if fonts_dir is not None and fonts_dir.is_dir():
        candidates.extend(sorted(fonts_dir.iterdir()))
    else:
        pkg_fonts = resources.files("noolforge") / "fonts"
        if pkg_fonts.is_dir():
            for entry in sorted(pkg_fonts.iterdir(), key=lambda p: p.name):
                candidates.append(Path(str(entry)))

    fonts = [
        fp
        for fp in candidates
        if fp.is_file()
        and fp.suffix.lower() in (".ttf", ".otf")
        and not fp.name.endswith("Zone.Identifier")
    ]
    if fonts_dir is None and not include_display:
        fonts = [fp for fp in fonts if not fp.name.startswith(_COVER_ONLY_FONT_PREFIXES)]
    return fonts


def resolve_cover_font_files(fonts_dir: Path | None = None) -> list[Path]:
    """Locate all bundled or custom fonts available for cover rendering."""
    return resolve_font_files(fonts_dir=fonts_dir, include_display=True)


def render_css(font_files: list[Path], font_url_prefix: str = "../fonts/") -> str:
    """Build clean Tamil-first EPUB 3 stylesheet with @font-face declarations."""
    font_face_blocks: list[str] = []
    has_serif = False
    has_sans = False

    for fp in sorted(font_files, key=lambda p: p.name):
        name = fp.name
        weight = "bold" if "Bold" in name else "normal"
        if "NotoSerifTamil" in name:
            family = "Noto Serif Tamil"
            has_serif = True
        elif "NotoSansTamil" in name:
            family = "Noto Sans Tamil"
            has_sans = True
        elif "NotoSerif" in name:
            family = "Noto Serif"
        elif "CormorantGaramond" in name:
            family = "Cormorant Garamond"
        else:
            family = fp.stem.split("-")[0]
            has_serif = True
        font_face_blocks.append(
            f"@font-face {{\n"
            f'  font-family: "{family}";\n'
            f'  src: url("{escape(font_url_prefix)}{escape(name)}");\n'
            f"  font-weight: {weight};\n"
            f"  font-style: normal;\n"
            f"}}"
        )

    body_stack = (
        '"Noto Serif Tamil", "Latha", "Nirmala UI", "Vijaya", serif'
        if has_serif
        else '"Latha", "Nirmala UI", "Vijaya", serif'
    )
    heading_stack = (
        '"Noto Sans Tamil", "Noto Serif Tamil", "Latha", "Nirmala UI", sans-serif'
        if has_sans
        else body_stack
    )

    return "\n\n".join(font_face_blocks) + f"""

html, body {{
  margin: 0;
  padding: 0;
  font-family: {body_stack};
  font-size: 1em;
  line-height: 1.65;
  color: #1a1a1a;
  word-spacing: 0.04em;
}}

p {{
  margin: 0 0 0.65em 0;
  text-indent: 1.4em;
  text-align: justify;
  hyphens: none;
  orphans: 2;
  widows: 2;
}}

h1, h2, h3 {{
  font-family: {heading_stack};
  line-height: 1.35;
  text-align: center;
  font-weight: bold;
  page-break-after: avoid;
  break-after: avoid;
}}

h1.chapter-title {{
  font-size: 1.45em;
  margin: 1.5em 0 1em 0;
  page-break-before: always;
  break-before: page;
}}

h2.section-title {{
  font-size: 1.15em;
  margin: 1.2em 0 0.65em 0;
}}

section.cover-image-page {{
  margin: 0;
  padding: 0;
  text-align: center;
  page-break-after: always;
  break-after: page;
}}

section.cover-image-page img {{
  display: block;
  margin: 0 auto;
  max-width: 100%;
  max-height: 98vh;
  width: auto;
  height: auto;
  object-fit: contain;
}}

section.cover-page {{
  text-align: center;
  padding: 3em 1.2em;
  border: 2px double #555;
  margin: 1em 0;
  page-break-after: always;
  break-after: page;
}}

.cover-title {{
  font-family: {heading_stack};
  font-size: 2.0em;
  line-height: 1.3;
  font-weight: bold;
  text-indent: 0;
  text-align: center;
  margin: 0.8em 0;
}}

.cover-subtitle {{
  font-family: {body_stack};
  font-size: 1.15em;
  line-height: 1.4;
  text-indent: 0;
  text-align: center;
  color: #444;
  margin: 0.2em 0 0.8em 0;
}}

.cover-ornament {{
  text-indent: 0;
  text-align: center;
  font-size: 1.1em;
  letter-spacing: 0.4em;
  color: #666;
  margin: 1em 0;
}}

.cover-author {{
  font-family: {heading_stack};
  font-size: 1.35em;
  font-weight: bold;
  text-indent: 0;
  text-align: center;
  margin: 0.8em 0 2em 0;
}}

.cover-publisher {{
  font-size: 0.95em;
  text-indent: 0;
  text-align: center;
  color: #444;
  margin-top: 2em;
}}

section.colophon-page {{
  page-break-before: always;
  break-before: page;
  page-break-after: always;
  break-after: page;
  padding: 2em 0.5em;
}}

section.colophon-page p {{
  text-indent: 0;
  text-align: center;
  line-height: 1.65;
  margin-bottom: 0.9em;
}}

nav.inline-toc {{
  page-break-before: always;
  break-before: page;
}}

nav.inline-toc ol {{
  padding-left: 1.6em;
  line-height: 1.75;
}}

nav.inline-toc li {{
  margin-bottom: 0.35em;
}}

nav.inline-toc a {{
  text-decoration: none;
  color: #1a3d66;
}}

p.byline, p.dateline {{
  text-indent: 0;
  text-align: right;
  font-style: italic;
  color: #333;
  margin: 0.2em 0 1em 0;
}}

div.poem {{
  margin: 0.9em 0 1.1em 0;
  padding-left: 1.2em;
}}

div.poem p.stanza {{
  text-indent: 0;
  text-align: left;
  line-height: 1.75;
  margin: 0 0 0.9em 0;
}}

p.section-break {{
  text-indent: 0;
  text-align: center;
  letter-spacing: 0.35em;
  color: #555;
  margin: 1.1em 0;
}}

ol.clean-list, ul.clean-list {{
  margin: 0.6em 0 1em 0;
  padding-left: 1.6em;
  line-height: 1.65;
}}

ol.clean-list li, ul.clean-list li {{
  margin-bottom: 0.45em;
  text-align: justify;
}}

figure.image {{
  margin: 1.2em auto;
  text-align: center;
  page-break-inside: avoid;
  break-inside: avoid;
}}

figure.image img {{
  max-width: 100%;
  height: auto;
}}

figure.image figcaption {{
  font-size: 0.9em;
  font-style: italic;
  text-align: center;
  margin-top: 0.4em;
  color: #444;
}}
"""


def render_cover_body(metadata: BookMetadata, img_prefix: str = "../") -> str:
    """Render full-bleed cover image section or semantic typographic cover fallback."""
    if metadata.cover_image is not None:
        _, ext = metadata.cover_image
        norm_ext = "jpg" if ext.lower() in ("jpg", "jpeg") else "png"
        src = f"{img_prefix}images/cover.{norm_ext}"
        alt_parts = [p for p in (metadata.title, metadata.authors) if p]
        alt = " — ".join(alt_parts) or "Book Cover"
        return (
            '<section class="cover-image-page" id="cover-page">\n'
            f'  <img src="{escape(src)}" alt="{escape(alt)}"/>\n'
            "</section>"
        )

    sub_html = (
        f'\n  <p class="cover-subtitle">{escape(metadata.subtitle)}</p>'
        if metadata.subtitle
        else ""
    )
    pub_html = (
        f'\n  <p class="cover-publisher">{escape(metadata.publisher)}</p>'
        if metadata.publisher
        else ""
    )
    return (
        '<section class="cover-page" id="cover-page">\n'
        f'  <p class="cover-title">{escape(metadata.title)}</p>{sub_html}\n'
        '  <p class="cover-ornament">* * *</p>\n'
        f'  <p class="cover-author">{escape(metadata.authors)}</p>'
        f"{pub_html}\n"
        "</section>"
    )


def render_colophon_body(metadata: BookMetadata, profile: BookProfile | None = None) -> str:
    """Render colophon page from profile lines or book metadata."""
    lines = list(profile.colophon_lines) if profile and profile.colophon_lines else []
    if not lines:
        lines.append(metadata.title)
        if metadata.authors:
            lines.append(metadata.authors)
        if metadata.publisher:
            lines.append(metadata.publisher)
        lines.append("Forged with NoolForge")
    paras = "\n".join(f"  <p>{escape(ln)}</p>" for ln in lines)
    return f'<section class="colophon-page" id="colophon-page">\n{paras}\n</section>'


def render_nodes_fragment(
    nodes: list[ContentNode],
    img_prefix: str = "../",
) -> str:
    """Render a list of ContentNodes to clean XHTML body markup."""
    parts: list[str] = []
    in_poem = False

    for node in nodes:
        if node.kind == "poem":
            if not in_poem:
                parts.append('<div class="poem">')
                in_poem = True
            stanza_html = "<br/>\n    ".join(escape(ln) for ln in node.lines)
            parts.append(f'  <p class="stanza">{stanza_html}</p>')
            continue

        if in_poem:
            parts.append("</div>")
            in_poem = False

        if node.kind == "h1":
            id_attr = f' id="{escape(node.node_id)}"' if node.node_id else ""
            parts.append(f'<h1 class="chapter-title"{id_attr}>{escape(node.text)}</h1>')
        elif node.kind == "h2":
            id_attr = f' id="{escape(node.node_id)}"' if node.node_id else ""
            parts.append(f'<h2 class="section-title"{id_attr}>{escape(node.text)}</h2>')
        elif node.kind == "p":
            parts.append(f"<p>{escape(node.text)}</p>")
        elif node.kind == "byline":
            parts.append(f'<p class="byline">{escape(node.text)}</p>')
        elif node.kind == "dateline":
            parts.append(f'<p class="dateline">{escape(node.text)}</p>')
        elif node.kind == "hr":
            parts.append('<p class="section-break" aria-hidden="true">* * *</p>')
        elif node.kind == "ol":
            lis = "\n".join(f"  <li>{escape(it)}</li>" for it in node.items)
            start_attr = f' start="{node.start}"' if node.start != 1 else ""
            parts.append(f'<ol class="clean-list"{start_attr}>\n{lis}\n</ol>')
        elif node.kind == "ul":
            lis = "\n".join(f"  <li>{escape(it)}</li>" for it in node.items)
            parts.append(f'<ul class="clean-list">\n{lis}\n</ul>')
        elif node.kind == "figure":
            cap = f"\n  <figcaption>{escape(node.caption)}</figcaption>" if node.caption else ""
            src = f"{img_prefix}{node.img_src}" if img_prefix else node.img_src
            parts.append(
                f'<figure class="image">\n'
                f'  <img src="{escape(src)}" alt="{escape(node.img_alt)}"/>{cap}\n'
                f"</figure>"
            )

    if in_poem:
        parts.append("</div>")

    return "\n".join(parts)
