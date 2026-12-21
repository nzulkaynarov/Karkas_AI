"""CLI tool to stamp deliverable PDFs with version, QR-code, and DRAFT watermark.

Archives superseded files from 03_DELIVERABLES/<PKG>/ into 99_ARCHIVE/<PKG>/
before publishing the newly stamped version.
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import qrcode
from pypdf import PdfReader, PdfWriter
from weasyprint import HTML

DRAFT_WATERMARK_TEXT = "ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА"
DEFAULT_STATUS_BASE_URL = "https://status.karkas.local/deliverables"
REPO_ROOT = Path(__file__).resolve().parent.parent


def build_status_url(base_url: str, pkg: str, version: str) -> str:
    """Build the QR-code verification URL for a package version."""
    clean_base = base_url.rstrip("/")
    return f"{clean_base}/{pkg}/{version}"


def generate_qr_data_uri(payload: str) -> str:
    """Render a QR-code PNG as a base64 data URI."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def render_overlay_pdf(
    width_pt: float,
    height_pt: float,
    pkg: str,
    version: str,
    status_url: str,
    approved: bool,
) -> bytes:
    """Render a transparent PDF overlay page with QR-code, version badge, and optional watermark."""
    qr_uri = generate_qr_data_uri(status_url)
    safe_pkg = html.escape(pkg)
    safe_version = html.escape(version)
    status_label = "УТВЕРЖДЕНО" if approved else "ЧЕРНОВИК"
    badge_color = "#15803d" if approved else "#b45309"

    watermark_block = ""
    if not approved:
        watermark_block = f'<div class="watermark">{html.escape(DRAFT_WATERMARK_TEXT)}</div>'

    overlay_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{
    size: {width_pt:.2f}pt {height_pt:.2f}pt;
    margin: 0;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    width: {width_pt:.2f}pt;
    height: {height_pt:.2f}pt;
    background: transparent;
    font-family: "DejaVu Sans", "Liberation Sans", sans-serif;
    position: relative;
    overflow: hidden;
  }}
  .watermark {{
    position: fixed;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%) rotate(-35deg);
    font-size: 32pt;
    font-weight: 700;
    color: rgba(185, 28, 28, 0.22);
    white-space: nowrap;
    letter-spacing: 1pt;
    pointer-events: none;
  }}
  .stamp-box {{
    position: fixed;
    right: 16pt;
    bottom: 16pt;
    display: flex;
    align-items: center;
    gap: 8pt;
    padding: 6pt 8pt;
    border: 1pt solid {badge_color};
    border-radius: 4pt;
    background: rgba(255, 255, 255, 0.92);
  }}
  .stamp-box img {{
    width: 48pt;
    height: 48pt;
    display: block;
  }}
  .stamp-meta {{
    font-size: 7.5pt;
    line-height: 1.3;
    color: #111827;
  }}
  .stamp-status {{
    font-weight: 700;
    color: {badge_color};
  }}
</style>
</head>
<body>
  {watermark_block}
  <div class="stamp-box">
    <img src="{qr_uri}" alt="Version QR" />
    <div class="stamp-meta">
      <div><strong>{safe_pkg}</strong></div>
      <div>Версия: {safe_version}</div>
      <div class="stamp-status">{status_label}</div>
    </div>
  </div>
</body>
</html>
"""
    return HTML(string=overlay_html).write_pdf()


def stamp_pdf(
    input_path: Path,
    output_path: Path,
    pkg: str,
    version: str,
    status_url: str,
    approved: bool,
) -> int:
    """Stamp all pages of input_path with version badge, QR-code, and optional draft watermark."""
    writer = PdfWriter(clone_from=str(input_path))
    overlay_cache: dict[tuple[float, float], bytes] = {}

    for page in writer.pages:
        width_pt = float(page.mediabox.width)
        height_pt = float(page.mediabox.height)
        dims = (round(width_pt, 2), round(height_pt, 2))
        if dims not in overlay_cache:
            overlay_cache[dims] = render_overlay_pdf(
                width_pt=width_pt,
                height_pt=height_pt,
                pkg=pkg,
                version=version,
                status_url=status_url,
                approved=approved,
            )
        overlay_reader = PdfReader(io.BytesIO(overlay_cache[dims]))
        page.merge_page(overlay_reader.pages[0])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as handle:
        writer.write(handle)

    return len(writer.pages)


def read_draft_version(pkg_dir: Path, default: str) -> str:
    """Return the draft (or current) version recorded in package_meta.json, else default."""
    meta_path = pkg_dir / "package_meta.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    version = meta.get("draft_version") or meta.get("current_version")
    return version if isinstance(version, str) and version.startswith("v") else default


def archive_existing_files(output_dir: Path, archive_dir: Path) -> list[Path]:
    """Move superseded deliverable files from output_dir into a timestamped archive subfolder."""
    if not output_dir.exists():
        return []

    candidates = [
        item for item in sorted(output_dir.iterdir()) if item.is_file() and item.name != ".gitkeep"
    ]
    if not candidates:
        return []

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target_dir = archive_dir / timestamp
    suffix = 1
    while target_dir.exists():
        target_dir = archive_dir / f"{timestamp}_{suffix}"
        suffix += 1
    target_dir.mkdir(parents=True, exist_ok=True)

    archived: list[Path] = []
    for item in candidates:
        destination = target_dir / item.name
        shutil.move(str(item), str(destination))
        archived.append(destination)
    return archived


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Stamp contractor deliverable PDFs with version, QR-code, and DRAFT watermark.",
    )
    parser.add_argument(
        "--pkg",
        required=True,
        help="Deliverable package name (e.g., PKG_01_Electrical).",
    )
    parser.add_argument(
        "--version",
        required=True,
        help="Version tag to stamp (e.g., v1.0).",
    )
    parser.add_argument(
        "--input-pdf",
        type=Path,
        default=None,
        help="Optional single PDF file to stamp. Defaults to all *.pdf in --source-dir.",
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=None,
        help="Directory containing source PDFs to stamp (defaults to output directory).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Target directory for stamped deliverables (defaults to 03_DELIVERABLES/<pkg>).",
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=None,
        help="Archive directory for previous versions (defaults to 99_ARCHIVE/<pkg>).",
    )
    parser.add_argument(
        "--status-base-url",
        default=os.environ.get("DELIVERABLE_STATUS_BASE_URL", DEFAULT_STATUS_BASE_URL),
        help="Base URL encoded into the version QR-code.",
    )
    parser.add_argument(
        "--approved",
        action="store_true",
        help="Stamp as approved (omits the DRAFT watermark); only for a version the portal "
        "recorded as signed from outside (package_meta.json signed_version).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate configuration and generate an in-memory overlay without modifying files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    output_dir = args.output_dir or (REPO_ROOT / "03_DELIVERABLES" / args.pkg)
    archive_dir = args.archive_dir or (REPO_ROOT / "99_ARCHIVE" / args.pkg)
    status_url = build_status_url(args.status_base_url, args.pkg, args.version)

    if args.dry_run:
        overlay_bytes = render_overlay_pdf(
            width_pt=595.28,
            height_pt=841.89,
            pkg=args.pkg,
            version=args.version,
            status_url=status_url,
            approved=args.approved,
        )
        print(
            f"[DRY-RUN OK] pkg={args.pkg} version={args.version} "
            f"approved={args.approved} overlay_bytes={len(overlay_bytes)} url={status_url}"
        )
        return 0

    if args.approved:
        # Decision Р14: «Утверждено» only by an outside signature recorded by the portal.
        meta_path = output_dir / "package_meta.json"
        try:
            signed = json.loads(meta_path.read_text(encoding="utf-8")).get("signed_version")
        except (OSError, ValueError):
            signed = None
        if signed != args.version:
            print(
                f"[ERROR] {args.pkg} {args.version} is not signed from outside: "
                "the approved stamp needs a recorded outside signature.",
                file=sys.stderr,
            )
            return 1

    if args.input_pdf is not None:
        if not args.input_pdf.is_file():
            print(f"[ERROR] Input PDF not found: {args.input_pdf}", file=sys.stderr)
            return 1
        source_pdfs = [args.input_pdf]
    else:
        source_dir = args.source_dir or output_dir
        if not source_dir.exists():
            print(f"[ERROR] Source directory not found: {source_dir}", file=sys.stderr)
            return 1
        source_pdfs = sorted(source_dir.glob("*.pdf"))
        if not source_pdfs:
            print(f"[ERROR] No PDF files found in: {source_dir}", file=sys.stderr)
            return 1

    with tempfile.TemporaryDirectory() as tmp_dir:
        staged_outputs: list[Path] = []
        total_pages = 0
        for pdf_path in source_pdfs:
            staged_path = Path(tmp_dir) / f"{pdf_path.stem}_{args.version}.pdf"
            pages = stamp_pdf(
                input_path=pdf_path,
                output_path=staged_path,
                pkg=args.pkg,
                version=args.version,
                status_url=status_url,
                approved=args.approved,
            )
            total_pages += pages
            staged_outputs.append(staged_path)

        archived = archive_existing_files(output_dir=output_dir, archive_dir=archive_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        published: list[Path] = []
        for staged_file in staged_outputs:
            final_path = output_dir / staged_file.name
            shutil.copy2(staged_file, final_path)
            published.append(final_path)

    print(
        f"[OK] Published {len(published)} PDF(s) ({total_pages} page(s)) to {output_dir} "
        f"| archived={len(archived)} | approved={args.approved}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
