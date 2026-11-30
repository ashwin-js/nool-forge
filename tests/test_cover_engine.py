"""Unit tests for the procedural book cover design engine, constraints, and layer edits."""

from lxml import etree

from noolforge.cover import (
    BACKGROUNDS,
    BORDER_STYLES,
    FRAME_STYLES,
    ORNAMENT_KINDS,
    PALETTES,
    PRESETS,
    BorderSpec,
    CoverConfig,
    CoverDesignEngine,
    CoverDesignSpec,
    build_border_svg,
    build_frame_svg,
    build_single_ornament_svg,
    render_cover_svg,
    render_title_frame,
    validate_palette_contrast,
)
from noolforge.cover.ornaments import BASE_RADIUS


def test_all_backgrounds_borders_ornaments_frames_and_presets_render_valid_svg():
    engine = CoverDesignEngine()
    pal = PALETTES["antique_gold"]

    for border in BORDER_STYLES:
        etree.fromstring(build_border_svg(BorderSpec(style=border), pal).encode("utf-8"))

    for kind in ORNAMENT_KINDS:
        etree.fromstring(build_single_ornament_svg(kind, pal).encode("utf-8"))

    for frame in FRAME_STYLES:
        etree.fromstring(build_frame_svg(frame, pal).encode("utf-8"))

    for preset_name in PRESETS:
        spec = engine.generate_spec(
            CoverConfig(
                title="உங்களில் ஒரு கணேஷ்!",
                subtitle="மர்ம நாவல்",
                authors="சுஜாதா",
                publisher="நூல்ஃபோர்ஜ்",
                preset=preset_name,
                seed=42,
            )
        )
        svg = render_cover_svg(spec)
        root = etree.fromstring(svg.encode("utf-8"))
        assert root.get("width") == "1600"
        assert root.get("height") == "2560"

    for bg_name in BACKGROUNDS:
        spec = engine.generate_spec(
            CoverConfig(
                title="Classic Edition",
                authors="Author Name",
                preset="Antique Leather",
                background=bg_name,
                seed=7,
            )
        )
        etree.fromstring(render_cover_svg(spec).encode("utf-8"))


def test_seed_determinism_and_spec_serialization():
    engine = CoverDesignEngine()
    cfg = CoverConfig(title="திருக்குறள்", authors="திருவள்ளுவர்", preset="Royal Gold", seed=12345)
    spec1 = engine.generate_spec(cfg)
    spec2 = engine.generate_spec(cfg)
    assert spec1 == spec2
    assert render_cover_svg(spec1) == render_cover_svg(spec2)

    spec_other = engine.generate_spec(
        CoverConfig(title="திருக்குறள்", authors="திருவள்ளுவர்", seed=99999)
    )
    assert spec_other != spec1
    assert render_cover_svg(spec_other) != render_cover_svg(spec1)

    restored = CoverDesignSpec.from_dict(spec1.to_dict())
    assert restored == spec1


def test_aesthetic_constraints_contrast_minimal_cap_and_non_overlap():
    for bg in BACKGROUNDS.values():
        for pal in PALETTES.values():
            assert validate_palette_contrast(bg, pal) >= 4.5

    engine = CoverDesignEngine()
    min_spec = engine.generate_spec(
        CoverConfig(title="திருக்குறள்", authors="திருவள்ளுவர்", preset="Minimal Vintage", seed=9)
    )
    assert min_spec.density == "minimal"
    assert len(min_spec.ornament_specs) <= 4

    # Verify placed ornaments never overlap the title frame exclusion zone
    for preset_name in PRESETS:
        spec = engine.generate_spec(
            CoverConfig(
                title="ஜெயகாந்தன் சிறுகதைகள்",
                authors="ஜெயகாந்தன்",
                preset=preset_name,
                density="high",
                seed=33,
            )
        )
        frame_res = render_title_frame(spec.frame_name, PALETTES[spec.palette_name])
        ex1, ey1, ex2, ey2 = frame_res.exclusion_box
        for orn in spec.ornament_specs:
            r = BASE_RADIUS * orn.scale
            overlaps = not (orn.x + r < ex1 or orn.x - r > ex2 or orn.y + r < ey1 or orn.y - r > ey2)
            assert not overlaps, f"Ornament {orn} overlapped exclusion box {frame_res.exclusion_box}"


def test_per_layer_regeneration_and_undo_redo():
    engine = CoverDesignEngine()
    base = engine.generate_spec(
        CoverConfig(
            title="Great Expectations",
            authors="Charles Dickens",
            preset="Victorian Classic",
            seed=42,
        )
    )

    bg_changed = engine.regenerate_background(base)
    assert bg_changed.background_name != base.background_name
    assert bg_changed.border_name == base.border_name
    assert bg_changed.ornament_specs == base.ornament_specs
    assert bg_changed.title == base.title

    border_changed = engine.regenerate_border(bg_changed)
    assert border_changed.border_name != bg_changed.border_name
    assert border_changed.background_name == bg_changed.background_name
    assert border_changed.ornament_specs == bg_changed.ornament_specs

    orn_changed = engine.regenerate_ornaments(border_changed)
    assert orn_changed.ornament_kind != border_changed.ornament_kind
    assert orn_changed.background_name == border_changed.background_name
    assert orn_changed.border_name == border_changed.border_name

    typo_changed = engine.regenerate_typography(orn_changed, font="noto-serif", palette="ivory_parchment")
    assert typo_changed.font_choice == "noto-serif"
    assert typo_changed.palette_name == "ivory_parchment"
    assert typo_changed.ornament_specs == orn_changed.ornament_specs

    assert engine.can_undo
    assert engine.undo() == orn_changed
    assert engine.undo() == border_changed
    assert engine.can_redo
    assert engine.redo() == orn_changed
