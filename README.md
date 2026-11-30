# NoolForge

**Forging Tamil literature for the digital age.**

NoolForge converts Tamil PDFs directly into clean, reflowable, Kindle-friendly EPUB 3 books on your local machine—without cloud OCR APIs or external Calibre dependencies.

## Features

- **Smart Per-Page Routing (`DIRECT`, `TSCII`, `OCR`)**: Inspects each PDF page with PyMuPDF (`pymupdf`). Clean Unicode Tamil PDFs are extracted directly in seconds with zero OCR overhead.
- **Automatic TSCII-to-Unicode Conversion**: Detects both standard TSCII 1.7 (`open-tamil`) and hybrid PDF-TSCII glyph encodings (visual-order / partial-Unicode TSCII PDFs) and converts them directly to clean Unicode Tamil without invoking OCR.
- **Local Tamil OCR Fallback (`ocr_tamil`)**: Automatically triggers [`gnana70/tamil_ocr`](https://github.com/gnana70/tamil_ocr) (CRAFT + PARSeq) only on pages where text is scanned/image-only, corrupted (`\ufffd`, PUA, unresolved CID), or uses non-TSCII legacy fonts (e.g., Bamini, TAB, TAM, Vanavil).
- **Tamil Morphological Line-Wrap Repair**: Rejoins broken print-wrapped Tamil words using Unicode combining/pulli rules, bound suffixes, and corpus interior vocabulary verification, while preserving colloquial Tamil.
- **Pure-Python Kindle-Friendly EPUB 3**: Generates chapter-split XHTML 5, EPUB 3 `nav.xhtml`, backward-compatible `toc.ncx`, embedded Noto Serif & Sans Tamil fonts, and responsive images.

## Installation

```bash
uv sync
```

## Usage

```bash
# Automatic mode (uses local ocr_tamil only for non-extractable pages)
uv run nool-forge book.pdf -o book.epub --verbose

# Skip cover/front-matter pages and begin extraction from page 4
uv run nool-forge book.pdf -o book.epub --start-page 4 --verbose

# Force OCR or disable OCR explicitly
uv run nool-forge book.pdf --ocr always
uv run nool-forge book.pdf --ocr never

# Override metadata or inspect clean.html + word_joins_audit.txt before packaging
uv run nool-forge book.pdf --title "நூலின் தலைப்பு" --authors "ஆசிரியர்" --prepare-only
```

See [src/noolforge/README.md](src/noolforge/README.md) for architecture and module details.
