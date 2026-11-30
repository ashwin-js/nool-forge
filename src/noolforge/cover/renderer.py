"""SVG assembly, resvg-py PNG rasterization, and transparent ornamental asset export."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from lxml import etree
import resvg_py

from noolforge.cover.backgrounds import build_background_defs, render_background_layer
from noolforge.cover.borders import BorderSpec, build_border_svg, render_border_layer
from noolforge.cover.engine import CoverConfig, CoverDesignEngine, CoverDesignSpec
from noolforge.cover.frames import build_frame_svg, render_title_frame
from noolforge.cover.ornaments import (
    build_ornaments_svg,
    build_single_ornament_svg,
    render_ornaments_layer,
)
from noolforge.cover.palette import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    build_foil_defs,
    resolve_background,
    resolve_palette,
)
from noolforge.cover.typography import render_typography_layer
from noolforge.styles import resolve_cover_font_files


@dataclass(frozen=True)
class CoverResult:
    """Generated cover artifacts (1600x2560 PNG bytes, SVG markup, and design spec)."""

    png_bytes: bytes
    svg_str: str
    spec: CoverDesignSpec
    width: int = CANVAS_WIDTH
    height: int = CANVAS_HEIGHT


def _resolve_font_dir(fonts_dir: Path | None) -> Path:
    if fonts_dir is not None and fonts_dir.is_dir():
        return fonts_dir
    files = resolve_cover_font_files()
    if not files:
        raise FileNotFoundError("No bundled cover fonts found in package resources")
    return files[0].parent


def render_cover_svg(spec: CoverDesignSpec, *, fonts_dir: Path | None = None) -> str:
    """Assemble a complete validated 1600x2560 SVG cover document from a CoverDesignSpec."""
    material = resolve_background(spec.background_name)
    palette = resolve_palette(spec.palette_name)

    defs = "\n".join(
        [
            build_foil_defs(palette),
            build_background_defs(material, spec.background_seed),
        ]
    )
    bg_layer = render_background_layer(material)
    border_layer = render_border_layer(
        BorderSpec(style=spec.border_name, margin_x=spec.border_margin, margin_y=spec.border_margin)
    )
    frame_res = render_title_frame(spec.frame_name, palette)
    ornaments_layer = render_ornaments_layer(list(spec.ornament_specs))
    typography_layer = render_typography_layer(
        title=spec.title,
        authors=spec.authors,
        subtitle=spec.subtitle,
        publisher=spec.publisher,
        safe_text_box=frame_res.safe_text_box,
        palette=palette,
        font_choice=spec.font_choice,
        default_latin_font=spec.default_latin_font,
        default_tamil_font=spec.default_tamil_font,
        fonts_dir=fonts_dir,
    )

    svg = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" '
        f'viewBox="0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}">\n'
        f"<defs>\n{defs}\n</defs>\n"
        f"{bg_layer}\n"
        f"{border_layer}\n"
        f"{ornaments_layer}\n"
        f"{frame_res.svg_markup}\n"
        f"{typography_layer}\n"
        "</svg>\n"
    )
    etree.fromstring(svg.encode("utf-8"))
    return svg


def render_cover_png(
    svg_str: str,
    *,
    width: int = CANVAS_WIDTH,
    height: int = CANVAS_HEIGHT,
    fonts_dir: Path | None = None,
) -> bytes:
    """Rasterize SVG markup to PNG bytes via resvg-py using bundled offline fonts."""
    font_dir = _resolve_font_dir(fonts_dir)
    return bytes(
        resvg_py.svg_to_bytes(
            svg_string=svg_str,
            width=width,
            height=height,
            skip_system_fonts=True,
            font_dirs=[str(font_dir)],
            shape_rendering="geometric_precision",
            text_rendering="optimize_legibility",
        )
    )


def render_spec(
    spec: CoverDesignSpec,
    *,
    width: int = CANVAS_WIDTH,
    height: int = CANVAS_HEIGHT,
    fonts_dir: Path | None = None,
) -> CoverResult:
    """Render both SVG and PNG from an existing CoverDesignSpec."""
    svg_str = render_cover_svg(spec, fonts_dir=fonts_dir)
    png_bytes = render_cover_png(svg_str, width=width, height=height, fonts_dir=fonts_dir)
    return CoverResult(png_bytes=png_bytes, svg_str=svg_str, spec=spec, width=width, height=height)


def generate_cover(
    config: CoverConfig,
    *,
    width: int = CANVAS_WIDTH,
    height: int = CANVAS_HEIGHT,
    fonts_dir: Path | None = None,
) -> CoverResult:
    """Generate a complete classic book cover (1600x2560 PNG + vector SVG + spec)."""
    engine = CoverDesignEngine()
    spec = engine.generate_spec(config)
    return render_spec(spec, width=width, height=height, fonts_dir=fonts_dir)


def export_ornament_assets(
    spec: CoverDesignSpec,
    out_dir: Path,
    *,
    fonts_dir: Path | None = None,
) -> list[Path]:
    """Export transparent SVG and RGBA PNG ornamental layers (border, ornaments, frame, motif)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    palette = resolve_palette(spec.palette_name)
    font_dir = _resolve_font_dir(fonts_dir)

    assets: list[tuple[str, str, int, int]] = [
        (
            "border",
            build_border_svg(
                BorderSpec(style=spec.border_name, margin_x=spec.border_margin, margin_y=spec.border_margin),
                palette,
            ),
            CANVAS_WIDTH,
            CANVAS_HEIGHT,
        ),
        (
            "ornaments",
            build_ornaments_svg(list(spec.ornament_specs), palette),
            CANVAS_WIDTH,
            CANVAS_HEIGHT,
        ),
        (
            "frame",
            build_frame_svg(spec.frame_name, palette),
            CANVAS_WIDTH,
            CANVAS_HEIGHT,
        ),
        (
            f"motif_{spec.ornament_kind}",
            build_single_ornament_svg(spec.ornament_kind, palette, size=512),
            512,
            512,
        ),
    ]

    written: list[Path] = []
    for stem, svg_str, w, h in assets:
        etree.fromstring(svg_str.encode("utf-8"))
        svg_path = out_dir / f"{stem}.svg"
        png_path = out_dir / f"{stem}.png"
        svg_path.write_text(svg_str, encoding="utf-8")
        png_bytes = resvg_py.svg_to_bytes(
            svg_string=svg_str,
            width=w,
            height=h,
            skip_system_fonts=True,
            font_dirs=[str(font_dir)],
            shape_rendering="geometric_precision",
        )
        png_path.write_bytes(bytes(png_bytes))
        written.extend([svg_path, png_path])
    return written
