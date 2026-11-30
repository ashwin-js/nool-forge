# NoolForge

**Forging Tamil literature for the digital age.**

NoolForge converts Tamil PDFs directly into clean, reflowable, Kindle-friendly EPUB 3 books on your local machine—without cloud OCR APIs or external Calibre dependencies.

## Features

- **Smart Per-Page Routing (`DIRECT`, `TSCII`, `OCR`)**: Inspects each PDF page with PyMuPDF (`pymupdf`). Clean Unicode Tamil PDFs are extracted directly in seconds with zero OCR overhead.
- **Automatic TSCII-to-Unicode Conversion**: Detects both standard TSCII 1.7 (`open-tamil`) and hybrid PDF-TSCII glyph encodings (visual-order / partial-Unicode TSCII PDFs) and converts them directly to clean Unicode Tamil without invoking OCR.
- **Local Tamil OCR Fallback (`ocr_tamil`)**: Automatically triggers [`gnana70/tamil_ocr`](https://github.com/gnana70/tamil_ocr) (CRAFT + PARSeq) only on pages where text is scanned/image-only, corrupted (`\ufffd`, PUA, unresolved CID), or uses non-TSCII legacy fonts (e.g., Bamini, TAB, TAM, Vanavil).
- **Tamil Morphological Line-Wrap Repair**: Rejoins broken print-wrapped Tamil words using Unicode combining/pulli rules, bound suffixes, and corpus interior vocabulary verification, while preserving colloquial Tamil.
- **EPUB 3 Cover Extraction & Procedural Cover Engine**:
  - Automatically extracts embedded cover art from page 1 (or `--cover-page N`, even when `--start-page > 1` skips front matter) and embeds it with EPUB 3 `properties="cover-image"`, Kindle `<meta name="cover">`, and full-bleed `cover.xhtml`.
  - When no cover exists (or under `--cover-mode generate`), procedurally crafts a `1600 × 2560` classic leather-and-gold-foil book cover (`SVG` + `resvg-py` + HarfBuzz Tamil/Latin shaping) across **8 curated design presets**, **7 textured materials**, **8 SVG borders**, **10 symmetrical ornament families**, and **6 title plaques**—all deterministically reproducible via `--cover-seed` / `--seed`.
- **Pure-Python Kindle-Friendly EPUB 3**: Generates chapter-split XHTML 5, EPUB 3 `nav.xhtml`, backward-compatible `toc.ncx`, embedded Noto Serif & Sans Tamil fonts, and responsive images.

## Installation

```bash
uv sync
```

## Usage

```bash
# Automatic mode (extracts cover from p.1 or generates one, OCRs only non-extractable pages)
uv run nool-forge book.pdf -o book.epub --verbose

# Skip cover/front-matter pages in body text while still extracting cover from page 1
uv run nool-forge book.pdf -o book.epub --start-page 4 --verbose

# Extract or rasterize a specific PDF cover page, or supply an external cover image
uv run nool-forge book.pdf -o book.epub --cover-page 2
uv run nool-forge book.pdf -o book.epub --cover-image cover.png

# Generate a reproducible procedural cover for the EPUB and export it
uv run nool-forge book.pdf -o book.epub --cover-mode generate \
  --cover-preset "Victorian Classic" --cover-seed 42 --export-cover cover.png

# Force OCR or disable OCR explicitly
uv run nool-forge book.pdf --ocr always
uv run nool-forge book.pdf --ocr never

# Override metadata or inspect clean.html + word_joins_audit.txt before packaging
uv run nool-forge book.pdf --title "நூலின் தலைப்பு" --authors "ஆசிரியர்" --prepare-only
```

## Standalone Cover Generation (`nool-forge cover`)

Generate standalone `1600 × 2560` portrait PNGs, editable SVGs, and transparent ornamental asset packs without a PDF:

```bash
# Generate a classic Tamil cover with reproducible seed + SVG + transparent ornament layers
uv run nool-forge cover --title "உங்களில் ஒரு கணேஷ்!" --authors "சுஜாதா" \
  --subtitle "மர்ம நாவல்" --publisher "நூல்ஃபோர்ஜ் பதிப்பகம்" \
  --preset "Victorian Classic" --seed 42 \
  -o cover.png --export-svg cover.svg --export-ornaments ./assets

# List all presets, materials, borders, frames, ornaments, and palettes
uv run nool-forge cover --list-presets
```

### Curated Cover Design Presets

| Preset | Character & Visual Signature |
| :--- | :--- |
| `Victorian Classic` | Double-notched Victorian gold rules, ornate plaques, baroque floral filigree & scrolls. |
| `Antique Leather` | Aged cognac, chocolate, or mahogany leather, triple gold borders, classic nameplates. |
| `Gothic Literature` | Pointed cathedral arches, obsidian/burgundy boards, dramatic antique gold & ivory contrast. |
| `Art Nouveau` | Flowing whiplash curves, curved botanical vines, decorative leaves, sinuous arch frames. |
| `Ornate Floral` | Lush foliate borders, rose/burnished gold, oval medallions & blooming filigree sprays. |
| `Royal Gold` | Deep midnight navy or burgundy boards with opulent circular emblems & scrollwork. |
| `Minimal Vintage` | Restrained hairline borders, subtle corner brackets, ivory/champagne foil, airy spacing. |
| `Geometric Antique` | Stepped Deco-antique borders, interlocking lattice medallions, copper bronze foil. |

See [src/noolforge/README.md](src/noolforge/README.md) for architecture and module details.
