"""CLI and high-level PDF-to-EPUB 3 orchestration for NoolForge."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import io
from pathlib import Path
import re
import sys
from typing import Iterable

from PIL import Image
import pymupdf

from noolforge.cover import (
    BACKGROUNDS,
    BORDER_STYLES,
    DENSITY_LEVELS,
    FONT_CHOICES,
    FRAME_STYLES,
    ORNAMENT_KINDS,
    PALETTES,
    PRESETS,
    CoverConfig,
    CoverDesignEngine,
    export_ornament_assets,
    render_spec,
)
from noolforge.epub_writer import write_epub3, write_preview_artifacts
from noolforge.layout import build_nodes
from noolforge.models import (
    BookMetadata,
    CoverMode,
    ExtractionMode,
    OcrMode,
    OcrPolicy,
    OcrProvider,
    PageData,
    load_book_profile,
)
from noolforge.ocr_engine import OcrConfig, PaddleOcrEngine, compute_pdf_fingerprint
from noolforge.pdf_ingest import (
    classify_page_extractability,
    extract_book_metadata,
    extract_direct_page,
    extract_pdf_cover_image,
    extract_tscii_page,
    load_external_cover_image,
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
    cover_source: str = "none"
    cover_seed: int | None = None
    cover_preset: str | None = None
    ocr_backend: str = ""


def _is_interactive_tty() -> bool:
    """Return True if stdin is attached to an interactive terminal."""
    try:
        return bool(sys.stdin.isatty())
    except Exception:
        return False


def _prompt_cover_page(pdf_name: str, total_pages: int) -> int | None:
    """Prompt interactively for a PDF cover page number or Enter to generate procedurally."""
    prompt = (
        f"No cover image detected on page 1 of {pdf_name} ({total_pages} pages).\n"
        f"Enter PDF page number (1-{total_pages}) for cover, or press Enter to generate one: "
    )
    try:
        raw = input(prompt).strip()
    except EOFError:
        return None
    if not raw:
        return None
    if not raw.isdigit():
        raise ValueError(f"Invalid cover page number: {raw!r}")
    page_num = int(raw)
    if page_num < 1 or page_num > total_pages:
        raise ValueError(f"Cover page {page_num} out of range (1..{total_pages})")
    return page_num


def _write_exported_cover(
    export_path: Path,
    cover_image: tuple[bytes, str] | None,
    cover_svg: str | None,
) -> None:
    """Write generated or extracted cover artwork to an external file path."""
    export_path.parent.mkdir(parents=True, exist_ok=True)
    suffix = export_path.suffix.lower()
    if suffix == ".svg":
        if cover_svg is None:
            raise ValueError("SVG export via --export-cover is only available for generated covers")
        export_path.write_text(cover_svg, encoding="utf-8")
        return
    if cover_image is None:
        raise ValueError("No cover image available to export (cover mode is 'none')")
    raw_bytes, ext = cover_image
    if suffix in (".jpg", ".jpeg") and ext != "jpg":
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im.convert("RGB").save(export_path, format="JPEG", quality=94)
        return
    if suffix == ".png" and ext != "png":
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im.save(export_path, format="PNG")
        return
    export_path.write_bytes(raw_bytes)


def _resolve_book_cover(
    doc: pymupdf.Document,
    pdf_path: Path,
    metadata: BookMetadata,
    *,
    cover_mode: CoverMode,
    cover_page: int | None,
    cover_image: Path | None,
    cover_preset: str | None,
    cover_seed: int | None,
    cover_palette: str | None,
    cover_background: str | None,
    cover_density: str | None,
    cover_font: str,
    fonts_dir: Path | None,
) -> tuple[str, int | None, str | None, str | None]:
    """Resolve cover image bytes for EPUB embedding and return (source, seed, preset, svg)."""
    if cover_page is not None and (cover_page < 1 or cover_page > len(doc)):
        raise ValueError(f"--cover-page ({cover_page}) must be between 1 and {len(doc)}")

    if cover_mode == CoverMode.NONE:
        metadata.cover_image = None
        return "none", None, None, None

    if cover_image is not None:
        metadata.cover_image = load_external_cover_image(cover_image)
        return "external", None, None, None

    def _generate_procedural() -> tuple[str, int | None, str | None, str | None]:
        engine = CoverDesignEngine()
        cfg = CoverConfig(
            title=metadata.title,
            authors=metadata.authors,
            subtitle=metadata.subtitle,
            publisher=metadata.publisher,
            preset=cover_preset,
            seed=cover_seed,
            background=cover_background,
            palette=cover_palette,
            density=cover_density,
            font=cover_font,
        )
        spec = engine.generate_spec(cfg)
        res = render_spec(spec, fonts_dir=fonts_dir)
        metadata.cover_image = (res.png_bytes, "png")
        return "generated", res.spec.seed, res.spec.preset_name, res.svg_str

    if cover_mode == CoverMode.GENERATE:
        return _generate_procedural()

    if cover_mode == CoverMode.PDF:
        target = cover_page if cover_page is not None else 1
        metadata.cover_image = extract_pdf_cover_image(doc, page_num=target, allow_rasterize=True)
        return "pdf", None, None, None

    # CoverMode.AUTO
    if cover_page is not None:
        metadata.cover_image = extract_pdf_cover_image(
            doc, page_num=cover_page, allow_rasterize=True
        )
        return "pdf", None, None, None

    extracted = extract_pdf_cover_image(doc, page_num=1, allow_rasterize=False)
    if extracted is not None:
        metadata.cover_image = extracted
        return "pdf", None, None, None

    if _is_interactive_tty():
        chosen_page = _prompt_cover_page(pdf_path.name, len(doc))
        if chosen_page is not None:
            metadata.cover_image = extract_pdf_cover_image(
                doc, page_num=chosen_page, allow_rasterize=True
            )
            return "pdf", None, None, None

    return _generate_procedural()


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
    ocr_engine: PaddleOcrEngine | None = None,
    cover_mode: CoverMode = CoverMode.AUTO,
    cover_page: int | None = None,
    cover_image: Path | None = None,
    cover_preset: str | None = None,
    cover_seed: int | None = None,
    cover_palette: str | None = None,
    cover_background: str | None = None,
    cover_density: str | None = None,
    cover_font: str = "auto",
    cover_subtitle: str | None = None,
    export_cover: Path | None = None,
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
    engine = ocr_engine or PaddleOcrEngine(config=ocr_config or OcrConfig(), cache_dir=cache_dir)

    page_slots: dict[int, PageData] = {}
    ocr_specs: list[tuple[int, pymupdf.Page, str]] = []
    page_modes: list[tuple[int, ExtractionMode, str]] = []
    direct_count = 0
    tscii_count = 0
    ocr_count = 0
    blank_count = 0
    ocr_backend_summary = ""

    with pymupdf.open(pdf_path) as doc:
        metadata = extract_book_metadata(doc, pdf_path)
        if title:
            metadata.title = title
        if authors:
            metadata.authors = authors
        if publisher:
            metadata.publisher = publisher
        if cover_subtitle:
            metadata.subtitle = cover_subtitle
        metadata.language = language

        total_pages = len(doc)
        if effective_start > total_pages:
            raise ValueError(
                f"--start-page ({effective_start}) exceeds total PDF pages ({total_pages})"
            )

        cover_source, used_cover_seed, used_cover_preset, cover_svg = _resolve_book_cover(
            doc,
            pdf_path,
            metadata,
            cover_mode=cover_mode,
            cover_page=cover_page,
            cover_image=cover_image,
            cover_preset=cover_preset,
            cover_seed=cover_seed,
            cover_palette=cover_palette,
            cover_background=cover_background,
            cover_density=cover_density,
            cover_font=cover_font,
            fonts_dir=fonts_dir,
        )
        if verbose:
            extra = f", preset={used_cover_preset}, seed={used_cover_seed}" if used_cover_seed else ""
            print(f"Cover: {cover_source}{extra}")

        for idx, page in enumerate(doc, 1):
            if idx < effective_start or idx in profile.skip_pages:
                reason = "before_start_page" if idx < effective_start else "profile_skipped"
                blank_count += 1
                page_modes.append((idx, ExtractionMode.BLANK, reason))
                if verbose:
                    print(f"Page {idx:>3}/{total_pages}: SKIP   ({reason})")
                page_slots[idx] = PageData(
                    page_num=idx,
                    width=float(page.rect.width),
                    height=float(page.rect.height),
                    mode=ExtractionMode.BLANK,
                    reason=reason,
                )
                continue

            mode, reason = classify_page_extractability(page, ocr_policy=ocr_policy)
            page_modes.append((idx, mode, reason))
            if verbose:
                print(f"Page {idx:>3}/{total_pages}: {mode.value.upper():6s} ({reason})")

            if mode == ExtractionMode.BLANK:
                blank_count += 1
                page_slots[idx] = PageData(
                    page_num=idx,
                    width=float(page.rect.width),
                    height=float(page.rect.height),
                    mode=ExtractionMode.BLANK,
                    reason=reason,
                )
            elif mode == ExtractionMode.DIRECT:
                direct_count += 1
                page_slots[idx] = extract_direct_page(doc, page, idx, reason=reason)
            elif mode == ExtractionMode.TSCII:
                tscii_count += 1
                page_slots[idx] = extract_tscii_page(doc, page, idx, reason=reason)
            else:
                ocr_count += 1
                ocr_specs.append((idx, page, reason))

        if ocr_specs:
            if hasattr(engine, "resolve_backend"):
                ocr_backend_summary = engine.resolve_backend().summary
            if verbose:
                label = ocr_backend_summary or "custom"
                print(f"OCR backend: {label} ({len(ocr_specs)} page(s))")
            elif ocr_backend_summary:
                print(f"OCR ({ocr_backend_summary}): processing {len(ocr_specs)} page(s)...", flush=True)

            if hasattr(engine, "process_pages") and type(engine).process_page is PaddleOcrEngine.process_page:
                ocr_results = engine.process_pages(
                    doc,
                    ocr_specs,
                    pdf_fingerprint=pdf_fingerprint,
                    scratch_dir=scratch_dir,
                )
                page_slots.update(ocr_results)
            else:
                for idx, page, reason in ocr_specs:
                    if not verbose:
                        print(f"OCR page {idx}/{total_pages} ({reason})...", flush=True)
                    page_slots[idx] = engine.process_page(
                        doc,
                        page,
                        idx,
                        pdf_fingerprint=pdf_fingerprint,
                        scratch_dir=scratch_dir,
                        reason=reason,
                    )

        pages = [page_slots[idx] for idx in range(1, total_pages + 1)]

    if export_cover is not None:
        _write_exported_cover(export_cover, metadata.cover_image, cover_svg)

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
        cover_source=cover_source,
        cover_seed=used_cover_seed,
        cover_preset=used_cover_preset,
        ocr_backend=ocr_backend_summary,
    )


def _format_cover_catalog() -> str:
    """Format available cover presets, materials, borders, frames, ornaments, and palettes."""
    lines = ["Presets:"]
    for preset in PRESETS.values():
        lines.append(f"  - {preset.name}: {preset.description}")
    lines.append("\nBackgrounds: " + ", ".join(BACKGROUNDS))
    lines.append("Palettes: " + ", ".join(PALETTES))
    lines.append("Borders: " + ", ".join(BORDER_STYLES))
    lines.append("Frames: " + ", ".join(FRAME_STYLES))
    lines.append("Ornaments: " + ", ".join(ORNAMENT_KINDS))
    lines.append("Densities: " + ", ".join(DENSITY_LEVELS))
    lines.append("Fonts: " + ", ".join(FONT_CHOICES))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nool-forge",
        description=(
            "Convert a Tamil PDF into a Kindle-friendly EPUB 3 book, using PaddleOCR "
            "(local PP-OCRv5 or cloud API) only on pages where Tamil text is not cleanly extractable."
        ),
    )
    parser.add_argument("input_pdf", nargs="?", help="Path to source Tamil PDF file")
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
    parser.add_argument(
        "--ocr-mode",
        choices=[m.value for m in OcrMode],
        default=OcrMode.AUTO.value,
        help="OCR backend mode: auto (API if env token is set, else local), local, or api",
    )
    parser.add_argument(
        "--ocr-provider",
        choices=[p.value for p in OcrProvider],
        default=OcrProvider.AUTO.value,
        help="Cloud OCR provider when API mode is active: auto (Baidu first, then OpenParser), baidu, or openparser",
    )
    parser.add_argument("--ocr-dpi", type=int, default=220, help="DPI when rendering pages for OCR")
    parser.add_argument(
        "--ocr-device",
        choices=["auto", "cpu", "gpu", "cuda"],
        default="auto",
        help="Compute device for local PaddleOCR",
    )
    parser.add_argument(
        "--ocr-score-thres",
        type=float,
        default=0.35,
        help="Minimum OCR text confidence threshold (0.0-1.0)",
    )
    parser.add_argument(
        "--ocr-det-model",
        default="PP-OCRv5_mobile_det",
        help="Local PaddleOCR text detection model name (default: PP-OCRv5_mobile_det)",
    )
    parser.add_argument(
        "--ocr-rec-model",
        default="ta_PP-OCRv5_mobile_rec",
        help="Local PaddleOCR Tamil recognition model name (default: ta_PP-OCRv5_mobile_rec)",
    )
    parser.add_argument("--ocr-det-model-dir", default=None, help="Local directory for custom PaddleOCR detection weights")
    parser.add_argument("--ocr-rec-model-dir", default=None, help="Local directory for custom PaddleOCR recognition weights")
    parser.add_argument(
        "--ocr-rec-hf-repo",
        default=None,
        help="Optional Hugging Face repo ID for custom PaddleOCR recognition weights (downloaded via huggingface_hub)",
    )
    parser.add_argument(
        "--ocr-api-model",
        default=None,
        help="Cloud OCR model override (default: PaddleOCR-VL-1.6 for Baidu, paddleocr-vl-1.6 for OpenParser)",
    )
    parser.add_argument(
        "--ocr-api-batch-size",
        type=int,
        default=15,
        help="Max OCR pages bundled per image-only PDF chunk in API mode (default: 15)",
    )
    parser.add_argument(
        "--ocr-doc-orientation",
        action="store_true",
        help="Enable document orientation classification in PaddleOCR",
    )
    parser.add_argument(
        "--ocr-textline-orientation",
        action="store_true",
        help="Enable textline orientation classification in local PaddleOCR",
    )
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
    parser.add_argument(
        "--cover-mode",
        choices=[m.value for m in CoverMode],
        default=CoverMode.AUTO.value,
        help="Cover mode: auto (extract page 1 or generate), pdf, generate, or none",
    )
    parser.add_argument(
        "--cover-page",
        type=int,
        default=None,
        help="1-based PDF page number to extract or rasterize as book cover",
    )
    parser.add_argument(
        "--cover-image",
        default=None,
        help="Path to an external PNG/JPEG cover image to embed",
    )
    parser.add_argument(
        "--cover-preset",
        default=None,
        help="Procedural cover design preset (e.g., 'Victorian Classic', 'Art Nouveau')",
    )
    parser.add_argument(
        "--cover-seed",
        type=int,
        default=None,
        help="Deterministic integer seed for procedural cover generation",
    )
    parser.add_argument("--cover-palette", default=None, help="Metallic foil ink palette override")
    parser.add_argument("--cover-background", default=None, help="Leather/material background override")
    parser.add_argument(
        "--cover-density",
        choices=list(DENSITY_LEVELS),
        default=None,
        help="Procedural cover ornament density",
    )
    parser.add_argument(
        "--cover-font",
        choices=list(FONT_CHOICES),
        default="auto",
        help="Typography font override for procedural covers",
    )
    parser.add_argument("--cover-subtitle", default=None, help="Optional subtitle rendered on cover")
    parser.add_argument(
        "--export-cover",
        default=None,
        help="Save extracted or generated cover image (.png, .jpg, or .svg) outside the EPUB",
    )
    parser.add_argument(
        "--list-cover-presets",
        action="store_true",
        help="Print available cover presets, materials, borders, frames, ornaments, and palettes",
    )
    parser.add_argument("--verbose", action="store_true", help="Print per-page mode and word-join logs")
    return parser


def build_cover_parser() -> argparse.ArgumentParser:
    """Build argument parser for `nool-forge cover ...` standalone generator."""
    parser = argparse.ArgumentParser(
        prog="nool-forge cover",
        description="Procedurally generate a bespoke 1600x2560 classic Tamil/English book cover.",
    )
    parser.add_argument("--title", default=None, help="Book title")
    parser.add_argument("--authors", default="", help="Author name(s)")
    parser.add_argument("--subtitle", default="", help="Optional book subtitle")
    parser.add_argument("--publisher", default="", help="Optional publisher imprint")
    parser.add_argument("--preset", default=None, help="Curated design family preset")
    parser.add_argument("--seed", type=int, default=None, help="Deterministic integer seed")
    parser.add_argument("--background", default=None, help="Leather/material background override")
    parser.add_argument("--palette", default=None, help="Metallic foil palette override")
    parser.add_argument("--border", default=None, help="Border pattern override")
    parser.add_argument("--frame", default=None, help="Central title frame/plaque override")
    parser.add_argument(
        "--density",
        choices=list(DENSITY_LEVELS),
        default=None,
        help="Ornament density",
    )
    parser.add_argument(
        "--font",
        choices=list(FONT_CHOICES),
        default="auto",
        help="Typography font override",
    )
    parser.add_argument("--fonts-dir", default=None, help="Custom directory of .ttf/.otf fonts")
    parser.add_argument("-o", "--output", default="cover.png", help="Output PNG path (default: cover.png)")
    parser.add_argument("--export-svg", default=None, help="Optional output SVG path")
    parser.add_argument(
        "--export-ornaments",
        default=None,
        help="Directory to export transparent border/ornaments/frame SVG+PNG assets",
    )
    parser.add_argument(
        "--list-presets",
        action="store_true",
        help="List all cover presets, materials, borders, frames, ornaments, and palettes",
    )
    return parser


def _run_cover_subcommand(argv: list[str]) -> int:
    parser = build_cover_parser()
    args = parser.parse_args(argv)
    if args.list_presets:
        print(_format_cover_catalog())
        return 0
    if not args.title:
        parser.error("the following arguments are required: --title")

    try:
        engine = CoverDesignEngine()
        spec = engine.generate_spec(
            CoverConfig(
                title=args.title,
                authors=args.authors,
                subtitle=args.subtitle,
                publisher=args.publisher,
                preset=args.preset,
                seed=args.seed,
                background=args.background,
                palette=args.palette,
                border=args.border,
                frame=args.frame,
                density=args.density,
                font=args.font,
            )
        )
        fonts_dir = Path(args.fonts_dir) if args.fonts_dir else None
        res = render_spec(spec, fonts_dir=fonts_dir)

        out_png = Path(args.output)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        out_png.write_bytes(res.png_bytes)

        if args.export_svg:
            svg_path = Path(args.export_svg)
            svg_path.parent.mkdir(parents=True, exist_ok=True)
            svg_path.write_text(res.svg_str, encoding="utf-8")

        exported: list[Path] = []
        if args.export_ornaments:
            exported = export_ornament_assets(spec, Path(args.export_ornaments), fonts_dir=fonts_dir)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Cover generated: {res.width}x{res.height} | preset={spec.preset_name} | "
        f"seed={spec.seed} | bg={spec.background_name} | border={spec.border_name} | frame={spec.frame_name}"
    )
    print(f"Saved PNG: {out_png.resolve()}")
    if args.export_svg:
        print(f"Saved SVG: {Path(args.export_svg).resolve()}")
    if exported:
        print(f"Exported {len(exported)} transparent ornament assets to: {Path(args.export_ornaments).resolve()}")
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    raw_argv = list(argv) if argv is not None else sys.argv[1:]
    if raw_argv and raw_argv[0] == "cover":
        return _run_cover_subcommand(raw_argv[1:])

    parser = build_parser()
    args = parser.parse_args(raw_argv)

    if args.list_cover_presets:
        print(_format_cover_catalog())
        return 0
    if not args.input_pdf:
        parser.error("the following arguments are required: input_pdf")

    ocr_cfg = OcrConfig(
        mode=OcrMode(args.ocr_mode),
        provider=OcrProvider(args.ocr_provider),
        dpi=args.ocr_dpi,
        device=args.ocr_device,
        score_thres=args.ocr_score_thres,
        det_model_name=args.ocr_det_model,
        rec_model_name=args.ocr_rec_model,
        det_model_dir=args.ocr_det_model_dir,
        rec_model_dir=args.ocr_rec_model_dir,
        rec_hf_repo=args.ocr_rec_hf_repo,
        use_doc_orientation=args.ocr_doc_orientation,
        use_textline_orientation=args.ocr_textline_orientation,
        api_model=args.ocr_api_model,
        api_batch_size=args.ocr_api_batch_size,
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
            cover_mode=CoverMode(args.cover_mode),
            cover_page=args.cover_page,
            cover_image=Path(args.cover_image) if args.cover_image else None,
            cover_preset=args.cover_preset,
            cover_seed=args.cover_seed,
            cover_palette=args.cover_palette,
            cover_background=args.cover_background,
            cover_density=args.cover_density,
            cover_font=args.cover_font,
            cover_subtitle=args.cover_subtitle,
            export_cover=Path(args.export_cover) if args.export_cover else None,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    cover_summary = f"Cover: {res.cover_source}"
    if res.cover_preset and res.cover_seed is not None:
        cover_summary += f" (preset={res.cover_preset}, seed={res.cover_seed})"
    ocr_summary = f" | OCR: {res.ocr_backend}" if res.ocr_backend else ""
    print(
        f"Pages: {res.total_pages} "
        f"(direct={res.direct_pages}, tscii={res.tscii_pages}, ocr={res.ocr_pages}, blank={res.blank_pages}) | "
        f"Images: {res.images_count} | Word joins: {res.word_joins} | {cover_summary}{ocr_summary}"
    )
    print(f"Prepared clean HTML: {res.clean_html_path}")
    if res.output_epub is not None:
        print(f"Generated EPUB 3: {res.output_epub.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
