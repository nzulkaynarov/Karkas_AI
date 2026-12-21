"""In-browser Excel BOM preview (with lightweight formula evaluation) and PDF revision diff."""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Any

import openpyxl
from pypdf import PdfReader

from karkas_ai.glossary import screen_text
from karkas_ai.glossary import sheet_name as people_sheet_name
from karkas_ai.models import (
    BomCell,
    BomPreviewResponse,
    BomSheetPreview,
    RevisionDiffResponse,
    RevisionFileDiff,
)
from karkas_ai.services.deliverables_service import MANDATORY_SLOTS, PACKAGE_TITLE_MAP


def _col_to_idx(col_str: str) -> int:
    idx = 0
    for ch in col_str.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _to_float(val: Any) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    try:
        return float(str(val).strip().replace(",", "."))
    except (ValueError, TypeError):
        return 0.0


def _eval_simple_formula(
    formula: str,
    grid: list[list[Any]],
    memo: dict[tuple[int, int], float],
    row_idx: int,
    col_idx: int,
) -> float | None:
    """Evaluate common Excel BOM formulas (=F2*G2, =SUM(H2:H20), =SUMIF(D2:D20,'X*',H2:H20))."""
    expr = formula.strip()
    if not expr.startswith("="):
        return None
    body = expr[1:].strip()

    mul = re.fullmatch(r"([A-Z]+)(\d+)\s*\*\s*([A-Z]+)(\d+)", body, flags=re.IGNORECASE)
    if mul:
        c1, r1 = _col_to_idx(mul.group(1)), int(mul.group(2)) - 1
        c2, r2 = _col_to_idx(mul.group(3)), int(mul.group(4)) - 1
        return _cell_num(grid, memo, r1, c1) * _cell_num(grid, memo, r2, c2)

    sm = re.fullmatch(r"SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)", body, flags=re.IGNORECASE)
    if sm:
        c1, r1 = _col_to_idx(sm.group(1)), int(sm.group(2)) - 1
        c2, r2 = _col_to_idx(sm.group(3)), int(sm.group(4)) - 1
        total = 0.0
        for r in range(min(r1, r2), max(r1, r2) + 1):
            for c in range(min(c1, c2), max(c1, c2) + 1):
                total += _cell_num(grid, memo, r, c)
        return total

    sif = re.fullmatch(
        r'SUMIF\(([A-Z]+)(\d+):([A-Z]+)(\d+),\s*"([^"]+)",\s*([A-Z]+)(\d+):([A-Z]+)(\d+)\)',
        body,
        flags=re.IGNORECASE,
    )
    if sif:
        crit_c = _col_to_idx(sif.group(1))
        r1, r2 = int(sif.group(2)) - 1, int(sif.group(4)) - 1
        pattern = re.escape(sif.group(5)).replace(r"\*", ".*")
        crit_re = re.compile(f"^{pattern}$", flags=re.IGNORECASE)
        val_c = _col_to_idx(sif.group(6))
        total = 0.0
        for r in range(min(r1, r2), max(r1, r2) + 1):
            raw_key = str(grid[r][crit_c] or "") if r < len(grid) and crit_c < len(grid[r]) else ""
            if crit_re.match(raw_key.strip()):
                total += _cell_num(grid, memo, r, val_c)
        return total

    return None


def _cell_num(
    grid: list[list[Any]],
    memo: dict[tuple[int, int], float],
    r: int,
    c: int,
) -> float:
    if (r, c) in memo:
        return memo[(r, c)]
    if r < 0 or c < 0 or r >= len(grid) or c >= len(grid[r]):
        return 0.0
    raw = grid[r][c]
    if isinstance(raw, str) and raw.startswith("="):
        # Guard against cycles
        memo[(r, c)] = 0.0
        val = _eval_simple_formula(raw, grid, memo, r, c)
        res = val if val is not None else 0.0
        memo[(r, c)] = res
        return res
    return _to_float(raw)


def _format_display(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float):
        if abs(val - round(val)) < 1e-6:
            return str(int(round(val)))
        return f"{val:.2f}"
    return str(val)


def get_package_bom_preview(deliverables_dir: Path, pkg: str) -> BomPreviewResponse:
    """Read 04_BOM_Spec.xlsx into structured sheet previews for in-browser rendering."""
    if pkg not in PACKAGE_TITLE_MAP:
        raise ValueError(f"Unknown package: {pkg}")
    pkg_dir = deliverables_dir / pkg
    xlsx_files = sorted(pkg_dir.glob("04_BOM_Spec*.xlsx")) if pkg_dir.is_dir() else []
    if not xlsx_files:
        return BomPreviewResponse(
            pkg=pkg,
            file="04_BOM_Spec.xlsx",
            sheets=[],
            error="Ведомости материалов пока нет.",
        )

    target = xlsx_files[-1]
    wb_f = openpyxl.load_workbook(target, data_only=False, read_only=True)
    wb_v = openpyxl.load_workbook(target, data_only=True, read_only=True)

    sheets: list[BomSheetPreview] = []
    try:
        for sheet_name in wb_f.sheetnames:
            ws_f = wb_f[sheet_name]
            ws_v = wb_v[sheet_name]
            raw_grid = [list(r) for r in ws_f.iter_rows(values_only=True)]
            cached_grid = [list(r) for r in ws_v.iter_rows(values_only=True)]
            if not raw_grid:
                continue
            headers = [screen_text(str(h or "")) for h in raw_grid[0]]
            memo: dict[tuple[int, int], float] = {}
            preview_rows: list[list[BomCell]] = []
            max_rows = min(len(raw_grid), 220)
            for r_idx in range(1, max_rows):
                row_f = raw_grid[r_idx]
                row_v = cached_grid[r_idx] if r_idx < len(cached_grid) else []
                cells: list[BomCell] = []
                for c_idx in range(len(headers)):
                    raw_val = row_f[c_idx] if c_idx < len(row_f) else None
                    cached_val = row_v[c_idx] if c_idx < len(row_v) else None
                    has_formula = isinstance(raw_val, str) and raw_val.startswith("=")
                    if has_formula:
                        computed = (
                            cached_val
                            if cached_val is not None
                            else _eval_simple_formula(str(raw_val), raw_grid, memo, r_idx, c_idx)
                        )
                        val = computed if computed is not None else raw_val
                        cells.append(
                            BomCell(
                                value=val,
                                display=_format_display(val),
                                has_formula=True,
                            )
                        )
                    else:
                        cells.append(
                            BomCell(
                                value=raw_val,
                                display=screen_text(_format_display(raw_val)),
                                has_formula=False,
                            )
                        )
                preview_rows.append(cells)

            sheets.append(
                BomSheetPreview(
                    name=people_sheet_name(sheet_name),
                    headers=headers,
                    rows=preview_rows,
                    row_count=max(0, len(raw_grid) - 1),
                )
            )
    finally:
        wb_f.close()
        wb_v.close()

    return BomPreviewResponse(pkg=pkg, file=target.name, sheets=sheets)


def _extract_pdf_text_lines(pdf_path: Path) -> tuple[int, list[str]]:
    reader = PdfReader(str(pdf_path))
    lines: list[str] = []
    for page in reader.pages:
        txt = page.extract_text() or ""
        for line in txt.splitlines():
            clean = " ".join(line.split())
            if clean:
                lines.append(clean)
    return len(reader.pages), lines


def _extract_version(filename: str) -> str | None:
    match = re.search(r"_(v[0-9]+\.[0-9]+(?:\.[0-9]+)?)\.pdf$", filename)
    return match.group(1) if match else None


def get_package_revision_diff(
    deliverables_dir: Path,
    archive_dir: Path,
    pkg: str,
) -> RevisionDiffResponse:
    """Compare active stamped PDFs in a package against the latest distinct archived version."""
    if pkg not in PACKAGE_TITLE_MAP:
        raise ValueError(f"Unknown package: {pkg}")

    pkg_dir = deliverables_dir / pkg
    active_pdfs = sorted(pkg_dir.glob("*.pdf")) if pkg_dir.is_dir() else []
    current_ver = next(
        (_extract_version(p.name) for p in active_pdfs if _extract_version(p.name)), None
    )

    prev_dir: Path | None = None
    prev_ver: str | None = None
    pkg_archive = archive_dir / pkg
    if pkg_archive.is_dir():
        for batch in sorted(pkg_archive.iterdir(), reverse=True):
            if not batch.is_dir():
                continue
            batch_pdfs = sorted(batch.glob("*.pdf"))
            if not batch_pdfs:
                continue
            ver = next(
                (_extract_version(p.name) for p in batch_pdfs if _extract_version(p.name)), None
            )
            if ver and ver != current_ver:
                prev_dir = batch
                prev_ver = ver
                break

    diffs: list[RevisionFileDiff] = []
    for prefix, _, ext in MANDATORY_SLOTS:
        if ext != ".pdf":
            continue
        cur_matches = [p for p in active_pdfs if p.name.startswith(prefix)]
        if not cur_matches:
            continue
        cur_pdf = cur_matches[-1]
        cur_pages, cur_lines = _extract_pdf_text_lines(cur_pdf)

        prev_pdf: Path | None = None
        if prev_dir is not None:
            prev_matches = [p for p in sorted(prev_dir.glob("*.pdf")) if p.name.startswith(prefix)]
            if prev_matches:
                prev_pdf = prev_matches[-1]

        added: list[str] = []
        removed: list[str] = []
        prev_pages: int | None = None
        prev_size: int | None = None

        if prev_pdf is not None:
            prev_size = prev_pdf.stat().st_size
            prev_pages, prev_lines = _extract_pdf_text_lines(prev_pdf)
            for line in difflib.unified_diff(prev_lines, cur_lines, lineterm="", n=0):
                if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
                    continue
                if line.startswith("+") and len(added) < 12:
                    added.append(line[1:][:140])
                elif line.startswith("-") and len(removed) < 12:
                    removed.append(line[1:][:140])

        diffs.append(
            RevisionFileDiff(
                slot=prefix,
                current_file=cur_pdf.name,
                previous_file=prev_pdf.name if prev_pdf else None,
                current_size_bytes=cur_pdf.stat().st_size,
                previous_size_bytes=prev_size,
                current_pages=cur_pages,
                previous_pages=prev_pages,
                added_lines=added,
                removed_lines=removed,
            )
        )

    cli_hint = ""
    if diffs and prev_dir is not None and diffs[0].previous_file:
        cli_hint = (
            f"npx --yes github:ajflow/pdf2takeoff compare "
            f"99_ARCHIVE/{pkg}/{prev_dir.name}/{diffs[0].previous_file} "
            f"03_DELIVERABLES/{pkg}/{diffs[0].current_file}"
        )
    else:
        cli_hint = (
            "npx --yes github:ajflow/pdf2takeoff scan "
            f"03_DELIVERABLES/{pkg}/02_Drawings_{current_ver or 'v1.0'}.pdf"
        )

    return RevisionDiffResponse(
        pkg=pkg,
        current_version=current_ver,
        previous_version=prev_ver,
        files=diffs,
        pdf2takeoff_cli_hint=cli_hint,
    )
