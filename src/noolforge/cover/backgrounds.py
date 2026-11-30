"""SVG textured book-cover backgrounds (leather, mahogany, grain, vignette, spine hinge)."""

from __future__ import annotations

from noolforge.cover.palette import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    BackgroundMaterial,
)


def build_background_defs(material: BackgroundMaterial, seed: int) -> str:
    """Build SVG <defs> gradients, seamless leather/wood texture pattern, and spine shadow."""
    tile_size = 256
    grain_seed = max(1, (seed % 9973) + 1)
    fine_seed = max(1, ((seed * 31 + 17) % 9973) + 1)

    if material.texture_kind == "mahogany":
        grain_filter = f"""  <filter id="surface-grain-filter" x="0%" y="0%" width="100%" height="100%" color-interpolation-filters="sRGB">
    <feTurbulence type="fractalNoise" baseFrequency="{material.base_frequency}" numOctaves="3" seed="{grain_seed}" stitchTiles="stitch" result="wood"/>
    <feDiffuseLighting in="wood" lighting-color="#f5e6d3" surfaceScale="{material.surface_scale}" result="lit">
      <feDistantLight azimuth="35" elevation="58"/>
    </feDiffuseLighting>
  </filter>"""
    else:
        grain_filter = f"""  <filter id="surface-grain-filter" x="0%" y="0%" width="100%" height="100%" color-interpolation-filters="sRGB">
    <feTurbulence type="fractalNoise" baseFrequency="{material.base_frequency}" numOctaves="3" seed="{grain_seed}" stitchTiles="stitch" result="pebble"/>
    <feDiffuseLighting in="pebble" lighting-color="#ffffff" surfaceScale="{material.surface_scale}" result="lit">
      <feDistantLight azimuth="45" elevation="56"/>
    </feDiffuseLighting>
  </filter>"""

    return f"""  <radialGradient id="bg-spotlight" cx="52%" cy="46%" r="68%" fx="52%" fy="44%">
    <stop offset="0%" stop-color="{material.center}"/>
    <stop offset="56%" stop-color="{material.mid}"/>
    <stop offset="100%" stop-color="{material.edge}"/>
  </radialGradient>
  <linearGradient id="bg-spine-shadow" x1="0%" y1="0%" x2="100%" y2="0%">
    <stop offset="0%" stop-color="{material.spine}" stop-opacity="0.92"/>
    <stop offset="48%" stop-color="{material.edge}" stop-opacity="0.55"/>
    <stop offset="100%" stop-color="{material.edge}" stop-opacity="0.0"/>
  </linearGradient>
  <linearGradient id="bg-edge-vignette" x1="0%" y1="0%" x2="0%" y2="100%">
    <stop offset="0%" stop-color="{material.edge}" stop-opacity="0.45"/>
    <stop offset="12%" stop-color="{material.edge}" stop-opacity="0.0"/>
    <stop offset="88%" stop-color="{material.edge}" stop-opacity="0.0"/>
    <stop offset="100%" stop-color="{material.edge}" stop-opacity="0.52"/>
  </linearGradient>
{grain_filter}
  <pattern id="surface-grain-pattern" width="{tile_size}" height="{tile_size}" patternUnits="userSpaceOnUse">
    <rect width="{tile_size}" height="{tile_size}" filter="url(#surface-grain-filter)"/>
  </pattern>"""


def render_background_layer(material: BackgroundMaterial) -> str:
    """Render layered SVG background with lighting, grain, blind-tooled spine hinge, and bevel."""
    w, h = CANVAS_WIDTH, CANVAS_HEIGHT
    grain_op = max(0.14, material.grain_opacity * 0.72)
    return f"""<g id="layer-background">
  <rect x="0" y="0" width="{w}" height="{h}" fill="url(#bg-spotlight)"/>
  <rect x="0" y="0" width="{w}" height="{h}" fill="url(#surface-grain-pattern)" opacity="{grain_op:.2f}"/>
  <rect x="0" y="0" width="{w}" height="{h}" fill="url(#bg-edge-vignette)"/>
  <rect x="0" y="0" width="96" height="{h}" fill="url(#bg-spine-shadow)"/>
  <!-- Blind-tooled spine hinge creases -->
  <line x1="52" y1="0" x2="52" y2="{h}" stroke="{material.spine}" stroke-width="5" opacity="0.82"/>
  <line x1="56" y1="0" x2="56" y2="{h}" stroke="{material.center}" stroke-width="2" opacity="0.28"/>
  <line x1="66" y1="0" x2="66" y2="{h}" stroke="{material.spine}" stroke-width="3" opacity="0.65"/>
  <line x1="69" y1="0" x2="69" y2="{h}" stroke="{material.center}" stroke-width="1.5" opacity="0.22"/>
  <!-- Outer board bevel -->
  <rect x="8" y="8" width="{w - 16}" height="{h - 16}" fill="none" stroke="{material.center}" stroke-width="2" opacity="0.24"/>
  <rect x="3" y="3" width="{w - 6}" height="{h - 6}" fill="none" stroke="{material.spine}" stroke-width="6" opacity="0.55"/>
</g>"""
