# NoolForge Architecture

NoolForge implements a local, two-path PDF-to-EPUB 3 pipeline that chooses automatically between direct PDF text extraction and on-device Tamil OCR per page.

---

## End-to-End Architecture

```mermaid
flowchart LR
    PDF["Source PDF"] --> CLASSIFY["pdf_ingest.py<br/>(Per-page extractability check)"]
    CLASSIFY -->|"Clean Unicode Tamil / valid text"| DIRECT["Direct Extraction<br/>(PyMuPDF text, fonts, TOC, images)"]
    CLASSIFY -->|"Scanned / Corrupted / Legacy font"| OCR["ocr_engine.py<br/>(Local ocr_tamil CRAFT + PARSeq + cache)"]
    DIRECT --> IR["PageData IR"]
    OCR --> IR
    IR --> LAYOUT["layout.py + tamil_text.py<br/>(Headings, poems, lists, word-wrap repair)"]
    LAYOUT --> EPUB["epub_writer.py + styles.py<br/>(Pure-Python EPUB 3 + Noto Tamil fonts)"]
    EPUB --> OUT["book.epub"]
```

---

## Package Structure

| Path | Role |
| :--- | :--- |
| [cli.py](file:///home/ashwin/noolforge/src/noolforge/cli.py) | CLI entry point (`nool-forge`) and `convert_pdf_to_epub()` orchestrator. |
| [models.py](file:///home/ashwin/noolforge/src/noolforge/models.py) | Shared IR dataclasses (`ExtractionMode`, `PageData`, `PageBlock`, `ContentNode`, `BookProfile`). |
| [pdf_ingest.py](file:///home/ashwin/noolforge/src/noolforge/pdf_ingest.py) | Per-page extractability classifier, direct PyMuPDF text/font/image extraction, and OCR PNG rendering. |
| [tscii_converter.py](file:///home/ashwin/noolforge/src/noolforge/tscii_converter.py) | Detects and converts standard TSCII 1.7 and hybrid PDF-TSCII pages to Unicode Tamil without OCR. |
| [ocr_engine.py](file:///home/ashwin/noolforge/src/noolforge/ocr_engine.py) | Lazy local `ocr_tamil` (`gnana70/tamil_ocr`) wrapper with per-page JSON caching and column-aware block reconstruction. |
| [tamil_text.py](file:///home/ashwin/noolforge/src/noolforge/tamil_text.py) | Tamil morphological line-wrap rejoining (`should_join_without_space`), interior corpus `vocab`, and NFC text normalization. |
| [layout.py](file:///home/ashwin/noolforge/src/noolforge/layout.py) | Margin header/footer stripping, chapter/heading classification, poems, lists, figures, and cross-page paragraph merging. |
| [styles.py](file:///home/ashwin/noolforge/src/noolforge/styles.py) | Bundled Noto Tamil `@font-face` CSS and XHTML fragment rendering. |
| [epub_writer.py](file:///home/ashwin/noolforge/src/noolforge/epub_writer.py) | Pure-Python EPUB 3 (`content.opf`, `nav.xhtml`, `toc.ncx`, chapter XHTMLs, uncompressed `mimetype`) and preview staging. |
| [fonts/](file:///home/ashwin/noolforge/src/noolforge/fonts) | Bundled `NotoSerifTamil-{Regular,Bold}.ttf` and `NotoSansTamil-{Regular,Bold}.ttf`. |

---

## Extractability Detection (`--ocr auto`)

For each page, `classify_page_extractability()` selects `OCR` only when needed:
- **Blank (`BLANK`)**: Fewer than 5 non-whitespace characters and `< 5%` image coverage.
- **Image-only / Scanner watermark (`OCR`)**: `< 15` non-whitespace characters, or `< 60` characters overlaid on a large (`> 55%` page area) raster scan.
- **Corrupted glyph mapping (`OCR`)**: `> 2%` replacement characters (`\ufffd`), Private Use Area (`U+E000..U+F8FF`), control chars, or `(cid:...)` placeholders.
- **Legacy non-Unicode Tamil fonts (`OCR`)**: Zero Unicode Tamil (`U+0B80..U+0BFF`) paired with known legacy Tamil font names (Bamini, TAB, TAM, TSCII, Vanavil, ShreeLipi, etc.), Latin-1 Supplement glyph density (`> 5%`), mid-word legacy symbols (`;`, `[`, `]`, `@`, `~`), or high vowelless ASCII token density.
- **Clean digital pages (`DIRECT`)**: Extracted directly from PyMuPDF with exact font sizes, bold/italic styles, embedded illustrations, and PDF outline bookmarks.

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
