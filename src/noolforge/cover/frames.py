"""Central title frame / plaque SVG generators with safe text and exclusion bounds."""

from __future__ import annotations

from dataclasses import dataclass

from noolforge.cover.palette import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    CENTER_X,
    CENTER_Y,
    FoilPalette,
    build_foil_defs,
    normalize_key,
)

FRAME_STYLES: tuple[str, ...] = (
    "horizontal_nameplate",
    "ornate_plaque",
    "arched_frame",
    "oval_medallion",
    "decorative_panel",
    "minimal_inset",
)


@dataclass(frozen=True)
class TitleFrameResult:
    """Rendered SVG plaque plus text layout box and ornament exclusion zone."""

    style: str
    svg_markup: str
    safe_text_box: tuple[float, float, float, float]  # (x, y, width, height)
    exclusion_box: tuple[float, float, float, float]  # (x1, y1, x2, y2)


def resolve_frame_style(name: str) -> str:
    """Resolve central title frame style case-insensitively."""
    key = normalize_key(name)
    if key in FRAME_STYLES:
        return key
    raise ValueError(f"Unknown frame style '{name}'. Available: {', '.join(FRAME_STYLES)}")


def _render_horizontal_nameplate(palette: FoilPalette) -> TitleFrameResult:
    x1, y1, w, h = 230.0, 740.0, 1140.0, 1020.0
    x2, y2 = x1 + w, y1 + h
    n = 28.0
    outer_path = (
        f"M {x1 + n:.1f},{y1:.1f} L {x2 - n:.1f},{y1:.1f} L {x2:.1f},{y1 + n:.1f} "
        f"L {x2:.1f},{y2 - n:.1f} L {x2 - n:.1f},{y2:.1f} L {x1 + n:.1f},{y2:.1f} "
        f"L {x1:.1f},{y2 - n:.1f} L {x1:.1f},{y1 + n:.1f} Z"
    )
    svg = f"""<g id="layer-frame">
  <path d="{outer_path}" fill="none" stroke="#000000" stroke-opacity="0.42" stroke-width="11"/>
  <path d="{outer_path}" fill="{palette.scrim}" fill-opacity="0.56" stroke="url(#foil-grad)" stroke-width="5"/>
  <rect x="{x1 + 18:.1f}" y="{y1 + 18:.1f}" width="{w - 36:.1f}" height="{h - 36:.1f}" rx="8" fill="none" stroke="url(#foil-soft)" stroke-width="2.2"/>
  <circle cx="{x1 + 30:.1f}" cy="{y1 + 30:.1f}" r="5" fill="url(#foil-grad)"/>
  <circle cx="{x2 - 30:.1f}" cy="{y1 + 30:.1f}" r="5" fill="url(#foil-grad)"/>
  <circle cx="{x1 + 30:.1f}" cy="{y2 - 30:.1f}" r="5" fill="url(#foil-grad)"/>
  <circle cx="{x2 - 30:.1f}" cy="{y2 - 30:.1f}" r="5" fill="url(#foil-grad)"/>
</g>"""
    return TitleFrameResult(
        style="horizontal_nameplate",
        svg_markup=svg,
        safe_text_box=(x1 + 70.0, y1 + 80.0, w - 140.0, h - 160.0),
        exclusion_box=(x1 - 24.0, y1 - 24.0, x2 + 24.0, y2 + 24.0),
    )


def _render_ornate_plaque(palette: FoilPalette) -> TitleFrameResult:
    x1, y1, x2, y2 = 235.0, 710.0, 1365.0, 1810.0
    cx = CENTER_X
    # Baroque scalloped cartouche path
    d = (
        f"M {cx},{y1 - 34:.1f} "
        f"C {cx + 120},{y1 - 34:.1f} {cx + 180},{y1 + 26:.1f} {x2 - 90},{y1 + 20:.1f} "
        f"C {x2 - 20},{y1 + 16:.1f} {x2 + 12},{y1 + 78:.1f} {x2 - 8},{y1 + 148:.1f} "
        f"L {x2 - 8},{y2 - 148:.1f} "
        f"C {x2 + 12},{y2 - 78:.1f} {x2 - 20},{y2 - 16:.1f} {x2 - 90},{y2 - 20:.1f} "
        f"C {cx + 180},{y2 - 26:.1f} {cx + 120},{y2 + 34:.1f} {cx},{y2 + 34:.1f} "
        f"C {cx - 120},{y2 + 34:.1f} {cx - 180},{y2 - 26:.1f} {x1 + 90},{y2 - 20:.1f} "
        f"C {x1 + 20},{y2 - 16:.1f} {x1 - 12},{y2 - 78:.1f} {x1 + 8},{y2 - 148:.1f} "
        f"L {x1 + 8},{y1 + 148:.1f} "
        f"C {x1 - 12},{y1 + 78:.1f} {x1 + 20},{y1 + 16:.1f} {x1 + 90},{y1 + 20:.1f} "
        f"C {cx - 180},{y1 + 26:.1f} {cx - 120},{y1 - 34:.1f} {cx},{y1 - 34:.1f} Z"
    )
    svg = f"""<g id="layer-frame">
  <path d="{d}" fill="none" stroke="#000000" stroke-opacity="0.42" stroke-width="11"/>
  <path d="{d}" fill="{palette.scrim}" fill-opacity="0.58" stroke="url(#foil-grad)" stroke-width="5.2"/>
  <rect x="{x1 + 42:.1f}" y="{y1 + 48:.1f}" width="{x2 - x1 - 84:.1f}" height="{y2 - y1 - 96:.1f}" rx="28" fill="none" stroke="url(#foil-soft)" stroke-width="2.2"/>
  <polygon points="{cx},{y1 - 52:.1f} {cx + 12},{y1 - 34:.1f} {cx},{y1 - 16:.1f} {cx - 12},{y1 - 34:.1f}" fill="url(#foil-grad)"/>
  <polygon points="{cx},{y2 + 16:.1f} {cx + 12},{y2 + 34:.1f} {cx},{y2 + 52:.1f} {cx - 12},{y2 + 34:.1f}" fill="url(#foil-grad)"/>
</g>"""
    return TitleFrameResult(
        style="ornate_plaque",
        svg_markup=svg,
        safe_text_box=(x1 + 88.0, y1 + 100.0, x2 - x1 - 176.0, y2 - y1 - 200.0),
        exclusion_box=(x1 - 28.0, y1 - 62.0, x2 + 28.0, y2 + 62.0),
    )


def _render_arched_frame(palette: FoilPalette) -> TitleFrameResult:
    x1, x2 = 240.0, 1360.0
    apex_y, shoulder_y, base_y = 580.0, 860.0, 1940.0
    cx = CENTER_X
    outer_d = (
        f"M {x1},{base_y} L {x1},{shoulder_y} "
        f"Q {x1},{apex_y + 110:.1f} {cx},{apex_y} "
        f"Q {x2},{apex_y + 110:.1f} {x2},{shoulder_y} "
        f"L {x2},{base_y} Z"
    )
    ix1, ix2 = x1 + 24.0, x2 - 24.0
    inner_d = (
        f"M {ix1},{base_y - 24:.1f} L {ix1},{shoulder_y + 8:.1f} "
        f"Q {ix1},{apex_y + 128:.1f} {cx},{apex_y + 28:.1f} "
        f"Q {ix2},{apex_y + 128:.1f} {ix2},{shoulder_y + 8:.1f} "
        f"L {ix2},{base_y - 24:.1f} Z"
    )
    svg = f"""<g id="layer-frame">
  <path d="{outer_d}" fill="none" stroke="#000000" stroke-opacity="0.42" stroke-width="11"/>
  <path d="{outer_d}" fill="{palette.scrim}" fill-opacity="0.54" stroke="url(#foil-grad)" stroke-width="5.4"/>
  <path d="{inner_d}" fill="none" stroke="url(#foil-soft)" stroke-width="2.2"/>
  <circle cx="{cx}" cy="{apex_y - 24:.1f}" r="10" fill="url(#foil-grad)"/>
  <line x1="{x1 + 36:.1f}" y1="{base_y - 54:.1f}" x2="{x2 - 36:.1f}" y2="{base_y - 54:.1f}" stroke="url(#foil-soft)" stroke-width="1.6"/>
</g>"""
    return TitleFrameResult(
        style="arched_frame",
        svg_markup=svg,
        safe_text_box=(x1 + 96.0, shoulder_y - 40.0, x2 - x1 - 192.0, base_y - shoulder_y - 70.0),
        exclusion_box=(x1 - 24.0, apex_y - 48.0, x2 + 24.0, base_y + 24.0),
    )


def _render_oval_medallion(palette: FoilPalette) -> TitleFrameResult:
    cx, cy = CENTER_X, 1250.0
    rx, ry = 550.0, 680.0
    svg = f"""<g id="layer-frame">
  <ellipse cx="{cx}" cy="{cy}" rx="{rx:.1f}" ry="{ry:.1f}" fill="none" stroke="#000000" stroke-opacity="0.42" stroke-width="11"/>
  <ellipse cx="{cx}" cy="{cy}" rx="{rx:.1f}" ry="{ry:.1f}" fill="{palette.scrim}" fill-opacity="0.58" stroke="url(#foil-grad)" stroke-width="5.6"/>
  <ellipse cx="{cx}" cy="{cy}" rx="{rx - 22:.1f}" ry="{ry - 24:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="2.4"/>
  <ellipse cx="{cx}" cy="{cy}" rx="{rx - 38:.1f}" ry="{ry - 42:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="1.3" stroke-dasharray="8,8"/>
  <circle cx="{cx}" cy="{cy - ry - 18:.1f}" r="8" fill="url(#foil-grad)"/>
  <circle cx="{cx}" cy="{cy + ry + 18:.1f}" r="8" fill="url(#foil-grad)"/>
</g>"""
    # Inscribed rectangle inside ellipse with generous padding
    box_w, box_h = 740.0, 880.0
    return TitleFrameResult(
        style="oval_medallion",
        svg_markup=svg,
        safe_text_box=(cx - box_w / 2.0, cy - box_h / 2.0, box_w, box_h),
        exclusion_box=(cx - rx - 24.0, cy - ry - 36.0, cx + rx + 24.0, cy + ry + 36.0),
    )


def _render_decorative_panel(palette: FoilPalette) -> TitleFrameResult:
    x1, y1, w, h = 230.0, 440.0, 1140.0, 1680.0
    x2, y2 = x1 + w, y1 + h
    svg = f"""<g id="layer-frame">
  <rect x="{x1:.1f}" y="{y1:.1f}" width="{w:.1f}" height="{h:.1f}" rx="12" fill="none" stroke="#000000" stroke-opacity="0.40" stroke-width="10"/>
  <rect x="{x1:.1f}" y="{y1:.1f}" width="{w:.1f}" height="{h:.1f}" rx="12" fill="{palette.scrim}" fill-opacity="0.46" stroke="url(#foil-grad)" stroke-width="4.4"/>
  <rect x="{x1 + 20:.1f}" y="{y1 + 20:.1f}" width="{w - 40:.1f}" height="{h - 40:.1f}" rx="8" fill="none" stroke="url(#foil-soft)" stroke-width="2.0"/>
  <line x1="{x1 + 60:.1f}" y1="{y1 + 140:.1f}" x2="{x2 - 60:.1f}" y2="{y1 + 140:.1f}" stroke="url(#foil-soft)" stroke-width="1.8" opacity="0.8"/>
  <line x1="{x1 + 60:.1f}" y1="{y2 - 140:.1f}" x2="{x2 - 60:.1f}" y2="{y2 - 140:.1f}" stroke="url(#foil-soft)" stroke-width="1.8" opacity="0.8"/>
</g>"""
    return TitleFrameResult(
        style="decorative_panel",
        svg_markup=svg,
        safe_text_box=(x1 + 85.0, y1 + 210.0, w - 170.0, h - 420.0),
        exclusion_box=(x1 - 24.0, y1 - 24.0, x2 + 24.0, y2 + 24.0),
    )


def _render_minimal_inset(palette: FoilPalette) -> TitleFrameResult:
    x1, x2 = 270.0, 1330.0
    top_y, bot_y = 780.0, 1740.0
    cx = CENTER_X
    svg = f"""<g id="layer-frame">
  <line x1="{x1:.1f}" y1="{top_y:.1f}" x2="{x2:.1f}" y2="{top_y:.1f}" stroke="url(#foil-grad)" stroke-width="3.2"/>
  <line x1="{x1 + 110:.1f}" y1="{top_y + 14:.1f}" x2="{x2 - 110:.1f}" y2="{top_y + 14:.1f}" stroke="url(#foil-soft)" stroke-width="1.4"/>
  <polygon points="{cx},{top_y - 10:.1f} {cx + 12},{top_y:.1f} {cx},{top_y + 10:.1f} {cx - 12},{top_y:.1f}" fill="url(#foil-grad)"/>
  <line x1="{x1 + 110:.1f}" y1="{bot_y - 14:.1f}" x2="{x2 - 110:.1f}" y2="{bot_y - 14:.1f}" stroke="url(#foil-soft)" stroke-width="1.4"/>
  <line x1="{x1:.1f}" y1="{bot_y:.1f}" x2="{x2:.1f}" y2="{bot_y:.1f}" stroke="url(#foil-grad)" stroke-width="3.2"/>
  <polygon points="{cx},{bot_y - 10:.1f} {cx + 12},{bot_y:.1f} {cx},{bot_y + 10:.1f} {cx - 12},{bot_y:.1f}" fill="url(#foil-grad)"/>
</g>"""
    return TitleFrameResult(
        style="minimal_inset",
        svg_markup=svg,
        safe_text_box=(x1 + 30.0, top_y + 60.0, x2 - x1 - 60.0, bot_y - top_y - 120.0),
        exclusion_box=(x1 - 24.0, top_y - 24.0, x2 + 24.0, bot_y + 24.0),
    )


_FRAME_RENDERERS = {
    "horizontal_nameplate": _render_horizontal_nameplate,
    "ornate_plaque": _render_ornate_plaque,
    "arched_frame": _render_arched_frame,
    "oval_medallion": _render_oval_medallion,
    "decorative_panel": _render_decorative_panel,
    "minimal_inset": _render_minimal_inset,
}


def render_title_frame(style: str, palette: FoilPalette) -> TitleFrameResult:
    """Render one of the 6 central title frame plaques and return safe/exclusion boxes."""
    resolved = resolve_frame_style(style)
    return _FRAME_RENDERERS[resolved](palette)


def build_frame_svg(style: str, palette: FoilPalette) -> str:
    """Build a standalone transparent-background SVG containing only the title frame."""
    defs = build_foil_defs(palette)
    res = render_title_frame(style, palette)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" '
        f'viewBox="0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}">\n'
        f"<defs>\n{defs}\n</defs>\n"
        f"{res.svg_markup}\n"
        "</svg>\n"
    )
