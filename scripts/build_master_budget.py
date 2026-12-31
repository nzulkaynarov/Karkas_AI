"""Consolidated Master Budget generator for KRK-001 (04_BUDGET_AND_PROCUREMENT/).

Aggregates verified BOM totals across all 4 contractor packages without double-counting
openings (PKG_04 shell/finish rows ST-*/FL-* are included; OP-* rows already priced in
PKG_03_Fabrication are excluded and documented explicitly).

Produces:
  - 04_BUDGET_AND_PROCUREMENT/Master_Budget_KRK001.xlsx (2 sheets, passes verify_bom.py)
  - 04_BUDGET_AND_PROCUREMENT/budget_summary.json
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
for p in (str(REPO_ROOT), str(SRC_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

HEADER_FILL = PatternFill("solid", fgColor="0F172A")
HEADER_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
SUBTOTAL_FILL = PatternFill("solid", fgColor="FEF3C7")
RESERVE_FILL = PatternFill("solid", fgColor="EFF6FF")
TOTAL_FILL = PatternFill("solid", fgColor="DCFCE7")
THIN_SIDE = Side(style="thin", color="CBD5E1")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)

CONTINGENCY_RATE = 0.15


def _object(repo_root: Path) -> tuple[str, str]:
    """The object's short name and its code, as its passport gives them."""
    from karkas_ai.services.passport_service import read_passport

    try:
        passport = read_passport(repo_root / "00_MASTER_CONTEXT")
    except OSError:
        return "Объект", ""
    name = passport.object_name.split(" (")[0].strip()
    code = passport.project_code.strip()
    if not name or name.startswith("["):
        name = "Объект"
    return name, "" if code.startswith("[") else code


def _object_name(repo_root: Path) -> str:
    name, code = _object(repo_root)
    return f"{name} ({code})" if code else name


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _read_pkg04_shell_and_volumes(repo_root: Path) -> tuple[float, float, list[dict[str, Any]]]:
    """Read the builder's work ahead from PKG_04; a line OP-* is left out as an opening.

    The first sheet holds only what is ahead (`services/general_works.py`): what is built is
    on a sheet of its own and never counted. Openings are the fabrication package's.
    """
    bom_path = repo_root / "03_DELIVERABLES" / "PKG_04_General_Works" / "04_BOM_Spec.xlsx"
    if not bom_path.is_file():
        bom_path = (
            repo_root / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "04_BOM_Spec.xlsx"
        )
    if not bom_path.is_file():
        return 0.0, 0.0, []

    wb = openpyxl.load_workbook(bom_path, data_only=False)
    shell_total = 0.0
    openings_excluded = 0.0
    volumes: list[dict[str, Any]] = []
    try:
        ws = wb.worksheets[0]  # the work ahead
        for r in range(2, ws.max_row + 1):
            code = str(ws.cell(r, 1).value or "").strip()
            name = str(ws.cell(r, 2).value or "").strip()
            unit = str(ws.cell(r, 3).value or "").strip()
            qty_raw = ws.cell(r, 4).value
            price_raw = ws.cell(r, 5).value
            note = str(ws.cell(r, 7).value or "").strip()
            if not code or not name:
                continue
            try:
                qty = float(qty_raw)
                price = float(price_raw)
            except (TypeError, ValueError):
                continue
            line_sum = round(qty * price, 2)
            if not code.startswith("OP-"):
                shell_total += line_sum
                volumes.append(
                    {
                        "code": code,
                        "name": name,
                        "unit": unit,
                        "qty": round(qty, 2),
                        "unit_price_usd": round(price, 2),
                        "line_total_usd": line_sum,
                        "included_in_master": "Да (работы впереди)",
                        "note": note,
                    }
                )
            else:
                openings_excluded += line_sum
                volumes.append(
                    {
                        "code": code,
                        "name": name,
                        "unit": unit,
                        "qty": round(qty, 2),
                        "unit_price_usd": round(price, 2),
                        "line_total_usd": line_sum,
                        "included_in_master": "Нет (учтено в пакете «Изделия и мебель»)",
                        "note": "Не входит, чтобы не считать дважды с пакетом «Изделия и мебель»",
                    }
                )
    finally:
        wb.close()

    return round(shell_total, 2), round(openings_excluded, 2), volumes


def _from_tables(repo_root: Path, pkg: str) -> float | None:
    """The money of a package this object counts from tables: its list of materials,
    quantity by price. None where the object counts the package by programs of its own."""
    from karkas_ai.services.release import bom_lines
    from karkas_ai.services.site_freshness import own_programs

    if own_programs(repo_root, pkg):
        return None
    lines = bom_lines(repo_root / "03_DELIVERABLES" / pkg / "04_BOM_Spec.xlsx")
    return round(sum(line["qty"] * line["price"] for line in lines), 2)


def _signs(repo_root: Path, pkg: str) -> str:
    """What a licensed engineer signs in the package, from the data beside the code."""
    said = _read_json(repo_root / "templates" / "packages.json").get(pkg) or {}
    return str(said.get("signs") or "")


def _package_meta_status(repo_root: Path, pkg: str) -> tuple[str | None, int, str]:
    """Return (version, completeness_pct, status_label) without importing heavy PDF libs."""
    pkg_dir = repo_root / "03_DELIVERABLES" / pkg
    if not pkg_dir.is_dir():
        return None, 0, "НЕ СФОРМИРОВАН"
    files = [f.name for f in pkg_dir.iterdir() if f.is_file()]
    slots = ("01_TZ_and_RFQ", "02_Drawings", "03_Schematics_Bindings", "04_BOM_Spec")
    present = sum(1 for sl in slots if any(name.startswith(sl) for name in files))
    pct = int(round((present / len(slots)) * 100))
    meta = _read_json(pkg_dir / "package_meta.json")
    ver = meta.get("approved_version") or meta.get("draft_version") or meta.get("current_version")
    if meta.get("approved_version"):
        label = f"УТВЕРЖДЕНО ({meta['approved_version']})"
    elif ver:
        label = f"ЧЕРНОВИК ({ver})"
    else:
        label = "НЕ СФОРМИРОВАН"
    return (str(ver) if ver else None), pct, label


def build_master_budget(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Compute consolidated budget across PKG_01..PKG_04 and write XLSX + JSON."""
    el = _read_json(
        repo_root / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation" / "electrical_summary.json"
    )
    mep = _read_json(
        repo_root / "02_WORK_IN_PROGRESS" / "D03_MEP_HVAC_Plumbing" / "mep_summary.json"
    )
    fab = _read_json(
        repo_root / "02_WORK_IN_PROGRESS" / "D04_Custom_Fabrication" / "fabrication_summary.json"
    )
    pkg04_shell_usd, pkg04_excluded_openings_usd, pkg04_volumes = _read_pkg04_shell_and_volumes(
        repo_root
    )

    specs: list[tuple[str, str, float, float, str]] = [
        (
            "PKG_01_Electrical",
            "Электрика: щиты, кабель, розетки, свет",
            float(el.get("bom_phase1_usd", 0.0)),
            float(el.get("bom_phase2_usd", 0.0)),
            "Нужна подпись инженера: заземление R≤4 Ом, УЗО 10 мА, СЭС",
        ),
        (
            "PKG_02_MEP_HVAC",
            "ОВ / ВК / Газовая котельная 28 кВт и ТП",
            float(mep.get("bom_phase1_usd", 0.0)),
            float(mep.get("bom_phase2_usd", 0.0)),
            "Нужна подпись инженера: газ, дымоход/вентил. Ø150, САКЗ, 6 бар",
        ),
        (
            "PKG_03_Fabrication",
            "Окна/двери EH, кухня КХ-1, ВГ-1 и кожух КМ-1",
            float(fab.get("bom_phase1_usd", 0.0)),
            float(fab.get("bom_phase2_usd", 0.0)),
            "Poka-Yoke: запуск в цех строго после «замер»; Д3 [RED]",
        ),
        (
            "PKG_04_General_Works",
            "Общестрой: работы впереди (потолки, перегородки, пол)",
            pkg04_shell_usd,
            0.0,
            (
                "[ASSUMPTION] Построенное не считается; окна и двери — в пакете "
                "«Изделия и мебель»; материалы потолков без работы бригады"
            ),
        ),
    ]

    package_rows: list[dict[str, Any]] = []
    p1_sub = 0.0
    p2_sub = 0.0
    complete_cnt = 0

    for pkg, title, p1, p2, risk in specs:
        counted = _from_tables(repo_root, pkg)
        if counted is not None:  # no programs of its own: the words of the pilot do not fit
            from karkas_ai.services import package_bom

            p1, p2 = counted, 0.0
            title = (
                "Материалы по таблицам разделов и плану дома"
                if package_bom.tables(repo_root, pkg)
                else "Пока не считается: у пакета нет таблицы раздела"
            )
            risk = _signs(repo_root, pkg)
        ver, pct, status_label = _package_meta_status(repo_root, pkg)
        if pct == 100:
            complete_cnt += 1
        p1_r = round(p1, 2)
        p2_r = round(p2, 2)
        p1_sub += p1_r
        p2_sub += p2_r
        package_rows.append(
            {
                "pkg": pkg,
                "title": title,
                "version": ver,
                "completeness_pct": pct,
                "status_label": status_label,
                "phase1_usd": p1_r,
                "phase2_usd": p2_r,
                "total_usd": round(p1_r + p2_r, 2),
                "risk_note": risk,
            }
        )

    p1_sub = round(p1_sub, 2)
    p2_sub = round(p2_sub, 2)
    sub_total = round(p1_sub + p2_sub, 2)
    p1_res = round(p1_sub * CONTINGENCY_RATE, 2)
    p2_res = round(p2_sub * CONTINGENCY_RATE, 2)
    res_total = round(p1_res + p2_res, 2)

    budget_dir = repo_root / "04_BUDGET_AND_PROCUREMENT"
    budget_dir.mkdir(parents=True, exist_ok=True)
    xlsx_path = budget_dir / "Master_Budget_KRK001.xlsx"
    json_path = budget_dir / "budget_summary.json"

    _write_master_xlsx(
        xlsx_path=xlsx_path,
        package_rows=package_rows,
        pkg04_volumes=pkg04_volumes,
        code=_object(repo_root)[1],
    )

    summary: dict[str, Any] = {
        "object_name": _object_name(repo_root),
        "generated_at": datetime.now(tz=UTC).isoformat(),
        "contingency_pct": int(CONTINGENCY_RATE * 100),
        "packages_complete": complete_cnt,
        "packages_total": len(package_rows),
        "subtotal_phase1_usd": p1_sub,
        "subtotal_phase2_usd": p2_sub,
        "subtotal_usd": sub_total,
        "reserve_phase1_usd": p1_res,
        "reserve_phase2_usd": p2_res,
        "reserve_usd": res_total,
        "grand_total_phase1_usd": round(p1_sub + p1_res, 2),
        "grand_total_phase2_usd": round(p2_sub + p2_res, 2),
        "grand_total_usd": round(sub_total + res_total, 2),
        "pkg04_excluded_openings_usd": pkg04_excluded_openings_usd,
        "xlsx_file": xlsx_path.name,
        "packages": package_rows,
    }
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def _write_master_xlsx(
    xlsx_path: Path,
    package_rows: list[dict[str, Any]],
    pkg04_volumes: list[dict[str, Any]],
    code: str = "",
) -> None:
    wb = openpyxl.Workbook()

    ws1 = wb.active
    mark = "".join(ch for ch in code if ch.isalnum())
    ws1.title = f"Сводная_Смета_{mark}"[:31] if mark else "Сводная_Смета"
    headers1 = [
        "Код пакета",
        "Раздел / Контур работ",
        "Версия",
        "Оч.1 EH, USD",
        "Оч.2 План, USD",
        "Итого пакет, USD",
        "Полнота, %",
        "Статус / Ключевые риски",
    ]
    ws1.append(headers1)
    for c in range(1, len(headers1) + 1):
        cell = ws1.cell(1, c)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = CELL_BORDER
    ws1.row_dimensions[1].height = 28

    for idx, row in enumerate(package_rows, start=2):
        ws1.append(
            [
                row["pkg"],
                row["title"],
                row["version"] or "—",
                row["phase1_usd"],
                row["phase2_usd"],
                f"=D{idx}+E{idx}",
                row["completeness_pct"],
                f"{row['status_label']} · {row['risk_note']}",
            ]
        )
        for c in range(1, len(headers1) + 1):
            cell = ws1.cell(idx, c)
            cell.border = CELL_BORDER
            cell.alignment = Alignment(
                vertical="center",
                horizontal="center" if c in (3, 7) else ("right" if c in (4, 5, 6) else "left"),
                wrap_text=True,
            )
        for cc in (4, 5, 6):
            ws1.cell(idx, cc).number_format = "#,##0.00"

    last = len(package_rows) + 1
    r_sub = last + 1
    r_res = last + 2
    r_tot = last + 3

    ws1.append(
        [
            "ПОДИТОГ",
            "Прямые затраты (материалы/оборудование без двойного счёта ОП)",
            "",
            f"=SUM(D2:D{last})",
            f"=SUM(E2:E{last})",
            f"=SUM(F2:F{last})",
            f"=ROUND(AVERAGE(G2:G{last}),0)",
            "Без монтажа, доставки и НДС [ASSUMPTION]",
        ]
    )
    ws1.append(
        [
            "РЕЗЕРВ 15%",
            "Резерв непредвиденных расходов (по паспорту объекта)",
            "",
            f"=ROUND(D{r_sub}*0.15,2)",
            f"=ROUND(E{r_sub}*0.15,2)",
            f"=ROUND(F{r_sub}*0.15,2)",
            "",
            "Contingency Reserve = 15%",
        ]
    )
    ws1.append(
        [
            "ИТОГО",
            f"ИТОГО БЮДЖЕТ {code} С РЕЗЕРВОМ 15%".replace("  ", " "),
            "",
            f"=SUM(D{r_sub}:D{r_res})",
            f"=SUM(E{r_sub}:E{r_res})",
            f"=SUM(F{r_sub}:F{r_res})",
            "",
            "Актуализировать по КП подрядчиков",
        ]
    )

    for rr, fill in ((r_sub, SUBTOTAL_FILL), (r_res, RESERVE_FILL), (r_tot, TOTAL_FILL)):
        for c in range(1, len(headers1) + 1):
            cell = ws1.cell(rr, c)
            cell.fill = fill
            cell.font = Font(name="Calibri", size=10, bold=True)
            cell.border = CELL_BORDER
        for cc in (4, 5, 6):
            ws1.cell(rr, cc).number_format = "#,##0.00"

    for idx, w in enumerate([23, 44, 9, 15, 15, 16, 11, 46], start=1):
        ws1.column_dimensions[get_column_letter(idx)].width = w
    ws1.page_setup.orientation = ws1.ORIENTATION_LANDSCAPE
    ws1.page_setup.paperSize = ws1.PAPERSIZE_A4
    ws1.sheet_properties.pageSetUpPr.fitToPage = True
    ws1.page_setup.fitToWidth = 1
    ws1.page_setup.fitToHeight = 0

    # Sheet 2: Физические объёмы PKG_04 (IFC) и сверка исключённых проёмов
    ws2 = wb.create_sheet("Объёмы_IFC_PKG04")
    headers2 = [
        "Поз.",
        "Конструкция / Работа",
        "Ед. изм.",
        "Объём",
        "Цена ед., USD",
        "Сумма, USD",
        "Включено в сводную",
        "Примечание",
    ]
    ws2.append(headers2)
    for c in range(1, len(headers2) + 1):
        cell = ws2.cell(1, c)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = CELL_BORDER
    ws2.row_dimensions[1].height = 26

    for idx, v in enumerate(pkg04_volumes, start=2):
        ws2.append(
            [
                v["code"],
                v["name"],
                v["unit"],
                v["qty"],
                v["unit_price_usd"],
                f"=D{idx}*E{idx}",
                v["included_in_master"],
                v["note"],
            ]
        )
        for c in range(1, len(headers2) + 1):
            cell = ws2.cell(idx, c)
            cell.border = CELL_BORDER
            cell.alignment = Alignment(
                vertical="center",
                horizontal="center" if c in (1, 3) else ("right" if c in (4, 5, 6) else "left"),
                wrap_text=True,
            )
        ws2.cell(idx, 5).number_format = "#,##0.00"
        ws2.cell(idx, 6).number_format = "#,##0.00"

    v_last = max(2, len(pkg04_volumes) + 1)
    ws2.append(
        [
            "ИТОГО",
            "Сумма включённых строк общестроя (коробка/отделка EH)",
            "",
            f"=SUM(D2:D{v_last})",
            "",
            f'=SUMIF(G2:G{v_last},"Да (коробка/отделка EH)",F2:F{v_last})',
            "Без OP-* (в пакете «Изделия и мебель»)",
            "Физические объёмы сверены с пакетом «Общестрой»",
        ]
    )
    for c in range(1, len(headers2) + 1):
        cell = ws2.cell(v_last + 1, c)
        cell.fill = TOTAL_FILL
        cell.font = Font(name="Calibri", size=10, bold=True)
        cell.border = CELL_BORDER
    ws2.cell(v_last + 1, 6).number_format = "#,##0.00"

    for idx, w in enumerate([10, 48, 9, 12, 13, 14, 24, 42], start=1):
        ws2.column_dimensions[get_column_letter(idx)].width = w
    ws2.page_setup.orientation = ws2.ORIENTATION_LANDSCAPE
    ws2.page_setup.paperSize = ws2.PAPERSIZE_A4
    ws2.sheet_properties.pageSetUpPr.fitToPage = True
    ws2.page_setup.fitToWidth = 1
    ws2.page_setup.fitToHeight = 0

    wb.save(xlsx_path)
    wb.close()


def main() -> int:
    summary = build_master_budget(REPO_ROOT)
    print(
        f"[MASTER BUDGET OK] Packages={summary['packages_complete']}/{summary['packages_total']} "
        f"| P1=${summary['subtotal_phase1_usd']:,.2f} P2=${summary['subtotal_phase2_usd']:,.2f} "
        f"| Reserve15%=${summary['reserve_usd']:,.2f} "
        f"| GrandTotal=${summary['grand_total_usd']:,.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
