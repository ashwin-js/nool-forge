"""CLI and high-level PDF-to-EPUB 3 orchestration for NoolForge."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sys
from typing import Iterable

import pymupdf

from noolforge.epub_writer import write_epub3, write_preview_artifacts
from noolforge.layout import build_nodes
from noolforge.models import (
    BookMetadata,
    ExtractionMode,
    OcrPolicy,
    PageData,
    load_book_profile,
)
from noolforge.ocr_engine import OcrConfig, TamilOcrEngine, compute_pdf_fingerprint
from noolforge.pdf_ingest import (
    classify_page_extractability,
    extract_book_metadata,
    extract_direct_page,
    extract_tscii_page,
)
from noolforge.styles import resolve_font_files


@dataclass
class ConversionResult:
    """Summary metrics and output paths from converting one PDF."""

    output_epub: Path | None
    clean_html_path: Path
    total_pages: int
    direct_pages: int
    ocr_pages: int
    blank_pages: int
    word_joins: int
    images_count: int
    page_modes: list[tuple[int, ExtractionMode, str]]
    tscii_pages: int = 0


def convert_pdf_to_epub(
    pdf_path: Path,
    output_epub: Path | None = None,
    *,
    title: str | None = None,
    authors: str | None = None,
    publisher: str | None = None,
    language: str = "ta",
    ocr_policy: OcrPolicy = OcrPolicy.AUTO,
    ocr_config: OcrConfig | None = None,
    start_page: int | None = None,
    fonts_dir: Path | None = None,
    build_dir: Path = Path("build"),
    profile_path: Path | None = None,
    prepare_only: bool = False,
    verbose: bool = False,
    ocr_engine: TamilOcrEngine | None = None,
) -> ConversionResult:
    """Convert any Tamil PDF to a clean, Kindle-friendly EPUB 3 book."""
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Input PDF does not exist: {pdf_path}")

    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", pdf_path.stem).strip("_") or "book"
    work_dir = build_dir / slug
    cache_dir = work_dir / "ocr_cache"
    scratch_dir = work_dir / "ocr_tmp"

    profile = load_book_profile(profile_path)
    effective_start = start_page if start_page is not None else profile.start_page
    if effective_start < 1:
        raise ValueError(f"--start-page must be >= 1 (got {effective_start})")

    pdf_fingerprint = compute_pdf_fingerprint(pdf_path)
    engine = ocr_engine or TamilOcrEngine(config=ocr_config or OcrConfig(), cache_dir=cache_dir)

    pages: list[PageData] = []
    page_modes: list[tuple[int, ExtractionMode, str]] = []
    direct_count = 0
    tscii_count = 0
    ocr_count = 0
    blank_count = 0

    with pymupdf.open(pdf_path) as doc:
        metadata = extract_book_metadata(doc, pdf_path)
        if title:
            metadata.title = title
        if authors:
            metadata.authors = authors
        if publisher:
            metadata.publisher = publisher
        metadata.language = language

        total_pages = len(doc)
        if effective_start > total_pages:
            raise ValueError(
                f"--start-page ({effective_start}) exceeds total PDF pages ({total_pages})"
            )

        for idx, page in enumerate(doc, 1):
            if idx < effective_start or idx in profile.skip_pages:
                reason = "before_start_page" if idx < effective_start else "profile_skipped"
                blank_count += 1
                page_modes.append((idx, ExtractionMode.BLANK, reason))
                if verbose:
                    print(f"Page {idx:>3}/{total_pages}: SKIP   ({reason})")
                pages.append(
                    PageData(
                        page_num=idx,
                        width=float(page.rect.width),
                        height=float(page.rect.height),
                        mode=ExtractionMode.BLANK,
                        reason=reason,
                    )
                )
                continue

            mode, reason = classify_page_extractability(page, ocr_policy=ocr_policy)
            page_modes.append((idx, mode, reason))
            if verbose:
                print(f"Page {idx:>3}/{total_pages}: {mode.value.upper():6s} ({reason})")

            if mode == ExtractionMode.BLANK:
                blank_count += 1
                pages.append(
                    PageData(
                        page_num=idx,
                        width=float(page.rect.width),
                        height=float(page.rect.height),
                        mode=ExtractionMode.BLANK,
                        reason=reason,
                    )
                )
            elif mode == ExtractionMode.DIRECT:
                direct_count += 1
                pages.append(extract_direct_page(doc, page, idx, reason=reason))
            elif mode == ExtractionMode.TSCII:
                tscii_count += 1
                pages.append(extract_tscii_page(doc, page, idx, reason=reason))
            else:
                ocr_count += 1
                if not verbose:
                    print(f"OCR page {idx}/{total_pages} ({reason})...", flush=True)
                pages.append(
                    engine.process_page(
                        doc,
                        page,
                        idx,
                        pdf_fingerprint=pdf_fingerprint,
                        scratch_dir=scratch_dir,
                        reason=reason,
                    )
                )

    nodes, images, audit = build_nodes(pages, metadata, profile=profile)
    font_files = resolve_font_files(fonts_dir)

    clean_html_path = write_preview_artifacts(
        work_dir=work_dir,
        nodes=nodes,
        images=images,
        font_files=font_files,
        metadata=metadata,
        audit=audit,
        profile=profile,
    )

    if verbose and audit:
        print(f"Sample word joins ({min(50, len(audit))} of {len(audit)}):")
        for lw, rw, merged in audit[:50]:
            print(f"  {lw} + {rw} -> {merged}")

    final_epub: Path | None = None
    if not prepare_only:
        target_epub = output_epub if output_epub is not None else Path(f"{slug}.epub")
        final_epub = write_epub3(
            output_epub=target_epub,
            nodes=nodes,
            images=images,
            font_files=font_files,
            metadata=metadata,
            profile=profile,
        )

    return ConversionResult(
        output_epub=final_epub,
        clean_html_path=clean_html_path,
        total_pages=len(pages),
        direct_pages=direct_count,
        ocr_pages=ocr_count,
        blank_pages=blank_count,
        word_joins=len(audit),
        images_count=len(images),
        page_modes=page_modes,
        tscii_pages=tscii_count,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nool-forge",
        description=(
            "Convert a Tamil PDF into a Kindle-friendly EPUB 3 book, using local "
            "ocr_tamil only on pages where Tamil text is not cleanly extractable."
        ),
    )
    parser.add_argument("input_pdf", help="Path to source Tamil PDF file")
    parser.add_argument("-o", "--output", default=None, help="Output .epub file path")
    parser.add_argument("--title", default=None, help="Override book title")
    parser.add_argument("--authors", default=None, help="Override author name(s)")
    parser.add_argument("--publisher", default=None, help="Override publisher name")
    parser.add_argument("--language", default="ta", help="EPUB BCP-47 language code (default: ta)")
    parser.add_argument(
        "--ocr",
        choices=[p.value for p in OcrPolicy],
        default=OcrPolicy.AUTO.value,
        help="OCR trigger mode: auto (only unextractable pages), always, or never",
    )
    parser.add_argument("--ocr-dpi", type=int, default=220, help="DPI when rendering pages for OCR")
    parser.add_argument(
        "--ocr-device",
        choices=["auto", "cpu", "cuda"],
        default="auto",
        help="Compute device for ocr_tamil",
    )
    parser.add_argument("--ocr-batch-size", type=int, default=32, help="PARSeq recognition batch size")
    parser.add_argument(
        "--ocr-recognize-thres",
        type=float,
        default=0.55,
        help="Minimum word recognition confidence for ocr_tamil (0.0-1.0)",
    )
    parser.add_argument("--tamil-model-path", default=None, help="Local PARSeq Tamil checkpoint path")
    parser.add_argument("--detect-model-path", default=None, help="Local CRAFT detector weights path")
    parser.add_argument(
        "--start-page",
        type=int,
        default=None,
        help="1-based PDF page number from which text extraction begins, ignoring earlier pages like covers (default: 1)",
    )
    parser.add_argument("--fonts-dir", default=None, help="Custom directory of .ttf/.otf Tamil fonts")
    parser.add_argument("--build-dir", default="build", help="Directory for preview/cache artifacts")
    parser.add_argument("--profile", default=None, help="Optional JSON file with book-specific overrides")
    parser.add_argument("--no-cache", action="store_true", help="Disable per-page OCR disk caching")
    parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="Only generate build/<slug>/clean.html and audit log without writing .epub",
    )
    parser.add_argument("--verbose", action="store_true", help="Print per-page mode and word-join logs")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    ocr_cfg = OcrConfig(
        dpi=args.ocr_dpi,
        device=args.ocr_device,
        batch_size=args.ocr_batch_size,
        recognize_thres=args.ocr_recognize_thres,
        tamil_model_path=args.tamil_model_path,
        detect_model_path=args.detect_model_path,
        use_cache=not args.no_cache,
    )

    try:
        res = convert_pdf_to_epub(
            pdf_path=Path(args.input_pdf),
            output_epub=Path(args.output) if args.output else None,
            title=args.title,
            authors=args.authors,
            publisher=args.publisher,
            language=args.language,
            ocr_policy=OcrPolicy(args.ocr),
            ocr_config=ocr_cfg,
            start_page=args.start_page,
            fonts_dir=Path(args.fonts_dir) if args.fonts_dir else None,
            build_dir=Path(args.build_dir),
            profile_path=Path(args.profile) if args.profile else None,
            prepare_only=args.prepare_only,
            verbose=args.verbose,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Pages: {res.total_pages} "
        f"(direct={res.direct_pages}, tscii={res.tscii_pages}, ocr={res.ocr_pages}, blank={res.blank_pages}) | "
        f"Images: {res.images_count} | Word joins: {res.word_joins}"
    )
    print(f"Prepared clean HTML: {res.clean_html_path}")
    if res.output_epub is not None:
        print(f"Generated EPUB 3: {res.output_epub.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
