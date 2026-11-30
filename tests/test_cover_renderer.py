"""Tests for resvg-py PNG rasterization, Tamil/English rendering, and CLI cover subcommand."""

import io
from pathlib import Path

from PIL import Image, ImageStat

from noolforge.cli import main
from noolforge.cover import (
    CoverConfig,
    CoverDesignEngine,
    export_ornament_assets,
    generate_cover,
)


def test_render_tamil_and_english_covers_to_1600x2560_png():
    for cfg in (
        CoverConfig(
            title="உங்களில் ஒரு கணேஷ்!",
            subtitle="மர்ம நாவல்",
            authors="சுஜாதா",
            preset="Victorian Classic",
            seed=42,
        ),
        CoverConfig(
            title="ஜெயகாந்தன் சிறுகதைகள்",
            authors="ஜெயகாந்தன்",
            preset="Art Nouveau",
            seed=17,
        ),
        CoverConfig(
            title="Great Expectations",
            subtitle="Complete Edition",
            authors="Charles Dickens",
            publisher="NoolForge Classics",
            preset="Royal Gold",
            seed=108,
        ),
    ):
        res = generate_cover(cfg)
        assert res.width == 1600
        assert res.height == 2560
        with Image.open(io.BytesIO(res.png_bytes)) as im:
            assert im.size == (1600, 2560)
            stat = ImageStat.Stat(im.convert("RGB"))
            assert max(stat.stddev) > 10.0


def test_transparent_ornament_assets_export(tmp_path: Path):
    engine = CoverDesignEngine()
    spec = engine.generate_spec(
        CoverConfig(title="திருக்குறள்", authors="திருவள்ளுவர்", preset="Ornate Floral", seed=7)
    )
    assets_dir = tmp_path / "assets"
    written = export_ornament_assets(spec, assets_dir)

    assert any(p.name == "border.svg" for p in written)
    assert any(p.name == "ornaments.png" for p in written)
    assert any(p.name == "frame.png" for p in written)

    with Image.open(assets_dir / "ornaments.png") as im:
        assert im.mode == "RGBA"
        assert im.size == (1600, 2560)
        alpha = im.getchannel("A")
        extrema = alpha.getextrema()
        assert extrema[0] == 0  # transparent background pixels present
        assert extrema[1] > 150  # opaque metallic gold ornament pixels present


def test_cli_cover_subcommand_and_list_presets(tmp_path: Path, capsys):
    rc_list = main(["cover", "--list-presets"])
    assert rc_list == 0
    captured = capsys.readouterr()
    assert "Victorian Classic" in captured.out
    assert "Geometric Antique" in captured.out

    out_png = tmp_path / "cli_cover.png"
    out_svg = tmp_path / "cli_cover.svg"
    assets_dir = tmp_path / "cli_assets"
    rc = main(
        [
            "cover",
            "--title",
            "உங்களில் ஒரு கணேஷ்!",
            "--authors",
            "சுஜாதா",
            "--preset",
            "Victorian Classic",
            "--seed",
            "42",
            "-o",
            str(out_png),
            "--export-svg",
            str(out_svg),
            "--export-ornaments",
            str(assets_dir),
        ]
    )
    assert rc == 0
    assert out_png.is_file()
    assert out_svg.is_file()
    assert (assets_dir / "border.png").is_file()
    with Image.open(out_png) as im:
        assert im.size == (1600, 2560)
