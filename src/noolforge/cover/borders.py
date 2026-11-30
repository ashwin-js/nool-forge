"""Reusable SVG border and corner frame generators for classic book covers."""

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

BORDER_STYLES: tuple[str, ...] = (
    "victorian_double",
    "floral_ornamental",
    "gothic_frame",
    "art_nouveau",
    "geometric_gold",
    "intricate_corners",
    "symmetrical_scrollwork",
    "double_triple_gold",
)


@dataclass(frozen=True)
class BorderSpec:
    """Configuration for rendering one of the 8 SVG border frames."""

    style: str
    margin_x: float = 104.0
    margin_y: float = 104.0
    stroke_scale: float = 1.0


def resolve_border_style(name: str) -> str:
    """Resolve border style identifier case-insensitively."""
    key = normalize_key(name)
    if key in BORDER_STYLES:
        return key
    raise ValueError(f"Unknown border style '{name}'. Available: {', '.join(BORDER_STYLES)}")


def _mirror_4_quadrants(top_left_markup: str) -> str:
    """Reflect a top-left SVG snippet cleanly into all four cover corners."""
    w2 = CANVAS_WIDTH
    h2 = CANVAS_HEIGHT
    return "\n".join(
        [
            f'  <g>{top_left_markup}</g>',
            f'  <g transform="translate({w2}, 0) scale(-1, 1)">{top_left_markup}</g>',
            f'  <g transform="translate(0, {h2}) scale(1, -1)">{top_left_markup}</g>',
            f'  <g transform="translate({w2}, {h2}) scale(-1, -1)">{top_left_markup}</g>',
        ]
    )


def _mirror_top_bottom(top_markup: str) -> str:
    """Reflect a top-edge motif symmetrically onto the bottom edge."""
    return "\n".join(
        [
            f'  <g>{top_markup}</g>',
            f'  <g transform="translate(0, {CANVAS_HEIGHT}) scale(1, -1)">{top_markup}</g>',
        ]
    )


def _mirror_left_right(left_markup: str) -> str:
    """Reflect a left-edge motif symmetrically onto the right edge."""
    return "\n".join(
        [
            f'  <g>{left_markup}</g>',
            f'  <g transform="translate({CANVAS_WIDTH}, 0) scale(-1, 1)">{left_markup}</g>',
        ]
    )


def _notched_rect_path(x1: float, y1: float, x2: float, y2: float, notch: float) -> str:
    """Build an indented Victorian corner rectangle path."""
    n = notch
    return (
        f"M {x1 + n:.1f},{y1:.1f} L {x2 - n:.1f},{y1:.1f} "
        f"A {n:.1f},{n:.1f} 0 0 0 {x2:.1f},{y1 + n:.1f} "
        f"L {x2:.1f},{y2 - n:.1f} "
        f"A {n:.1f},{n:.1f} 0 0 0 {x2 - n:.1f},{y2:.1f} "
        f"L {x1 + n:.1f},{y2:.1f} "
        f"A {n:.1f},{n:.1f} 0 0 0 {x1:.1f},{y2 - n:.1f} "
        f"L {x1:.1f},{y1 + n:.1f} "
        f"A {n:.1f},{n:.1f} 0 0 0 {x1 + n:.1f},{y1:.1f} Z"
    )


def _render_victorian_double(mx: float, my: float, s: float) -> str:
    x1, y1, x2, y2 = mx, my, CANVAS_WIDTH - mx, CANVAS_HEIGHT - my
    ix1, iy1, ix2, iy2 = x1 + 26, y1 + 26, x2 - 26, y2 - 26
    outer_p = _notched_rect_path(x1, y1, x2, y2, 34)
    inner_p = _notched_rect_path(ix1, iy1, ix2, iy2, 22)
    corner = (
        f'<circle cx="{x1 + 22:.1f}" cy="{y1 + 22:.1f}" r="9" fill="url(#foil-grad)"/>'
        f'<circle cx="{x1 + 22:.1f}" cy="{y1 + 22:.1f}" r="16" fill="none" stroke="url(#foil-soft)" stroke-width="{2.0 * s:.2f}"/>'
        f'<path d="M {x1 + 48:.1f},{y1 + 14:.1f} Q {x1 + 88:.1f},{y1 + 14:.1f} {x1 + 108:.1f},{y1 + 36:.1f} '
        f'M {x1 + 14:.1f},{y1 + 48:.1f} Q {x1 + 14:.1f},{y1 + 88:.1f} {x1 + 36:.1f},{y1 + 108:.1f}" '
        f'fill="none" stroke="url(#foil-soft)" stroke-width="{2.2 * s:.2f}" stroke-linecap="round"/>'
    )
    diamond = (
        f'<polygon points="{CENTER_X},{y1 - 8:.1f} {CENTER_X + 10},{y1:.1f} '
        f'{CENTER_X},{y1 + 8:.1f} {CENTER_X - 10},{y1:.1f}" fill="url(#foil-grad)"/>'
    )
    return "\n".join(
        [
            f'  <path d="{outer_p}" fill="none" stroke="url(#foil-grad)" stroke-width="{6.0 * s:.2f}"/>',
            f'  <path d="{inner_p}" fill="none" stroke="url(#foil-soft)" stroke-width="{2.2 * s:.2f}"/>',
            _mirror_4_quadrants(corner),
            _mirror_top_bottom(diamond),
        ]
    )


def _render_floral_ornamental(mx: float, my: float, s: float) -> str:
    x1, y1, x2, y2 = mx, my, CANVAS_WIDTH - mx, CANVAS_HEIGHT - my
    ix1, iy1, ix2, iy2 = x1 + 32, y1 + 32, x2 - 32, y2 - 32
    corner_floral = (
        f'<path d="M {x1 + 8:.1f},{y1 + 165:.1f} C {x1 + 8:.1f},{y1 + 78:.1f} {x1 + 78:.1f},{y1 + 8:.1f} {x1 + 165:.1f},{y1 + 8:.1f}" '
        f'fill="none" stroke="url(#foil-grad)" stroke-width="{3.2 * s:.2f}"/>'
        f'<path d="M {x1 + 24:.1f},{y1 + 24:.1f} C {x1 + 72:.1f},{y1 + 22:.1f} {x1 + 98:.1f},{y1 + 56:.1f} {x1 + 66:.1f},{y1 + 72:.1f} '
        f'C {x1 + 42:.1f},{y1 + 82:.1f} {x1 + 22:.1f},{y1 + 58:.1f} {x1 + 24:.1f},{y1 + 24:.1f} Z" '
        f'fill="url(#foil-soft)" opacity="0.88"/>'
        f'<path d="M {x1 + 96:.1f},{y1 + 18:.1f} Q {x1 + 124:.1f},{y1 + 4:.1f} {x1 + 148:.1f},{y1 + 24:.1f} '
        f'Q {x1 + 122:.1f},{y1 + 40:.1f} {x1 + 96:.1f},{y1 + 18:.1f} Z" fill="url(#foil-grad)"/>'
        f'<path d="M {x1 + 18:.1f},{y1 + 96:.1f} Q {x1 + 4:.1f},{y1 + 124:.1f} {x1 + 24:.1f},{y1 + 148:.1f} '
        f'Q {x1 + 40:.1f},{y1 + 122:.1f} {x1 + 18:.1f},{y1 + 96:.1f} Z" fill="url(#foil-grad)"/>'
        f'<circle cx="{x1 + 178:.1f}" cy="{y1 + 16:.1f}" r="5.5" fill="url(#foil-grad)"/>'
        f'<circle cx="{x1 + 16:.1f}" cy="{y1 + 178:.1f}" r="5.5" fill="url(#foil-grad)"/>'
    )
    # Periodic floral buds along top/bottom and side rails
    buds_top = []
    for dx in (-360, -240, -120, 0, 120, 240, 360):
        px = CENTER_X + dx
        buds_top.append(
            f'<path d="M {px - 16:.1f},{y1 + 16:.1f} Q {px:.1f},{y1 + 2:.1f} {px + 16:.1f},{y1 + 16:.1f} '
            f'Q {px:.1f},{y1 + 30:.1f} {px - 16:.1f},{y1 + 16:.1f} Z" fill="url(#foil-soft)" opacity="0.85"/>'
        )
    buds_side = []
    for dy in (-780, -520, -260, 0, 260, 520, 780):
        py = CENTER_Y + dy
        buds_side.append(
            f'<path d="M {x1 + 16:.1f},{py - 16:.1f} Q {x1 + 2:.1f},{py:.1f} {x1 + 16:.1f},{py + 16:.1f} '
            f'Q {x1 + 30:.1f},{py:.1f} {x1 + 16:.1f},{py - 16:.1f} Z" fill="url(#foil-soft)" opacity="0.85"/>'
        )
    return "\n".join(
        [
            f'  <rect x="{x1:.1f}" y="{y1:.1f}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}" rx="8" fill="none" stroke="url(#foil-grad)" stroke-width="{5.2 * s:.2f}"/>',
            f'  <rect x="{ix1:.1f}" y="{iy1:.1f}" width="{ix2 - ix1:.1f}" height="{iy2 - iy1:.1f}" rx="4" fill="none" stroke="url(#foil-soft)" stroke-width="{2.2 * s:.2f}"/>',
            _mirror_4_quadrants(corner_floral),
            _mirror_top_bottom("".join(buds_top)),
            _mirror_left_right("".join(buds_side)),
        ]
    )


def _render_gothic_frame(mx: float, my: float, s: float) -> str:
    x1, y1, x2, y2 = mx, my, CANVAS_WIDTH - mx, CANVAS_HEIGHT - my
    ix1, iy1, ix2, iy2 = x1 + 28, y1 + 28, x2 - 28, y2 - 28
    # Pointed lancet outer arch crest on top & bottom
    corner_gothic = (
        f'<polygon points="{x1:.1f},{y1:.1f} {x1 + 48:.1f},{y1:.1f} {x1 + 28:.1f},{y1 + 28:.1f} {x1:.1f},{y1 + 48:.1f}" '
        f'fill="none" stroke="url(#foil-grad)" stroke-width="{3.0 * s:.2f}"/>'
        f'<circle cx="{x1 + 30:.1f}" cy="{y1 + 30:.1f}" r="14" fill="none" stroke="url(#foil-grad)" stroke-width="{2.4 * s:.2f}"/>'
        f'<circle cx="{x1 + 30:.1f}" cy="{y1 + 30:.1f}" r="5" fill="url(#foil-grad)"/>'
        f'<path d="M {x1 + 54:.1f},{y1 + 14:.1f} L {x1 + 124:.1f},{y1 + 14:.1f} L {x1 + 104:.1f},{y1 + 28:.1f} '
        f'M {x1 + 14:.1f},{y1 + 54:.1f} L {x1 + 14:.1f},{y1 + 124:.1f} L {x1 + 28:.1f},{y1 + 104:.1f}" '
        f'fill="none" stroke="url(#foil-soft)" stroke-width="{2.4 * s:.2f}"/>'
    )
    arch_crest = (
        f'<path d="M {CENTER_X - 180:.1f},{iy1:.1f} Q {CENTER_X - 70:.1f},{y1 - 24:.1f} {CENTER_X:.1f},{y1 - 42:.1f} '
        f'Q {CENTER_X + 70:.1f},{y1 - 24:.1f} {CENTER_X + 180:.1f},{iy1:.1f}" '
        f'fill="none" stroke="url(#foil-grad)" stroke-width="{3.6 * s:.2f}"/>'
        f'<polygon points="{CENTER_X},{y1 - 54:.1f} {CENTER_X + 10},{y1 - 36:.1f} '
        f'{CENTER_X},{y1 - 18:.1f} {CENTER_X - 10},{y1 - 36:.1f}" fill="url(#foil-grad)"/>'
    )
    return "\n".join(
        [
            f'  <rect x="{x1:.1f}" y="{y1:.1f}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}" fill="none" stroke="url(#foil-grad)" stroke-width="{5.6 * s:.2f}"/>',
            f'  <rect x="{ix1:.1f}" y="{iy1:.1f}" width="{ix2 - ix1:.1f}" height="{iy2 - iy1:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="{2.2 * s:.2f}"/>',
            _mirror_4_quadrants(corner_gothic),
            _mirror_top_bottom(arch_crest),
        ]
    )


def _render_art_nouveau(mx: float, my: float, s: float) -> str:
    x1, y1, x2, y2 = mx, my, CANVAS_WIDTH - mx, CANVAS_HEIGHT - my
    ix1, iy1, ix2, iy2 = x1 + 26, y1 + 26, x2 - 26, y2 - 26
    whiplash_corner = (
        f'<path d="M {x1 + 12:.1f},{y1 + 210:.1f} C {x1 + 10:.1f},{y1 + 88:.1f} {x1 + 42:.1f},{y1 + 22:.1f} '
        f'{x1 + 110:.1f},{y1 + 22:.1f} C {x1 + 150:.1f},{y1 + 22:.1f} {x1 + 142:.1f},{y1 + 66:.1f} '
        f'{x1 + 102:.1f},{y1 + 62:.1f} C {x1 + 66:.1f},{y1 + 58:.1f} {x1 + 56:.1f},{y1 + 104:.1f} '
        f'{x1 + 36:.1f},{y1 + 170:.1f}" fill="none" stroke="url(#foil-grad)" stroke-width="{3.4 * s:.2f}" stroke-linecap="round"/>'
        f'<path d="M {x1 + 210:.1f},{y1 + 12:.1f} C {x1 + 88:.1f},{y1 + 10:.1f} {x1 + 22:.1f},{y1 + 42:.1f} '
        f'{x1 + 22:.1f},{y1 + 110:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="{2.4 * s:.2f}" stroke-linecap="round"/>'
        f'<circle cx="{x1 + 106:.1f}" cy="{y1 + 44:.1f}" r="7" fill="url(#foil-grad)"/>'
    )
    center_wave = (
        f'<path d="M {CENTER_X - 240:.1f},{iy1:.1f} C {CENTER_X - 110:.1f},{iy1:.1f} {CENTER_X - 65:.1f},{y1 - 24:.1f} '
        f'{CENTER_X:.1f},{y1 - 24:.1f} C {CENTER_X + 65:.1f},{y1 - 24:.1f} {CENTER_X + 110:.1f},{iy1:.1f} '
        f'{CENTER_X + 240:.1f},{iy1:.1f}" fill="none" stroke="url(#foil-grad)" stroke-width="{3.2 * s:.2f}"/>'
    )
    return "\n".join(
        [
            f'  <rect x="{x1:.1f}" y="{y1:.1f}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}" rx="56" fill="none" stroke="url(#foil-grad)" stroke-width="{4.8 * s:.2f}"/>',
            f'  <rect x="{ix1:.1f}" y="{iy1:.1f}" width="{ix2 - ix1:.1f}" height="{iy2 - iy1:.1f}" rx="42" fill="none" stroke="url(#foil-soft)" stroke-width="{2.2 * s:.2f}"/>',
            _mirror_4_quadrants(whiplash_corner),
            _mirror_top_bottom(center_wave),
        ]
    )


def _render_geometric_gold(mx: float, my: float, s: float) -> str:
    x1, y1, x2, y2 = mx, my, CANVAS_WIDTH - mx, CANVAS_HEIGHT - my
    ix1, iy1, ix2, iy2 = x1 + 28, y1 + 28, x2 - 28, y2 - 28
    stepped_corner = (
        f'<path d="M {x1:.1f},{y1 + 120:.1f} L {x1 + 46:.1f},{y1 + 120:.1f} L {x1 + 46:.1f},{y1 + 46:.1f} '
        f'L {x1 + 120:.1f},{y1 + 46:.1f} L {x1 + 120:.1f},{y1:.1f}" '
        f'fill="none" stroke="url(#foil-grad)" stroke-width="{3.2 * s:.2f}"/>'
        f'<rect x="{x1 + 14:.1f}" y="{y1 + 14:.1f}" width="22" height="22" fill="none" stroke="url(#foil-grad)" stroke-width="{2.4 * s:.2f}"/>'
        f'<polygon points="{x1 + 25:.1f},{y1 + 18:.1f} {x1 + 32:.1f},{y1 + 25:.1f} '
        f'{x1 + 25:.1f},{y1 + 32:.1f} {x1 + 18:.1f},{y1 + 25:.1f}" fill="url(#foil-grad)"/>'
    )
    rail_ticks = (
        f'<polygon points="{CENTER_X},{y1 + 4:.1f} {CENTER_X + 14},{y1 + 14:.1f} '
        f'{CENTER_X},{y1 + 24:.1f} {CENTER_X - 14},{y1 + 14:.1f}" fill="url(#foil-grad)"/>'
    )
    return "\n".join(
        [
            f'  <rect x="{x1:.1f}" y="{y1:.1f}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}" fill="none" stroke="url(#foil-grad)" stroke-width="{5.2 * s:.2f}"/>',
            f'  <rect x="{x1 + 14:.1f}" y="{y1 + 14:.1f}" width="{x2 - x1 - 28:.1f}" height="{y2 - y1 - 28:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="{1.6 * s:.2f}"/>',
            f'  <rect x="{ix1:.1f}" y="{iy1:.1f}" width="{ix2 - ix1:.1f}" height="{iy2 - iy1:.1f}" fill="none" stroke="url(#foil-grad)" stroke-width="{2.4 * s:.2f}"/>',
            _mirror_4_quadrants(stepped_corner),
            _mirror_top_bottom(rail_ticks),
        ]
    )


def _render_intricate_corners(mx: float, my: float, s: float) -> str:
    x1, y1, x2, y2 = mx, my, CANVAS_WIDTH - mx, CANVAS_HEIGHT - my
    ix1, iy1, ix2, iy2 = x1 + 24, y1 + 24, x2 - 24, y2 - 24
    filigree = (
        f'<path d="M {x1 + 10:.1f},{y1 + 210:.1f} L {x1 + 10:.1f},{y1 + 10:.1f} L {x1 + 210:.1f},{y1 + 10:.1f}" '
        f'fill="none" stroke="url(#foil-grad)" stroke-width="{3.6 * s:.2f}"/>'
        f'<path d="M {x1 + 24:.1f},{y1 + 165:.1f} C {x1 + 65:.1f},{y1 + 145:.1f} {x1 + 65:.1f},{y1 + 92:.1f} {x1 + 32:.1f},{y1 + 88:.1f} '
        f'C {x1 + 78:.1f},{y1 + 82:.1f} {x1 + 82:.1f},{y1 + 78:.1f} {x1 + 88:.1f},{y1 + 32:.1f} '
        f'C {x1 + 92:.1f},{y1 + 65:.1f} {x1 + 145:.1f},{y1 + 65:.1f} {x1 + 165:.1f},{y1 + 24:.1f}" '
        f'fill="none" stroke="url(#foil-grad)" stroke-width="{2.4 * s:.2f}"/>'
        f'<circle cx="{x1 + 52:.1f}" cy="{y1 + 52:.1f}" r="18" fill="none" stroke="url(#foil-soft)" stroke-width="{2.0 * s:.2f}"/>'
        f'<circle cx="{x1 + 52:.1f}" cy="{y1 + 52:.1f}" r="7" fill="url(#foil-grad)"/>'
        f'<circle cx="{x1 + 180:.1f}" cy="{y1 + 24:.1f}" r="5" fill="url(#foil-grad)"/>'
        f'<circle cx="{x1 + 24:.1f}" cy="{y1 + 180:.1f}" r="5" fill="url(#foil-grad)"/>'
    )
    return "\n".join(
        [
            f'  <rect x="{x1:.1f}" y="{y1:.1f}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}" fill="none" stroke="url(#foil-grad)" stroke-width="{4.8 * s:.2f}"/>',
            f'  <rect x="{x1 + 12:.1f}" y="{y1 + 12:.1f}" width="{x2 - x1 - 24:.1f}" height="{y2 - y1 - 24:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="{1.6 * s:.2f}"/>',
            f'  <rect x="{ix1:.1f}" y="{iy1:.1f}" width="{ix2 - ix1:.1f}" height="{iy2 - iy1:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="{2.2 * s:.2f}"/>',
            _mirror_4_quadrants(filigree),
        ]
    )


def _render_symmetrical_scrollwork(mx: float, my: float, s: float) -> str:
    x1, y1, x2, y2 = mx, my, CANVAS_WIDTH - mx, CANVAS_HEIGHT - my
    ix1, iy1, ix2, iy2 = x1 + 30, y1 + 30, x2 - 30, y2 - 30
    scroll_corner = (
        f'<path d="M {x1 + 16:.1f},{y1 + 148:.1f} C {x1 + 60:.1f},{y1 + 148:.1f} {x1 + 78:.1f},{y1 + 108:.1f} {x1 + 52:.1f},{y1 + 92:.1f} '
        f'C {x1 + 30:.1f},{y1 + 78:.1f} {x1 + 24:.1f},{y1 + 36:.1f} {x1 + 58:.1f},{y1 + 30:.1f} '
        f'C {x1 + 96:.1f},{y1 + 24:.1f} {x1 + 116:.1f},{y1 + 64:.1f} {x1 + 148:.1f},{y1 + 16:.1f}" '
        f'fill="none" stroke="url(#foil-grad)" stroke-width="{3.0 * s:.2f}" stroke-linecap="round"/>'
        f'<circle cx="{x1 + 32:.1f}" cy="{y1 + 32:.1f}" r="8" fill="url(#foil-grad)"/>'
    )
    cardinal_top = (
        f'<path d="M {CENTER_X - 110:.1f},{y1 + 16:.1f} C {CENTER_X - 64:.1f},{y1 - 14:.1f} {CENTER_X - 24:.1f},{y1 + 22:.1f} '
        f'{CENTER_X:.1f},{y1 - 8:.1f} C {CENTER_X + 24:.1f},{y1 + 22:.1f} {CENTER_X + 64:.1f},{y1 - 14:.1f} {CENTER_X + 110:.1f},{y1 + 16:.1f}" '
        f'fill="none" stroke="url(#foil-grad)" stroke-width="{3.0 * s:.2f}" stroke-linecap="round"/>'
    )
    return "\n".join(
        [
            f'  <rect x="{x1:.1f}" y="{y1:.1f}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}" rx="12" fill="none" stroke="url(#foil-grad)" stroke-width="{5.4 * s:.2f}"/>',
            f'  <rect x="{ix1:.1f}" y="{iy1:.1f}" width="{ix2 - ix1:.1f}" height="{iy2 - iy1:.1f}" rx="8" fill="none" stroke="url(#foil-soft)" stroke-width="{2.2 * s:.2f}"/>',
            _mirror_4_quadrants(scroll_corner),
            _mirror_top_bottom(cardinal_top),
        ]
    )


def _render_double_triple_gold(mx: float, my: float, s: float) -> str:
    x1, y1, x2, y2 = mx, my, CANVAS_WIDTH - mx, CANVAS_HEIGHT - my
    corner_sq = (
        f'<rect x="{x1 + 8:.1f}" y="{y1 + 8:.1f}" width="26" height="26" fill="none" stroke="url(#foil-grad)" stroke-width="{2.2 * s:.2f}"/>'
        f'<circle cx="{x1 + 21:.1f}" cy="{y1 + 21:.1f}" r="4.5" fill="url(#foil-grad)"/>'
    )
    return "\n".join(
        [
            f'  <rect x="{x1:.1f}" y="{y1:.1f}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}" fill="none" stroke="url(#foil-grad)" stroke-width="{6.4 * s:.2f}"/>',
            f'  <rect x="{x1 + 16:.1f}" y="{y1 + 16:.1f}" width="{x2 - x1 - 32:.1f}" height="{y2 - y1 - 32:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="{2.6 * s:.2f}"/>',
            f'  <rect x="{x1 + 28:.1f}" y="{y1 + 28:.1f}" width="{x2 - x1 - 56:.1f}" height="{y2 - y1 - 56:.1f}" fill="none" stroke="url(#foil-soft)" stroke-width="{1.5 * s:.2f}"/>',
            _mirror_4_quadrants(corner_sq),
        ]
    )


_BORDER_RENDERERS = {
    "victorian_double": _render_victorian_double,
    "floral_ornamental": _render_floral_ornamental,
    "gothic_frame": _render_gothic_frame,
    "art_nouveau": _render_art_nouveau,
    "geometric_gold": _render_geometric_gold,
    "intricate_corners": _render_intricate_corners,
    "symmetrical_scrollwork": _render_symmetrical_scrollwork,
    "double_triple_gold": _render_double_triple_gold,
}


def render_border_layer(spec: BorderSpec) -> str:
    """Render the `<g id="layer-border">` SVG group for a BorderSpec."""
    style = resolve_border_style(spec.style)
    renderer = _BORDER_RENDERERS[style]
    inner = renderer(spec.margin_x, spec.margin_y, spec.stroke_scale)
    return f'<g id="layer-border">\n{inner}\n</g>'


def build_border_svg(spec: BorderSpec, palette: FoilPalette) -> str:
    """Build a standalone transparent-background SVG containing only the border layer."""
    defs = build_foil_defs(palette)
    layer = render_border_layer(spec)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" '
        f'viewBox="0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}">\n'
        f"<defs>\n{defs}\n</defs>\n"
        f"{layer}\n"
        "</svg>\n"
    )
