"""Seeded CoverDesignEngine with aesthetic rules, per-layer regeneration, and undo/redo history."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import random

from noolforge.cover.borders import BorderSpec, resolve_border_style
from noolforge.cover.frames import render_title_frame, resolve_frame_style
from noolforge.cover.ornaments import (
    OrnamentSpec,
    place_symmetrical_ornaments,
    resolve_ornament_kind,
)
from noolforge.cover.palette import (
    PALETTES,
    resolve_background,
    resolve_palette,
    validate_palette_contrast,
)
from noolforge.cover.presets import PRESETS, resolve_density, resolve_preset
from noolforge.cover.typography import resolve_font_choice

ORNATE_FRAME_STYLES = {"ornate_plaque", "oval_medallion", "arched_frame"}


@dataclass(frozen=True)
class CoverConfig:
    """User/CLI inputs controlling cover generation."""

    title: str
    authors: str = ""
    subtitle: str = ""
    publisher: str = ""
    preset: str | None = None
    seed: int | None = None
    background: str | None = None
    palette: str | None = None
    border: str | None = None
    frame: str | None = None
    density: str | None = None
    font: str = "auto"


@dataclass(frozen=True)
class CoverDesignSpec:
    """Complete deterministic specification of a generated book cover."""

    seed: int
    preset_name: str
    background_name: str
    palette_name: str
    border_name: str
    frame_name: str
    ornament_kind: str
    secondary_ornament_kind: str
    density: str
    font_choice: str
    default_latin_font: str
    default_tamil_font: str
    title: str
    subtitle: str
    authors: str
    publisher: str
    border_margin: float
    ornament_specs: tuple[OrnamentSpec, ...]
    background_seed: int
    border_seed: int
    ornament_seed: int
    typography_seed: int

    def to_dict(self) -> dict:
        """Serialize specification to a JSON-friendly dict."""
        data = asdict(self)
        data["ornament_specs"] = [asdict(sp) for sp in self.ornament_specs]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> CoverDesignSpec:
        """Reconstruct a CoverDesignSpec from a dict snapshot."""
        payload = dict(data)
        payload["ornament_specs"] = tuple(
            OrnamentSpec(**sp) for sp in payload.get("ornament_specs", ())
        )
        return cls(**payload)


def _pick_distinct(rng: random.Random, choices: tuple[str, ...], current: str) -> str:
    others = [c for c in choices if c != current]
    return rng.choice(others) if others else current


def _next_subseed(rng: random.Random) -> int:
    return rng.randint(1, 2_147_483_647)


class CoverDesignEngine:
    """Procedural, reproducible classic book cover design engine."""

    def __init__(self) -> None:
        self._history: list[CoverDesignSpec] = []
        self._cursor: int = -1

    @property
    def current_spec(self) -> CoverDesignSpec | None:
        """Return active spec in undo/redo stack if any."""
        if 0 <= self._cursor < len(self._history):
            return self._history[self._cursor]
        return None

    @property
    def can_undo(self) -> bool:
        return self._cursor > 0

    @property
    def can_redo(self) -> bool:
        return 0 <= self._cursor < len(self._history) - 1

    def _record(self, spec: CoverDesignSpec) -> CoverDesignSpec:
        if self._cursor < len(self._history) - 1:
            self._history = self._history[: self._cursor + 1]
        self._history.append(spec)
        self._cursor = len(self._history) - 1
        return spec

    def undo(self) -> CoverDesignSpec:
        """Step backward in CoverDesignSpec edit/regeneration history."""
        if not self.can_undo:
            raise IndexError("Nothing to undo in cover design history")
        self._cursor -= 1
        return self._history[self._cursor]

    def redo(self) -> CoverDesignSpec:
        """Step forward in CoverDesignSpec edit/regeneration history."""
        if not self.can_redo:
            raise IndexError("Nothing to redo in cover design history")
        self._cursor += 1
        return self._history[self._cursor]

    def generate_spec(self, config: CoverConfig) -> CoverDesignSpec:
        """Generate a complete CoverDesignSpec from CoverConfig using constrained randomization."""
        seed = (
            int(config.seed)
            if config.seed is not None
            else random.SystemRandom().randint(1, 2_147_483_647)
        )
        rng = random.Random(seed)

        preset = (
            resolve_preset(config.preset)
            if config.preset
            else rng.choice(list(PRESETS.values()))
        )

        bg_name = (
            resolve_background(config.background).name
            if config.background
            else rng.choice(preset.backgrounds)
        )
        pal_name = (
            resolve_palette(config.palette).name
            if config.palette
            else rng.choice(preset.palettes)
        )
        bg_mat = resolve_background(bg_name)
        pal_obj = resolve_palette(pal_name)
        try:
            validate_palette_contrast(bg_mat, pal_obj)
        except ValueError:
            pal_obj = PALETTES["antique_gold"]
            pal_name = pal_obj.name

        border_name = (
            resolve_border_style(config.border)
            if config.border
            else rng.choice(preset.borders)
        )
        frame_name = (
            resolve_frame_style(config.frame)
            if config.frame
            else rng.choice(preset.frames)
        )

        density = (
            resolve_density(config.density)
            if config.density
            else preset.default_density
        )
        # Minimal Vintage enforces restrained density unless caller explicitly requested high
        if preset.name == "Minimal Vintage" and config.density is None:
            density = "minimal"

        ornament_kind = rng.choice(preset.ornaments)
        secondary_ornament_kind = (
            _pick_distinct(rng, preset.ornaments, ornament_kind)
            if len(preset.ornaments) > 1
            else "decorative_corners"
        )

        font_choice = resolve_font_choice(config.font)
        border_margin = 104.0 if density != "minimal" else 118.0

        frame_res = render_title_frame(frame_name, pal_obj)
        allow_medallion = preset.allow_central_medallion and frame_name not in ORNATE_FRAME_STYLES
        ornaments = place_symmetrical_ornaments(
            ornament_kind,
            secondary_ornament_kind,
            density=density,
            border_margin=border_margin,
            exclusion_box=frame_res.exclusion_box,
            allow_central_medallion=allow_medallion,
        )

        spec = CoverDesignSpec(
            seed=seed,
            preset_name=preset.name,
            background_name=bg_name,
            palette_name=pal_name,
            border_name=border_name,
            frame_name=frame_name,
            ornament_kind=ornament_kind,
            secondary_ornament_kind=secondary_ornament_kind,
            density=density,
            font_choice=font_choice,
            default_latin_font=preset.default_latin_font,
            default_tamil_font=preset.default_tamil_font,
            title=config.title.strip() or "Untitled Book",
            subtitle=config.subtitle.strip(),
            authors=config.authors.strip(),
            publisher=config.publisher.strip(),
            border_margin=border_margin,
            ornament_specs=tuple(ornaments),
            background_seed=_next_subseed(rng),
            border_seed=_next_subseed(rng),
            ornament_seed=_next_subseed(rng),
            typography_seed=_next_subseed(rng),
        )
        return self._record(spec)

    def regenerate_background(
        self,
        spec: CoverDesignSpec,
        *,
        background: str | None = None,
        seed: int | None = None,
    ) -> CoverDesignSpec:
        """Regenerate only the background material/texture seed while preserving all other layers."""
        new_seed = seed if seed is not None else spec.background_seed + 101
        rng = random.Random(new_seed)
        preset = resolve_preset(spec.preset_name)
        new_bg = (
            resolve_background(background).name
            if background
            else _pick_distinct(rng, preset.backgrounds, spec.background_name)
        )
        validate_palette_contrast(resolve_background(new_bg), resolve_palette(spec.palette_name))
        updated = replace(spec, background_name=new_bg, background_seed=new_seed)
        return self._record(updated)

    def regenerate_border(
        self,
        spec: CoverDesignSpec,
        *,
        border: str | None = None,
        seed: int | None = None,
    ) -> CoverDesignSpec:
        """Regenerate only the border style while preserving background, ornaments, and typography."""
        new_seed = seed if seed is not None else spec.border_seed + 101
        rng = random.Random(new_seed)
        preset = resolve_preset(spec.preset_name)
        new_border = (
            resolve_border_style(border)
            if border
            else _pick_distinct(rng, preset.borders, spec.border_name)
        )
        updated = replace(spec, border_name=new_border, border_seed=new_seed)
        return self._record(updated)

    def regenerate_ornaments(
        self,
        spec: CoverDesignSpec,
        *,
        ornament_kind: str | None = None,
        density: str | None = None,
        seed: int | None = None,
    ) -> CoverDesignSpec:
        """Regenerate only the ornamental layer while preserving background, border, frame, and text."""
        new_seed = seed if seed is not None else spec.ornament_seed + 101
        rng = random.Random(new_seed)
        preset = resolve_preset(spec.preset_name)

        new_primary = (
            resolve_ornament_kind(ornament_kind)
            if ornament_kind
            else _pick_distinct(rng, preset.ornaments, spec.ornament_kind)
        )
        new_secondary = _pick_distinct(rng, preset.ornaments, new_primary)
        new_density = resolve_density(density) if density else spec.density

        pal_obj = resolve_palette(spec.palette_name)
        frame_res = render_title_frame(spec.frame_name, pal_obj)
        allow_medallion = (
            preset.allow_central_medallion and spec.frame_name not in ORNATE_FRAME_STYLES
        )
        new_ornaments = place_symmetrical_ornaments(
            new_primary,
            new_secondary,
            density=new_density,
            border_margin=spec.border_margin,
            exclusion_box=frame_res.exclusion_box,
            allow_central_medallion=allow_medallion,
        )
        updated = replace(
            spec,
            ornament_kind=new_primary,
            secondary_ornament_kind=new_secondary,
            density=new_density,
            ornament_specs=tuple(new_ornaments),
            ornament_seed=new_seed,
        )
        return self._record(updated)

    def regenerate_typography(
        self,
        spec: CoverDesignSpec,
        *,
        font: str | None = None,
        palette: str | None = None,
        title: str | None = None,
        subtitle: str | None = None,
        authors: str | None = None,
        publisher: str | None = None,
        seed: int | None = None,
    ) -> CoverDesignSpec:
        """Update typography font, palette, or text fields without altering decorative layers."""
        new_seed = seed if seed is not None else spec.typography_seed + 101
        new_font = resolve_font_choice(font) if font else spec.font_choice
        new_pal = resolve_palette(palette).name if palette else spec.palette_name
        validate_palette_contrast(resolve_background(spec.background_name), resolve_palette(new_pal))
        updated = replace(
            spec,
            font_choice=new_font,
            palette_name=new_pal,
            title=title.strip() if title is not None else spec.title,
            subtitle=subtitle.strip() if subtitle is not None else spec.subtitle,
            authors=authors.strip() if authors is not None else spec.authors,
            publisher=publisher.strip() if publisher is not None else spec.publisher,
            typography_seed=new_seed,
        )
        return self._record(updated)
