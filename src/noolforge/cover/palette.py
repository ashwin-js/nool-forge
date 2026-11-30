"""Color palettes, bookbinding materials, metallic foil gradients, and contrast checks."""

from __future__ import annotations

from dataclasses import dataclass

CANVAS_WIDTH = 1600
CANVAS_HEIGHT = 2560
CENTER_X = CANVAS_WIDTH / 2.0
CENTER_Y = CANVAS_HEIGHT / 2.0


@dataclass(frozen=True)
class BackgroundMaterial:
    """Bookbinding leather/cloth/wood material tone and texture parameters."""

    name: str
    display_name: str
    center: str
    mid: str
    edge: str
    spine: str
    texture_kind: str = "leather"  # "leather" | "mahogany"
    grain_opacity: float = 0.28
    base_frequency: str = "0.055"
    surface_scale: float = 2.4


@dataclass(frozen=True)
class FoilPalette:
    """Metallic gold/ivory foil ink tones and dark backing scrim."""

    name: str
    display_name: str
    highlight: str
    base: str
    shadow: str
    text: str
    subtitle: str
    scrim: str


BACKGROUNDS: dict[str, BackgroundMaterial] = {
    "antique_brown_leather": BackgroundMaterial(
        name="antique_brown_leather",
        display_name="Antique Brown Leather",
        center="#5E361E",
        mid="#432312",
        edge="#231007",
        spine="#170904",
        texture_kind="leather",
        grain_opacity=0.28,
        base_frequency="0.055",
        surface_scale=2.5,
    ),
    "dark_chocolate_leather": BackgroundMaterial(
        name="dark_chocolate_leather",
        display_name="Dark Chocolate Leather",
        center="#3E251B",
        mid="#2B1810",
        edge="#160B07",
        spine="#0E0604",
        texture_kind="leather",
        grain_opacity=0.28,
        base_frequency="0.058",
        surface_scale=2.4,
    ),
    "burgundy_leather": BackgroundMaterial(
        name="burgundy_leather",
        display_name="Burgundy Leather",
        center="#621B27",
        mid="#431019",
        edge="#24060B",
        spine="#170307",
        texture_kind="leather",
        grain_opacity=0.27,
        base_frequency="0.055",
        surface_scale=2.4,
    ),
    "mahogany": BackgroundMaterial(
        name="mahogany",
        display_name="Mahogany",
        center="#68291A",
        mid="#4A1A0F",
        edge="#290C06",
        spine="#1A0602",
        texture_kind="mahogany",
        grain_opacity=0.24,
        base_frequency="0.014 0.085",
        surface_scale=2.1,
    ),
    "forest_green": BackgroundMaterial(
        name="forest_green",
        display_name="Forest Green",
        center="#1B4632",
        mid="#112E21",
        edge="#081810",
        spine="#040E09",
        texture_kind="leather",
        grain_opacity=0.27,
        base_frequency="0.056",
        surface_scale=2.4,
    ),
    "midnight_navy": BackgroundMaterial(
        name="midnight_navy",
        display_name="Midnight Navy",
        center="#182C4B",
        mid="#101D34",
        edge="#070E1B",
        spine="#040810",
        texture_kind="leather",
        grain_opacity=0.27,
        base_frequency="0.055",
        surface_scale=2.3,
    ),
    "black_leather": BackgroundMaterial(
        name="black_leather",
        display_name="Black Leather",
        center="#2A2A2F",
        mid="#1B1B1F",
        edge="#0C0C0F",
        spine="#050507",
        texture_kind="leather",
        grain_opacity=0.30,
        base_frequency="0.060",
        surface_scale=2.6,
    ),
}


PALETTES: dict[str, FoilPalette] = {
    "antique_gold": FoilPalette(
        name="antique_gold",
        display_name="Antique Gold",
        highlight="#F7E3A0",
        base="#C99E3D",
        shadow="#7D5B17",
        text="#F8E7AC",
        subtitle="#DEC47B",
        scrim="#120B06",
    ),
    "burnished_gold": FoilPalette(
        name="burnished_gold",
        display_name="Burnished Gold",
        highlight="#FFE8A3",
        base="#D6A236",
        shadow="#8A5E14",
        text="#FFEBB0",
        subtitle="#E4C172",
        scrim="#120A05",
    ),
    "champagne_gold": FoilPalette(
        name="champagne_gold",
        display_name="Champagne Gold",
        highlight="#FCF3D8",
        base="#DBC795",
        shadow="#8F7C53",
        text="#FDF5DD",
        subtitle="#E5D6B2",
        scrim="#12100C",
    ),
    "copper_bronze": FoilPalette(
        name="copper_bronze",
        display_name="Copper Bronze",
        highlight="#F7CCB0",
        base="#CB7E4C",
        shadow="#7A421D",
        text="#FAD7BD",
        subtitle="#DFA984",
        scrim="#130A06",
    ),
    "ivory_parchment": FoilPalette(
        name="ivory_parchment",
        display_name="Ivory Parchment",
        highlight="#FFFDF6",
        base="#EBE1C8",
        shadow="#A09277",
        text="#FFFDF8",
        subtitle="#E1D6BC",
        scrim="#11100D",
    ),
    "rose_gold": FoilPalette(
        name="rose_gold",
        display_name="Rose Gold",
        highlight="#FAD8CF",
        base="#D49084",
        shadow="#834B43",
        text="#FCE1DA",
        subtitle="#E2AEA5",
        scrim="#150A0B",
    ),
}


def normalize_key(name: str) -> str:
    """Normalize user-facing preset/material/palette identifiers."""
    return name.strip().lower().replace("-", "_").replace(" ", "_")


def resolve_background(name: str) -> BackgroundMaterial:
    """Look up a BackgroundMaterial by canonical or friendly name."""
    key = normalize_key(name)
    if key in BACKGROUNDS:
        return BACKGROUNDS[key]
    for mat in BACKGROUNDS.values():
        if normalize_key(mat.display_name) == key:
            return mat
    valid = ", ".join(BACKGROUNDS)
    raise ValueError(f"Unknown cover background '{name}'. Available: {valid}")


def resolve_palette(name: str) -> FoilPalette:
    """Look up a FoilPalette by canonical or friendly name."""
    key = normalize_key(name)
    if key in PALETTES:
        return PALETTES[key]
    for pal in PALETTES.values():
        if normalize_key(pal.display_name) == key:
            return pal
    valid = ", ".join(PALETTES)
    raise ValueError(f"Unknown cover palette '{name}'. Available: {valid}")


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert #RRGGBB hex string into (r, g, b) 0..255 tuple."""
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        raise ValueError(f"Expected #RRGGBB hex color, got {hex_color!r}")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance in [0.0, 1.0]."""
    r, g, b = hex_to_rgb(hex_color)
    channels = []
    for c in (r, g, b):
        srgb = c / 255.0
        channels.append(srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two #RRGGBB colors."""
    la = relative_luminance(hex_a)
    lb = relative_luminance(hex_b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def validate_palette_contrast(
    background: BackgroundMaterial,
    palette: FoilPalette,
    min_text_ratio: float = 4.5,
) -> float:
    """Return text-to-background contrast ratio, raising ValueError if below threshold."""
    ratio = contrast_ratio(background.center, palette.text)
    if ratio < min_text_ratio:
        raise ValueError(
            f"Insufficient contrast ({ratio:.2f} < {min_text_ratio:.2f}) between "
            f"{background.name} and {palette.name}"
        )
    return ratio


def build_foil_defs(palette: FoilPalette) -> str:
    """Build metallic foil gradients SVG <defs> fragments (userSpaceOnUse so 1D lines paint cleanly)."""
    w, h = CANVAS_WIDTH, CANVAS_HEIGHT
    return f"""  <linearGradient id="foil-grad" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{w}" y2="{h}">
    <stop offset="0%" stop-color="{palette.highlight}"/>
    <stop offset="28%" stop-color="{palette.base}"/>
    <stop offset="52%" stop-color="{palette.highlight}"/>
    <stop offset="78%" stop-color="{palette.base}"/>
    <stop offset="100%" stop-color="{palette.shadow}"/>
  </linearGradient>
  <linearGradient id="foil-soft" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{w}" y2="{h}">
    <stop offset="0%" stop-color="{palette.highlight}" stop-opacity="0.94"/>
    <stop offset="50%" stop-color="{palette.base}" stop-opacity="0.90"/>
    <stop offset="100%" stop-color="{palette.shadow}" stop-opacity="0.92"/>
  </linearGradient>
  <linearGradient id="foil-text" gradientUnits="userSpaceOnUse" x1="0" y1="700" x2="0" y2="1750">
    <stop offset="0%" stop-color="{palette.text}"/>
    <stop offset="60%" stop-color="{palette.highlight}"/>
    <stop offset="100%" stop-color="{palette.base}"/>
  </linearGradient>"""
