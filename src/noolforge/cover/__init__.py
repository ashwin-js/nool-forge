"""Procedural classic book cover generation engine for NoolForge."""

from noolforge.cover.backgrounds import build_background_defs, render_background_layer
from noolforge.cover.borders import BORDER_STYLES, BorderSpec, build_border_svg, render_border_layer
from noolforge.cover.engine import CoverConfig, CoverDesignEngine, CoverDesignSpec
from noolforge.cover.frames import FRAME_STYLES, TitleFrameResult, build_frame_svg, render_title_frame
from noolforge.cover.ornaments import (
    ORNAMENT_KINDS,
    OrnamentSpec,
    build_ornaments_svg,
    build_single_ornament_svg,
    place_symmetrical_ornaments,
    render_ornaments_layer,
)
from noolforge.cover.palette import (
    BACKGROUNDS,
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    PALETTES,
    BackgroundMaterial,
    FoilPalette,
    contrast_ratio,
    validate_palette_contrast,
)
from noolforge.cover.presets import DENSITY_LEVELS, PRESETS, CoverPreset, resolve_preset
from noolforge.cover.renderer import (
    CoverResult,
    export_ornament_assets,
    generate_cover,
    render_cover_png,
    render_cover_svg,
    render_spec,
)
from noolforge.cover.typography import FONT_CHOICES

__all__ = [
    "BACKGROUNDS",
    "BORDER_STYLES",
    "CANVAS_HEIGHT",
    "CANVAS_WIDTH",
    "DENSITY_LEVELS",
    "FONT_CHOICES",
    "FRAME_STYLES",
    "ORNAMENT_KINDS",
    "PALETTES",
    "PRESETS",
    "BackgroundMaterial",
    "BorderSpec",
    "CoverConfig",
    "CoverDesignEngine",
    "CoverDesignSpec",
    "CoverPreset",
    "CoverResult",
    "FoilPalette",
    "OrnamentSpec",
    "TitleFrameResult",
    "build_background_defs",
    "build_border_svg",
    "build_frame_svg",
    "build_ornaments_svg",
    "build_single_ornament_svg",
    "contrast_ratio",
    "export_ornament_assets",
    "generate_cover",
    "place_symmetrical_ornaments",
    "render_background_layer",
    "render_border_layer",
    "render_cover_png",
    "render_cover_svg",
    "render_ornaments_layer",
    "render_spec",
    "render_title_frame",
    "resolve_preset",
    "validate_palette_contrast",
]
