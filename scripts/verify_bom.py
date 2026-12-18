"""Validate XLSX Bills of Materials (BOM) for engineering deliverables.

Checks:
1. No Excel error tokens (#REF!, #VALUE!, #NAME?, #DIV/0!, #N/A, #NUM!, #NULL!).
2. Presence of at least one live SUM(...) formula.
3. Zero negative quantities in quantity/length/count columns.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

EXCEL_ERROR_TOKENS = ("#REF!", "#VALUE!", "#NAME?", "#DIV/0!", "#N/A", "#NUM!", "#NULL!")
SUM_FORMULA_PATTERN = re.compile(r"\bSUM\s*\(", re.IGNORECASE)
QTY_HEADER_KEYWORDS = (
    "qty",
    "quantity",
    "count",
    "amount",
    "length",
    "volume",
    "кол-во",
    "количество",
    "кол.",
    "длина",
    "объем",
    "шт",
)


@dataclass
class BomValidationResult:
    """Structured result of BOM workbook validation."""

    file_path: Path
    checked_sheets: list[str] = field(default_factory=list)
    sum_formula_count: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _contains_excel_error(value: object) -> str | None:
    """Return matching Excel error token if value contains one."""
    if not isinstance(value, str):
        return None
    upper_val = value.upper()
    for token in EXCEL_ERROR_TOKENS:
        if token in upper_val:
            return token
    return None


def _is_quantity_header(value: object) -> bool:
    """Check whether a header cell represents a quantity/measurement column."""
    if not isinstance(value, str):
        return False
    normalized = value.strip().lower()
    return any(keyword in normalized for keyword in QTY_HEADER_KEYWORDS)


def _is_numeric(value: object) -> bool:
    """Check whether value is an int or float (excluding booleans)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def verify_bom_workbook(file_path: Path) -> BomValidationResult:
    """Validate an XLSX BOM workbook and return detailed diagnostics."""
    result = BomValidationResult(file_path=file_path)

    if not file_path.is_file():
        result.errors.append(f"File not found: {file_path}")
        return result

    if file_path.suffix.lower() != ".xlsx":
        result.errors.append(f"Unsupported file extension (expected .xlsx): {file_path.name}")
        return result

    wb_formulas = openpyxl.load_workbook(file_path, data_only=False)
    wb_values = openpyxl.load_workbook(file_path, data_only=True)

    try:
        for sheet_name in wb_formulas.sheetnames:
            result.checked_sheets.append(sheet_name)
            ws_f = wb_formulas[sheet_name]
            ws_v = wb_values[sheet_name]

            qty_columns: set[int] = set()
            header_row_idx: int | None = None

            for row_idx in range(1, ws_f.max_row + 1):
                row_values = [
                    ws_f.cell(row=row_idx, column=col_idx).value
                    for col_idx in range(1, ws_f.max_column + 1)
                ]
                if header_row_idx is None and any(cell is not None for cell in row_values):
                    header_row_idx = row_idx
                    for col_idx, header_val in enumerate(row_values, start=1):
                        if _is_quantity_header(header_val):
                            qty_columns.add(col_idx)

                for col_idx, raw_val in enumerate(row_values, start=1):
                    cell_coord = ws_f.cell(row=row_idx, column=col_idx).coordinate
                    cached_val = ws_v.cell(row=row_idx, column=col_idx).value

                    err_in_raw = _contains_excel_error(raw_val)
                    if err_in_raw is not None:
                        result.errors.append(
                            f"{sheet_name}!{cell_coord}: Excel error token '{err_in_raw}' in cell."
                        )

                    err_in_cached = _contains_excel_error(cached_val)
                    if err_in_cached is not None and err_in_cached != err_in_raw:
                        result.errors.append(
                            f"{sheet_name}!{cell_coord}: Cached Excel error '{err_in_cached}'."
                        )

                    if (
                        isinstance(raw_val, str)
                        and raw_val.startswith("=")
                        and SUM_FORMULA_PATTERN.search(raw_val)
                    ):
                        result.sum_formula_count += 1

                    if header_row_idx is not None and row_idx > header_row_idx:
                        is_qty_col = col_idx in qty_columns
                        if is_qty_col:
                            if _is_numeric(raw_val) and float(raw_val) < 0:
                                result.errors.append(
                                    f"{sheet_name}!{cell_coord}: Negative quantity ({raw_val})."
                                )
                            elif _is_numeric(cached_val) and float(cached_val) < 0:
                                result.errors.append(
                                    f"{sheet_name}!{cell_coord}: "
                                    f"Negative cached quantity ({cached_val})."
                                )

        if result.sum_formula_count == 0:
            result.errors.append("No live SUM(...) formula found in workbook.")
    finally:
        wb_formulas.close()
        wb_values.close()

    return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Validate XLSX BOM files for formula errors, live SUM formulas, and negatives.",
    )
    parser.add_argument(
        "--file",
        required=True,
        type=Path,
        help="Path to the .xlsx BOM file to validate.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    result = verify_bom_workbook(args.file)

    if result.ok:
        print(
            f"[BOM OK] {result.file_path.name} | sheets={len(result.checked_sheets)} "
            f"| sum_formulas={result.sum_formula_count}"
        )
        return 0

    print(f"[BOM FAILED] {result.file_path}", file=sys.stderr)
    for err in result.errors:
        print(f"  - {err}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
