# NoolForge Architecture

NoolForge implements a multi-path PDF-to-EPUB 3 pipeline that chooses automatically between direct PDF text extraction, TSCII decoding, and PaddleOCR (local PP-OCRv5 Tamil by default, or Baidu AI Studio / OpenParser APIs when a token is provided) per page, paired with an EPUB 3 cover extraction and procedural cover design engine.

---

## End-to-End Architecture

```mermaid
flowchart LR
    PDF["Source PDF"] --> CLASSIFY["pdf_ingest.py<br/>(Per-page extractability + cover check)"]
    CLASSIFY -->|"Clean Unicode Tamil / valid text"| DIRECT["Direct Extraction<br/>(PyMuPDF text, fonts, TOC, images)"]
    CLASSIFY -->|"Scanned / Corrupted / Legacy font"| OCR["ocr_engine.py<br/>(Local PP-OCRv5 Tamil or Baidu/OpenParser API + v2 cache)"]
    CLASSIFY -->|"Cover found / --cover-page"| COVER_PDF["Extracted / Rasterized Cover"]
    CLASSIFY -->|"No cover / --cover-mode generate"| COVER_GEN["cover/ Engine<br/>(SVG + resvg-py 1600x2560)"]
    DIRECT --> IR["PageData IR"]
    OCR --> IR
    IR --> LAYOUT["layout.py + tamil_text.py<br/>(Headings, poems, lists, word-wrap repair)"]
    COVER_PDF --> EPUB
    COVER_GEN --> EPUB
    LAYOUT --> EPUB["epub_writer.py + styles.py<br/>(Pure-Python EPUB 3 + Noto fonts + cover)"]
    EPUB --> OUT["book.epub"]
```

---

## Package Structure

| Path | Role |
| :--- | :--- |
| [cli.py](file:///home/ashwin/nool-forge/src/noolforge/cli.py) | CLI entry point (`nool-forge` and `nool-forge cover`) and `convert_pdf_to_epub()` orchestrator. |
| [models.py](file:///home/ashwin/nool-forge/src/noolforge/models.py) | Shared IR dataclasses (`ExtractionMode`, `CoverMode`, `PageData`, `PageBlock`, `ContentNode`, `BookProfile`). |
| [pdf_ingest.py](file:///home/ashwin/nool-forge/src/noolforge/pdf_ingest.py) | Per-page extractability classifier, cover image extraction/rasterization, direct PyMuPDF extraction, and OCR PNG rendering. |
| [tscii_converter.py](file:///home/ashwin/nool-forge/src/noolforge/tscii_converter.py) | Detects and converts standard TSCII 1.7 and hybrid PDF-TSCII pages to Unicode Tamil without OCR. |
| [ocr_engine.py](file:///home/ashwin/nool-forge/src/noolforge/ocr_engine.py) | Dual-mode PaddleOCR wrapper (local `PP-OCRv5_mobile_det` + `ta_PP-OCRv5_mobile_rec` by default, or Baidu AI Studio / OpenParser cloud APIs when env tokens are set) with per-page v2 JSON caching and column-aware block reconstruction. |
| [tamil_text.py](file:///home/ashwin/nool-forge/src/noolforge/tamil_text.py) | Tamil morphological line-wrap rejoining (`should_join_without_space`), interior corpus `vocab`, and NFC text normalization. |
| [layout.py](file:///home/ashwin/nool-forge/src/noolforge/layout.py) | Margin header/footer stripping, chapter/heading classification, poems, lists, figures, and cross-page paragraph merging. |
| [styles.py](file:///home/ashwin/nool-forge/src/noolforge/styles.py) | Bundled Noto Tamil `@font-face` CSS and cover/body XHTML fragment rendering. |
| [epub_writer.py](file:///home/ashwin/nool-forge/src/noolforge/epub_writer.py) | Pure-Python EPUB 3 (`content.opf` with `cover-image`, `nav.xhtml`, `toc.ncx`, `cover.xhtml`, uncompressed `mimetype`) and preview staging. |
| [cover/](file:///home/ashwin/nool-forge/src/noolforge/cover) | Modular procedural `1600 × 2560` SVG + `resvg-py` cover design engine (`palette`, `backgrounds`, `borders`, `ornaments`, `frames`, `typography`, `presets`, `engine`, `renderer`). |
| [fonts/](file:///home/ashwin/nool-forge/src/noolforge/fonts) | Bundled `NotoSerifTamil-{Regular,Bold}.ttf`, `NotoSansTamil-{Regular,Bold}.ttf`, `NotoSerif-{Regular,Bold}.ttf`, and `CormorantGaramond-{Regular,Bold}.ttf`. |

---

## Extractability Detection (`--ocr auto`)

For each page, `classify_page_extractability()` selects `OCR` only when needed:
- **Blank (`BLANK`)**: Fewer than 5 non-whitespace characters and `< 5%` image coverage.
- **Image-only / Scanner watermark (`OCR`)**: `< 15` non-whitespace characters, or `< 60` characters overlaid on a large (`> 55%` page area) raster scan.
- **Corrupted glyph mapping (`OCR`)**: `> 2%` replacement characters (`\ufffd`), Private Use Area (`U+E000..U+F8FF`), control chars, or `(cid:...)` placeholders.
- **Legacy non-Unicode Tamil fonts (`OCR`)**: Zero Unicode Tamil (`U+0B80..U+0BFF`) paired with known legacy Tamil font names (Bamini, TAB, TAM, TSCII, Vanavil, ShreeLipi, etc.), Latin-1 Supplement glyph density (`> 5%`), mid-word legacy symbols (`;`, `[`, `]`, `@`, `~`), or high vowelless ASCII token density.
- **Clean digital pages (`DIRECT`)**: Extracted directly from PyMuPDF with exact font sizes, bold/italic styles, embedded illustrations, and PDF outline bookmarks.

---

## Cover Pipeline (`--cover-mode`)

- `auto` (default): Inspects page 1 for a prominent embedded raster cover image (`>= 55%` area, or `>= 35%` when `< 60` text characters). If none is found, prompts interactively on a TTY for a PDF page number or falls back cleanly to procedural cover generation.
- `pdf`: Extracts or rasterizes `--cover-page N` (default `1`) at print resolution.
- `generate`: Generates a bespoke `1600 × 2560` leather-and-foil cover using `CoverDesignEngine` + `resvg-py` + HarfBuzz shaping (`uharfbuzz`).
- `none`: Uses the minimal typographic XHTML cover fallback without embedding a raster cover image.

---

## Optional Book Profiles (`--profile`)

To apply book-specific chapter title overrides, literal OCR replacements, skipped front-matter pages, or custom colophon text without hardcoding them in source, pass `--profile book_profile.json`:

```json
{
  "start_page": 7,
  "skip_pages": [10, 32],
  "chapter_title_overrides": {
    "7": ["முன்னுரை", "ch-foreword"]
  },
  "literal_fixes": [
    ["typo", "fixed"]
  ],
  "hyphen_keep_pairs": [
    ["வேல்ஸி-", "ராயல்"]
  ],
  "colophon_lines": [
    "நூலின் பெயர்",
    "ஆசிரியர்"
  ]
}
```
