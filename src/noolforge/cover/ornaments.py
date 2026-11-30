"""Parameterized symmetrical SVG ornament families with exclusion-zone awareness."""

from __future__ import annotations

from dataclasses import dataclass

from noolforge.cover.palette import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    CENTER_X,
    FoilPalette,
    build_foil_defs,
    normalize_key,
)

ORNAMENT_KINDS: tuple[str, ...] = (
    "floral_filigree",
    "curved_vines",
    "symmetrical_scrolls",
    "decorative_leaves",
    "fleur_de_lis",
    "medallions",
    "circular_emblems",
    "geometric_patterns",
    "decorative_corners",
    "arched_ornaments",
)

BASE_RADIUS = 85.0


@dataclass(frozen=True)
class OrnamentSpec:
    """Single placed ornament instance on the cover canvas."""

    kind: str
    scale: float
    rotation: float
    x: float
    y: float
    stroke_width: float = 2.6
    color_ref: str = "url(#foil-grad)"
    opacity: float = 0.92


def resolve_ornament_kind(name: str) -> str:
    """Resolve ornament kind identifier case-insensitively."""
    key = normalize_key(name)
    if key in ORNAMENT_KINDS:
        return key
    raise ValueError(f"Unknown ornament kind '{name}'. Available: {', '.join(ORNAMENT_KINDS)}")


def _motif_floral_filigree(sw: float, col: str) -> str:
    return (
        f'<path d="M 0,-72 C 16,-48 16,-18 0,0 C -16,-18 -16,-48 0,-72 Z" fill="{col}"/>'
        f'<path d="M 0,0 C 26,-16 62,-44 76,-22 C 62,-2 34,8 0,0 Z" fill="{col}" opacity="0.88"/>'
        f'<path d="M 0,0 C -26,-16 -62,-44 -76,-22 C -62,-2 -34,8 0,0 Z" fill="{col}" opacity="0.88"/>'
        f'<path d="M 0,6 C 34,26 70,10 66,38 C 62,56 36,56 26,38 M 0,6 C -34,26 -70,10 -66,38 C -62,56 -36,56 -26,38" '
        f'fill="none" stroke="{col}" stroke-width="{sw:.2f}" stroke-linecap="round"/>'
        f'<circle cx="0" cy="48" r="7" fill="{col}"/>'
        f'<path d="M -18,34 Q 0,62 18,34" fill="none" stroke="{col}" stroke-width="{sw * 0.9:.2f}"/>'
    )


def _motif_curved_vines(sw: float, col: str) -> str:
    return (
        f'<path d="M -82,16 C -48,-36 -18,36 0,-12 C 18,36 48,-36 82,16" '
        f'fill="none" stroke="{col}" stroke-width="{sw:.2f}" stroke-linecap="round"/>'
        f'<path d="M -52,-8 C -62,-32 -36,-44 -28,-18 Z" fill="{col}" opacity="0.9"/>'
        f'<path d="M 52,-8 C 62,-32 36,-44 28,-18 Z" fill="{col}" opacity="0.9"/>'
        f'<path d="M 0,-12 C 14,-36 14,-62 0,-74 C -14,-62 -14,-36 0,-12 Z" fill="{col}"/>'
        f'<circle cx="-78" cy="18" r="5" fill="{col}"/>'
        f'<circle cx="78" cy="18" r="5" fill="{col}"/>'
        f'<circle cx="0" cy="24" r="6" fill="{col}"/>'
    )


def _motif_symmetrical_scrolls(sw: float, col: str) -> str:
    return (
        f'<path d="M 0,18 C -22,-32 -76,-34 -74,10 C -72,42 -36,42 -34,18 C -32,2 -48,-4 -54,10" '
        f'fill="none" stroke="{col}" stroke-width="{sw:.2f}" stroke-linecap="round"/>'
        f'<path d="M 0,18 C 22,-32 76,-34 74,10 C 72,42 36,42 34,18 C 32,2 48,-4 54,10" '
        f'fill="none" stroke="{col}" stroke-width="{sw:.2f}" stroke-linecap="round"/>'
        f'<path d="M -18,-24 Q 0,-56 18,-24" fill="none" stroke="{col}" stroke-width="{sw * 0.95:.2f}" stroke-linecap="round"/>'
        f'<polygon points="0,-64 8,-48 0,-32 -8,-48" fill="{col}"/>'
        f'<circle cx="0" cy="24" r="6" fill="{col}"/>'
    )


def _motif_decorative_leaves(sw: float, col: str) -> str:
    leaves = [
        '<path d="M 0,-68 C 14,-46 14,-24 0,-8 C -14,-24 -14,-46 0,-68 Z" fill="{col}"/>',
        '<path d="M -6,-10 C -36,-38 -66,-34 -72,-8 C -46,2 -22,-2 -6,-10 Z" fill="{col}" opacity="0.92"/>',
        '<path d="M 6,-10 C 36,-38 66,-34 72,-8 C 46,2 22,-2 6,-10 Z" fill="{col}" opacity="0.92"/>',
        '<path d="M -6,12 C -36,4 -64,22 -58,44 C -34,42 -16,28 -6,12 Z" fill="{col}" opacity="0.86"/>',
        '<path d="M 6,12 C 36,4 64,22 58,44 C 34,42 16,28 6,12 Z" fill="{col}" opacity="0.86"/>',
    ]
    stem = f'<line x1="0" y1="-16" x2="0" y2="54" stroke="{col}" stroke-width="{sw:.2f}" stroke-linecap="round"/>'
    return stem + "".join(p.format(col=col) for p in leaves)


def _motif_fleur_de_lis(sw: float, col: str) -> str:
    return (
        f'<path d="M 0,-76 C 20,-42 18,-10 0,14 C -18,-10 -20,-42 0,-76 Z" fill="{col}"/>'
        f'<path d="M -10,6 C -26,-34 -68,-30 -64,6 C -60,28 -32,30 -16,14" '
        f'fill="{col}" stroke="{col}" stroke-width="{sw * 0.6:.2f}"/>'
        f'<path d="M 10,6 C 26,-34 68,-30 64,6 C 60,28 32,30 16,14" '
        f'fill="{col}" stroke="{col}" stroke-width="{sw * 0.6:.2f}"/>'
        f'<rect x="-26" y="10" width="52" height="10" rx="4" fill="{col}"/>'
        f'<path d="M -14,22 L 0,58 L 14,22 Z" fill="{col}"/>'
    )


def _motif_medallions(sw: float, col: str) -> str:
    petals = []
    for k in range(8):
        ang = k * 45
        petals.append(
            f'<path d="M 0,-18 C 12,-40 12,-58 0,-70 C -12,-58 -12,-40 0,-18 Z" '
            f'fill="{col}" opacity="0.88" transform="rotate({ang})"/>'
        )
    return (
        "".join(petals)
        + f'<circle cx="0" cy="0" r="46" fill="none" stroke="{col}" stroke-width="{sw:.2f}"/>'
        + f'<circle cx="0" cy="0" r="24" fill="none" stroke="{col}" stroke-width="{sw * 0.8:.2f}"/>'
        + f'<circle cx="0" cy="0" r="10" fill="{col}"/>'
    )


def _motif_circular_emblems(sw: float, col: str) -> str:
    rays = []
    for k in range(12):
        ang = k * 30
        r_out = 68 if k % 2 == 0 else 54
        rays.append(f'<line x1="0" y1="-34" x2="0" y2="-{r_out}" stroke="{col}" stroke-width="{sw * 0.85:.2f}" transform="rotate({ang})"/>')
    return (
        f'<circle cx="0" cy="0" r="72" fill="none" stroke="{col}" stroke-width="{sw:.2f}"/>'
        f'<circle cx="0" cy="0" r="58" fill="none" stroke="{col}" stroke-width="{sw * 0.65:.2f}" stroke-dasharray="6,6"/>'
        f'<circle cx="0" cy="0" r="32" fill="none" stroke="{col}" stroke-width="{sw:.2f}"/>'
        + "".join(rays)
        + f'<polygon points="0,-22 7,-7 22,0 7,7 0,22 -7,7 -22,0 -7,-7" fill="{col}"/>'
    )


def _motif_geometric_patterns(sw: float, col: str) -> str:
    return (
        f'<rect x="-48" y="-48" width="96" height="96" fill="none" stroke="{col}" stroke-width="{sw:.2f}"/>'
        f'<rect x="-48" y="-48" width="96" height="96" fill="none" stroke="{col}" stroke-width="{sw:.2f}" transform="rotate(45)"/>'
        f'<circle cx="0" cy="0" r="30" fill="none" stroke="{col}" stroke-width="{sw * 0.85:.2f}"/>'
        f'<polygon points="0,-24 24,0 0,24 -24,0" fill="{col}" opacity="0.88"/>'
        f'<circle cx="0" cy="0" r="7" fill="#120B06"/>'
    )


def _motif_decorative_corners(sw: float, col: str) -> str:
    return (
        f'<path d="M -68,68 L -68,-68 L 68,-68" fill="none" stroke="{col}" stroke-width="{sw * 1.2:.2f}" stroke-linecap="square"/>'
        f'<path d="M -52,48 C -52,-12 -12,-52 48,-52" fill="none" stroke="{col}" stroke-width="{sw:.2f}"/>'
        f'<path d="M -36,18 C -36,-22 -22,-36 18,-36" fill="none" stroke="{col}" stroke-width="{sw * 0.85:.2f}"/>'
        f'<circle cx="-54" cy="-54" r="9" fill="{col}"/>'
        f'<circle cx="58" cy="-54" r="5" fill="{col}"/>'
        f'<circle cx="-54" cy="58" r="5" fill="{col}"/>'
    )


def _motif_arched_ornaments(sw: float, col: str) -> str:
    return (
        f'<path d="M -78,34 Q -62,-38 0,-64 Q 62,-38 78,34" fill="none" stroke="{col}" stroke-width="{sw * 1.15:.2f}" stroke-linecap="round"/>'
        f'<path d="M -54,32 Q -42,-20 0,-42 Q 42,-20 54,32" fill="none" stroke="{col}" stroke-width="{sw * 0.85:.2f}" stroke-linecap="round"/>'
        f'<polygon points="0,-78 8,-60 0,-44 -8,-60" fill="{col}"/>'
        f'<circle cx="-78" cy="36" r="6" fill="{col}"/>'
        f'<circle cx="78" cy="36" r="6" fill="{col}"/>'
        f'<path d="M -26,18 L 0,-12 L 26,18" fill="none" stroke="{col}" stroke-width="{sw * 0.85:.2f}"/>'
    )


_MOTIF_BUILDERS = {
    "floral_filigree": _motif_floral_filigree,
    "curved_vines": _motif_curved_vines,
    "symmetrical_scrolls": _motif_symmetrical_scrolls,
    "decorative_leaves": _motif_decorative_leaves,
    "fleur_de_lis": _motif_fleur_de_lis,
    "medallions": _motif_medallions,
    "circular_emblems": _motif_circular_emblems,
    "geometric_patterns": _motif_geometric_patterns,
    "decorative_corners": _motif_decorative_corners,
    "arched_ornaments": _motif_arched_ornaments,
}


def render_single_ornament(spec: OrnamentSpec) -> str:
    """Render one OrnamentSpec transformed to its position, scale, and rotation."""
    kind = resolve_ornament_kind(spec.kind)
    inner = _MOTIF_BUILDERS[kind](spec.stroke_width, spec.color_ref)
    return (
        f'  <g transform="translate({spec.x:.1f}, {spec.y:.1f}) rotate({spec.rotation:.1f}) '
        f'scale({spec.scale:.3f})" opacity="{spec.opacity:.2f}">\n'
        f"    {inner}\n"
        "  </g>"
    )


def _overlaps_exclusion(
    x: float,
    y: float,
    scale: float,
    exclusion_box: tuple[float, float, float, float],
    padding: float = 28.0,
) -> bool:
    ex1, ey1, ex2, ey2 = exclusion_box
    r = BASE_RADIUS * scale + padding
    return not (x + r < ex1 or x - r > ex2 or y + r < ey1 or y - r > ey2)


_ISOTROPIC_KINDS = {"medallions", "circular_emblems", "geometric_patterns"}


def _corner_rotations_for(kind: str) -> tuple[float, float, float, float]:
    """Return bilaterally symmetric (TL, TR, BR, BL) corner rotations for an ornament kind."""
    if kind == "decorative_corners":
        return (0.0, 90.0, 180.0, 270.0)
    if kind in _ISOTROPIC_KINDS:
        return (0.0, 0.0, 0.0, 0.0)
    # Point directional sprays symmetrically into NW, NE, SE, SW corners
    return (315.0, 45.0, 135.0, 225.0)


def place_symmetrical_ornaments(
    primary_kind: str,
    secondary_kind: str,
    *,
    density: str,
    border_margin: float,
    exclusion_box: tuple[float, float, float, float],
    allow_central_medallion: bool = True,
) -> list[OrnamentSpec]:
    """Place symmetrical cover ornaments while enforcing the title plaque exclusion zone."""
    primary = resolve_ornament_kind(primary_kind)
    secondary = resolve_ornament_kind(secondary_kind)
    specs: list[OrnamentSpec] = []

    ex1, ey1, ex2, ey2 = exclusion_box
    inner_top = border_margin + 72.0
    inner_bot = CANVAS_HEIGHT - border_margin - 72.0
    inner_left = border_margin + 78.0
    inner_right = CANVAS_WIDTH - border_margin - 78.0

    # Top/bottom axial ornaments centered between outer border and title frame
    top_band_h = max(0.0, ey1 - inner_top)
    bot_band_h = max(0.0, inner_bot - ey2)
    top_y = inner_top + top_band_h * 0.46
    bot_y = inner_bot - bot_band_h * 0.46

    top_scale = min(1.30, max(0.75, (top_band_h - 40.0) / (2.0 * BASE_RADIUS)))
    bot_scale = min(1.30, max(0.75, (bot_band_h - 40.0) / (2.0 * BASE_RADIUS)))

    corner_inset = border_margin + 138.0
    corner_points = [
        (corner_inset, corner_inset),
        (CANVAS_WIDTH - corner_inset, corner_inset),
        (CANVAS_WIDTH - corner_inset, CANVAS_HEIGHT - corner_inset),
        (corner_inset, CANVAS_HEIGHT - corner_inset),
    ]

    if density == "minimal":
        if primary == "decorative_corners":
            rots = _corner_rotations_for("decorative_corners")
            for (cx, cy), rot in zip(corner_points, rots):
                if not _overlaps_exclusion(cx, cy, 0.80, exclusion_box):
                    specs.append(OrnamentSpec("decorative_corners", 0.80, rot, cx, cy, opacity=0.82))
            return specs
        if not _overlaps_exclusion(CENTER_X, top_y, 0.85, exclusion_box):
            specs.append(OrnamentSpec(primary, 0.85, 0.0, CENTER_X, top_y, opacity=0.82))
        if not _overlaps_exclusion(CENTER_X, bot_y, 0.85, exclusion_box):
            rot_b = 0.0 if primary in _ISOTROPIC_KINDS else 180.0
            specs.append(OrnamentSpec(primary, 0.85, rot_b, CENTER_X, bot_y, opacity=0.82))
        return specs

    # Axial center slots never receive L-shaped corner brackets
    axial_kind = secondary if primary == "decorative_corners" else primary
    if axial_kind == "decorative_corners":
        axial_kind = "circular_emblems"

    if top_band_h >= 140 and not _overlaps_exclusion(CENTER_X, top_y, top_scale, exclusion_box):
        specs.append(OrnamentSpec(axial_kind, top_scale, 0.0, CENTER_X, top_y))
    if bot_band_h >= 140 and not _overlaps_exclusion(CENTER_X, bot_y, bot_scale, exclusion_box):
        rot = 0.0 if axial_kind in _ISOTROPIC_KINDS else 180.0
        specs.append(OrnamentSpec(axial_kind, bot_scale, rot, CENTER_X, bot_y))

    if density == "low":
        return specs

    # Corner quadrant inner ornaments with bilateral symmetry
    corner_kind = "decorative_corners" if "decorative_corners" in (primary, secondary) else primary
    if corner_kind in _ISOTROPIC_KINDS and not allow_central_medallion:
        corner_kind = "decorative_corners"
    corner_rots = _corner_rotations_for(corner_kind)
    for (cx, cy), rot in zip(corner_points, corner_rots):
        if not _overlaps_exclusion(cx, cy, 0.90, exclusion_box):
            specs.append(OrnamentSpec(corner_kind, 0.90, rot, cx, cy, opacity=0.86))

    if density == "high":
        flank_kind = secondary if secondary != "decorative_corners" else axial_kind
        for sign in (-1.0, 1.0):
            fx = CENTER_X + sign * 320.0
            if top_band_h >= 150 and not _overlaps_exclusion(fx, top_y, 0.72, exclusion_box):
                specs.append(OrnamentSpec(flank_kind, 0.72, 0.0, fx, top_y, opacity=0.80))
            if bot_band_h >= 150 and not _overlaps_exclusion(fx, bot_y, 0.72, exclusion_box):
                rot_f = 0.0 if flank_kind in _ISOTROPIC_KINDS else 180.0
                specs.append(OrnamentSpec(flank_kind, 0.72, rot_f, fx, bot_y, opacity=0.80))

        mid_y = (ey1 + ey2) / 2.0
        for sx, rot in ((inner_left, 90.0), (inner_right, 270.0)):
            if not _overlaps_exclusion(sx, mid_y, 0.78, exclusion_box):
                specs.append(OrnamentSpec(flank_kind, 0.78, rot, sx, mid_y, opacity=0.84))

    return specs


def render_ornaments_layer(specs: list[OrnamentSpec]) -> str:
    """Render all OrnamentSpec items inside `<g id="layer-ornaments">`."""
    items = "\n".join(render_single_ornament(sp) for sp in specs)
    return f'<g id="layer-ornaments">\n{items}\n</g>'


def build_ornaments_svg(specs: list[OrnamentSpec], palette: FoilPalette) -> str:
    """Build a standalone transparent-background SVG containing the placed ornaments."""
    defs = build_foil_defs(palette)
    layer = render_ornaments_layer(specs)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" '
        f'viewBox="0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}">\n'
        f"<defs>\n{defs}\n</defs>\n"
        f"{layer}\n"
        "</svg>\n"
    )


def build_single_ornament_svg(kind: str, palette: FoilPalette, size: int = 512) -> str:
    """Build a centered transparent-background SVG icon for one ornament family."""
    resolved = resolve_ornament_kind(kind)
    defs = build_foil_defs(palette)
    spec = OrnamentSpec(
        kind=resolved,
        scale=size / 220.0,
        rotation=0.0,
        x=size / 2.0,
        y=size / 2.0,
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">\n'
        f"<defs>\n{defs}\n</defs>\n"
        f'<g id="ornament-{resolved}">\n{render_single_ornament(spec)}\n</g>\n'
        "</svg>\n"
    )
