"""Curated classic book cover design families and aesthetic compatibility rules."""

from __future__ import annotations

from dataclasses import dataclass

from noolforge.cover.palette import normalize_key


@dataclass(frozen=True)
class CoverPreset:
    """Curated design family specifying compatible materials, borders, frames, and ornaments."""

    name: str
    description: str
    backgrounds: tuple[str, ...]
    palettes: tuple[str, ...]
    borders: tuple[str, ...]
    frames: tuple[str, ...]
    ornaments: tuple[str, ...]
    default_density: str
    default_latin_font: str
    default_tamil_font: str
    allow_central_medallion: bool = True


PRESETS: dict[str, CoverPreset] = {
    "Victorian Classic": CoverPreset(
        name="Victorian Classic",
        description="Double-notched Victorian rules, baroque scrollwork, and antique gold foil.",
        backgrounds=("burgundy_leather", "antique_brown_leather", "forest_green"),
        palettes=("antique_gold", "burnished_gold"),
        borders=("victorian_double", "double_triple_gold"),
        frames=("ornate_plaque", "horizontal_nameplate"),
        ornaments=("floral_filigree", "symmetrical_scrolls", "fleur_de_lis"),
        default_density="medium",
        default_latin_font="Cormorant Garamond",
        default_tamil_font="Noto Serif Tamil",
        allow_central_medallion=False,
    ),
    "Antique Leather": CoverPreset(
        name="Antique Leather",
        description="Rich aged cognac/mahogany leather with blind-tooled creases and classic plaques.",
        backgrounds=("antique_brown_leather", "dark_chocolate_leather", "mahogany"),
        palettes=("burnished_gold", "antique_gold", "copper_bronze"),
        borders=("double_triple_gold", "intricate_corners"),
        frames=("horizontal_nameplate", "decorative_panel"),
        ornaments=("decorative_corners", "medallions", "fleur_de_lis"),
        default_density="medium",
        default_latin_font="Noto Serif",
        default_tamil_font="Noto Serif Tamil",
        allow_central_medallion=True,
    ),
    "Gothic Literature": CoverPreset(
        name="Gothic Literature",
        description="Pointed cathedral arches, obsidian/oxblood boards, and dramatic contrast.",
        backgrounds=("black_leather", "burgundy_leather", "midnight_navy"),
        palettes=("antique_gold", "ivory_parchment", "champagne_gold"),
        borders=("gothic_frame", "intricate_corners"),
        frames=("arched_frame", "ornate_plaque"),
        ornaments=("arched_ornaments", "fleur_de_lis", "geometric_patterns"),
        default_density="medium",
        default_latin_font="Cormorant Garamond",
        default_tamil_font="Noto Serif Tamil",
        allow_central_medallion=False,
    ),
    "Art Nouveau": CoverPreset(
        name="Art Nouveau",
        description="Flowing whiplash botanical borders, curved vines, and sinuous arch frames.",
        backgrounds=("forest_green", "midnight_navy", "burgundy_leather"),
        palettes=("champagne_gold", "antique_gold", "rose_gold"),
        borders=("art_nouveau", "floral_ornamental"),
        frames=("arched_frame", "oval_medallion"),
        ornaments=("curved_vines", "decorative_leaves", "floral_filigree"),
        default_density="medium",
        default_latin_font="Cormorant Garamond",
        default_tamil_font="Noto Serif Tamil",
        allow_central_medallion=False,
    ),
    "Ornate Floral": CoverPreset(
        name="Ornate Floral",
        description="Lush botanical corner sprays, foliate borders, and oval medallion plaques.",
        backgrounds=("burgundy_leather", "forest_green", "dark_chocolate_leather"),
        palettes=("burnished_gold", "rose_gold", "antique_gold"),
        borders=("floral_ornamental", "symmetrical_scrollwork"),
        frames=("oval_medallion", "ornate_plaque"),
        ornaments=("floral_filigree", "curved_vines", "decorative_leaves"),
        default_density="high",
        default_latin_font="Cormorant Garamond",
        default_tamil_font="Noto Serif Tamil",
        allow_central_medallion=False,
    ),
    "Royal Gold": CoverPreset(
        name="Royal Gold",
        description="Opulent burnished gold emblems, symmetrical scrollwork, and deep jewel tones.",
        backgrounds=("midnight_navy", "burgundy_leather", "black_leather"),
        palettes=("burnished_gold", "antique_gold"),
        borders=("symmetrical_scrollwork", "victorian_double"),
        frames=("ornate_plaque", "oval_medallion"),
        ornaments=("medallions", "circular_emblems", "fleur_de_lis"),
        default_density="high",
        default_latin_font="Cormorant Garamond",
        default_tamil_font="Noto Serif Tamil",
        allow_central_medallion=False,
    ),
    "Minimal Vintage": CoverPreset(
        name="Minimal Vintage",
        description="Restrained hairline rules, ivory/champagne foil, and clean breathing room.",
        backgrounds=(
            "dark_chocolate_leather",
            "midnight_navy",
            "forest_green",
            "antique_brown_leather",
        ),
        palettes=("ivory_parchment", "champagne_gold", "antique_gold"),
        borders=("double_triple_gold", "victorian_double"),
        frames=("minimal_inset", "horizontal_nameplate"),
        ornaments=("decorative_corners", "circular_emblems"),
        default_density="minimal",
        default_latin_font="Noto Serif",
        default_tamil_font="Noto Serif Tamil",
        allow_central_medallion=False,
    ),
    "Geometric Antique": CoverPreset(
        name="Geometric Antique",
        description="Stepped Deco-antique rules, interlocking diamond lattices, and bronze foil.",
        backgrounds=("mahogany", "black_leather", "midnight_navy"),
        palettes=("copper_bronze", "champagne_gold", "antique_gold"),
        borders=("geometric_gold", "double_triple_gold"),
        frames=("horizontal_nameplate", "decorative_panel"),
        ornaments=("geometric_patterns", "circular_emblems", "decorative_corners"),
        default_density="medium",
        default_latin_font="Noto Serif",
        default_tamil_font="Noto Sans Tamil",
        allow_central_medallion=True,
    ),
}

DENSITY_LEVELS: tuple[str, ...] = ("minimal", "low", "medium", "high")


def resolve_preset(name: str) -> CoverPreset:
    """Resolve one of the 8 curated CoverPreset families case-insensitively."""
    key = normalize_key(name)
    for preset in PRESETS.values():
        if normalize_key(preset.name) == key:
            return preset
    valid = ", ".join(PRESETS)
    raise ValueError(f"Unknown cover preset '{name}'. Available: {valid}")


def resolve_density(name: str) -> str:
    """Validate ornament density level."""
    key = normalize_key(name)
    if key in DENSITY_LEVELS:
        return key
    raise ValueError(f"Unknown ornament density '{name}'. Available: {', '.join(DENSITY_LEVELS)}")
