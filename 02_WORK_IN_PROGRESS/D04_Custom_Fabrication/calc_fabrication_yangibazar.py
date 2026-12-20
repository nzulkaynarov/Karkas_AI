"""Parametric fabrication calculation engine and BOM builder for PKG_03_Fabrication (KRK-001).

Reads live openings from eh_table.csv (via karkas_ai.services.eh_table_service), room geometry
from eh_section_1200.json, and optional fabrication_overrides.json. Generates:
  - 02_WORK_IN_PROGRESS/D04_Custom_Fabrication/fabrication_summary.json
  - 02_WORK_IN_PROGRESS/D04_Custom_Fabrication/04_BOM_Spec.xlsx
  - 03_DELIVERABLES/PKG_03_Fabrication/04_BOM_Spec.xlsx
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = REPO_ROOT / "src"
for p in (str(REPO_ROOT), str(SRC_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from karkas_ai.services.eh_table_service import list_eh_openings  # noqa: E402

WIP_D04 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D04_Custom_Fabrication"
WIP_D02 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation"
DELIV_PKG03 = REPO_ROOT / "03_DELIVERABLES" / "PKG_03_Fabrication"
OVERRIDES_PATH = WIP_D04 / "fabrication_overrides.json"
SECTION_PATH = WIP_D02 / "eh_section_1200.json"
SUMMARY_PATH = WIP_D04 / "fabrication_summary.json"

DEFAULT_KITCHEN_LENGTH_MM = 3600
DEFAULT_COUNTERTOP_HEIGHT_MM = 900
DEFAULT_VERANDA_GLAZING_M2 = 18.5

KM1_WIDTH_MM = 720
KM1_DEPTH_MM = 160
KM1_HEIGHT_MM = 680
KM1_SHEET_MM = 2.0

HEADER_FILL = PatternFill("solid", fgColor="0F172A")
HEADER_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
SUBTOTAL_FILL = PatternFill("solid", fgColor="FEF3C7")
TOTAL_FILL = PatternFill("solid", fgColor="DCFCE7")
WARN_FILL = PatternFill("solid", fgColor="FFFBEB")
OK_FILL = PatternFill("solid", fgColor="F0FDF4")
RED_FILL = PatternFill("solid", fgColor="FEF2F2")
THIN_SIDE = Side(style="thin", color="CBD5E1")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)


def _load_overrides() -> dict[str, Any]:
    if not OVERRIDES_PATH.is_file():
        return {}
    try:
        data = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _load_rooms_geometry() -> dict[int, dict[str, Any]]:
    if not SECTION_PATH.is_file():
        return {}
    data = json.loads(SECTION_PATH.read_text(encoding="utf-8"))
    rooms: dict[int, dict[str, Any]] = {}
    for r in data.get("rooms", []):
        num = int(r["num"])
        bx0, by0, bx1, by1 = [float(v) for v in r["bounds"]]
        rooms[num] = {
            "num": num,
            "width_mm": round(bx1 - bx0, 1),
            "length_mm": round(by1 - by0, 1),
            "area_m2": float(r["area_m2"]),
            "bounds": [bx0, by0, bx1, by1],
        }
    return rooms


def _mark_sort_key(mark: str) -> tuple[int, int, str]:
    if mark.startswith("О") and mark[1:].isdigit():
        return (0, int(mark[1:]), mark)
    if mark.startswith("Д") and mark[1:].isdigit():
        return (1, int(mark[1:]), mark)
    return (2, 99, mark)


def format_mark_ranges(marks: list[str], prefix: str) -> str:
    """Compress marks like О1,О2,О3,О5 into 'О1–О3, О5' (only marks with the given prefix)."""
    nums = sorted(
        {
            int(m[len(prefix) :])
            for m in marks
            if m.startswith(prefix) and m[len(prefix) :].isdigit()
        }
    )
    parts: list[str] = []
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        a, b = nums[i], nums[j]
        parts.append(f"{prefix}{a}" if a == b else f"{prefix}{a}–{prefix}{b}")
        i = j + 1
    return ", ".join(parts) or "—"


def _style_header(ws: openpyxl.worksheet.worksheet.Worksheet, ncols: int) -> None:
    for c in range(1, ncols + 1):
        cell = ws.cell(1, c)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = CELL_BORDER
    ws.row_dimensions[1].height = 28


def _configure_print(ws: openpyxl.worksheet.worksheet.Worksheet, landscape: bool = True) -> None:
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE if landscape else ws.ORIENTATION_PORTRAIT
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def _auto_widths(ws: openpyxl.worksheet.worksheet.Worksheet, widths: list[float]) -> None:
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w


def compute_summary(openings: list[Any] | None = None) -> dict[str, Any]:
    """The fabrication figures; `openings` replaces eh_table.csv for a trial recalculation."""
    overrides = _load_overrides()
    kitchen_len_raw = int(overrides.get("kitchen_length_mm", DEFAULT_KITCHEN_LENGTH_MM))
    kitchen_length_mm = max(2400, min(4800, kitchen_len_raw))
    countertop_raw = int(overrides.get("countertop_height_mm", DEFAULT_COUNTERTOP_HEIGHT_MM))
    countertop_height_mm = max(820, min(950, countertop_raw))
    veranda_glazing_m2 = round(
        max(1.0, float(overrides.get("veranda_glazing_m2", DEFAULT_VERANDA_GLAZING_M2))), 2
    )

    rooms = _load_rooms_geometry()
    pom8 = rooms.get(8, {"width_mm": 2477.0, "length_mm": 5379.0, "area_m2": 13.32})
    pom2 = rooms.get(2, {"width_mm": 2945.0, "length_mm": 1828.0, "area_m2": 5.38})
    pom6 = rooms.get(6, {"width_mm": 2477.0, "length_mm": 1805.0, "area_m2": 4.47})

    source = openings if openings is not None else list_eh_openings(REPO_ROOT)
    raw_openings = [o for o in source if o.mark.startswith(("О", "Д")) and o.element_name]
    raw_openings.sort(key=lambda o: _mark_sort_key(o.mark))
    window_marks = format_mark_ranges([o.mark for o in raw_openings], "О")
    door_marks = format_mark_ranges([o.mark for o in raw_openings], "Д")

    openings_data: list[dict[str, Any]] = []
    windows_area_m2 = 0.0
    ext_glass_doors_area_m2 = 0.0
    measured_count = 0
    assumption_count = 0
    o8_sill_mm = 900.0

    for item in raw_openings:
        area_m2 = round((item.width_mm * item.height_mm) / 1_000_000.0, 2)
        if item.status == "замер":
            measured_count += 1
            gate_label = "ГОТОВО В ЦЕХ (ЗАМЕР)"
        else:
            assumption_count += 1
            gate_label = "ЗАМЕР ОБЯЗАТЕЛЕН [ASSUMPTION]"

        if item.mark == "Д3":
            gate_label = (
                "Нужна подпись инженера · вент. решётка ≥250 см²"
                if item.status == "замер"
                else "Нужна подпись инженера · ЗАМЕР + решётка ≥250 см²"
            )

        if item.mark.startswith("О"):
            windows_area_m2 += area_m2
        elif item.mark in {"Д1", "Д2"}:
            ext_glass_doors_area_m2 += area_m2

        if item.mark == "О8":
            o8_sill_mm = item.sill_mm

        openings_data.append(
            {
                "record_id": item.record_id,
                "mark": item.mark,
                "element_name": item.element_name,
                "rooms": ", ".join(f"пом. {n}" for n in item.room_nums) or "—",
                "room_nums": item.room_nums,
                "fill_kind": item.fill_kind,
                "width_mm": int(round(item.width_mm)),
                "height_mm": int(round(item.height_mm)),
                "sill_mm": int(round(item.sill_mm)),
                "area_m2": area_m2,
                "status": item.status,
                "gate_label": gate_label,
                "note": item.note,
            }
        )

    windows_area_m2 = round(windows_area_m2, 2)
    ext_glass_doors_area_m2 = round(ext_glass_doors_area_m2, 2)

    o8_delta_mm = int(round(o8_sill_mm - countertop_height_mm))
    o8_warning = ""
    if o8_sill_mm < countertop_height_mm:
        o8_warning = (
            f"Внимание: столешница ({countertop_height_mm} мм) выше низа окна О8 "
            f"({int(round(o8_sill_mm))} мм) — проверить при замере!"
        )
    elif o8_sill_mm == countertop_height_mm:
        o8_warning = (
            f"Внимание: столешница ({countertop_height_mm} мм) вровень с низом О8 — "
            "сверить узел подоконника!"
        )

    room8_clearance_ok = kitchen_length_mm <= int(pom8["length_mm"] - 725)
    countertop_length_mm = kitchen_length_mm - 600

    # Parametric kitchen cabinet modules (base run + tall column)
    cargo_width_mm = max(200, kitchen_length_mm - 3200)
    upper_len_mm = countertop_length_mm
    kitchen_modules: list[dict[str, Any]] = [
        {
            "code": "КХ-П1",
            "name": "Пенал под холодильник / встроенную технику",
            "width_mm": 600,
            "depth_mm": 600,
            "height_mm": 2220,
            "qty": 1,
            "mass_kg": 72,
            "binding": "Линия 2.05 (холодильник)",
        },
        {
            "code": "КХ-Н1",
            "name": "Тумба под мойку + система осмоса (вырез под ВК-11)",
            "width_mm": 800,
            "depth_mm": 580,
            "height_mm": 762,
            "qty": 1,
            "mass_kg": 34,
            "binding": "ВК-11 (ХВС/ГВС/К1 Ø50)",
        },
        {
            "code": "КХ-Н2",
            "name": "Фасад и ниша посудомоечной машины 600 мм",
            "width_mm": 600,
            "depth_mm": 580,
            "height_mm": 762,
            "qty": 1,
            "mass_kg": 18,
            "binding": "ВК-12 + Линия 2.05",
        },
        {
            "code": "КХ-Н3",
            "name": "Модуль выдвижных ящиков (3 шт., Blum Tandembox)",
            "width_mm": 600,
            "depth_mm": 580,
            "height_mm": 762,
            "qty": 1,
            "mass_kg": 44,
            "binding": "Фартук: розетки 2.04 (H=1100)",
        },
        {
            "code": "КХ-Н4",
            "name": "Тумба под духовой шкаф и варочную панель",
            "width_mm": 600,
            "depth_mm": 580,
            "height_mm": 762,
            "qty": 1,
            "mass_kg": 38,
            "binding": "Линия 2.03 (варка/духовка)",
        },
        {
            "code": "КХ-Н5",
            "name": "Бутылочница / доборная секция (выравнивание длины)",
            "width_mm": cargo_width_mm,
            "depth_mm": 580,
            "height_mm": 762,
            "qty": 1,
            "mass_kg": 19,
            "binding": "Компенсация стены пом. 8",
        },
        {
            "code": "КХ-СТ",
            "name": "Столешница кварц/compact-HPL 38 мм (ЧПУ вырезы)",
            "width_mm": countertop_length_mm,
            "depth_mm": 600,
            "height_mm": 38,
            "qty": 1,
            "mass_kg": 82,
            "binding": f"H={countertop_height_mm} мм · DXF 1:1",
        },
        {
            "code": "КХ-В1",
            "name": "Верхние навесные шкафы (единый блок + вытяжка)",
            "width_mm": upper_len_mm,
            "depth_mm": 340,
            "height_mm": 820,
            "qty": 1,
            "mass_kg": 68,
            "binding": "Вытяжка H=2050 мм · 2.04",
        },
        {
            "code": "КМ-1",
            "name": "Стальной защитный кожух коллектора ШК-1 (S=2.0 мм)",
            "width_mm": KM1_WIDTH_MM,
            "depth_mm": KM1_DEPTH_MM,
            "height_mm": KM1_HEIGHT_MM,
            "qty": 1,
            "mass_kg": 16,
            "binding": "пом. 7 / ШК-1 · STEP + DXF 1:1",
        },
    ]

    bom_items: list[dict[str, Any]] = [
        {
            "phase": "Оч.1 EH",
            "sku": "WIN-AL-RAL7024",
            "name": f"Окна {window_marks}: алюминий с терморазрывом RAL 7024, 2-кам. Low-E",
            "unit": "м²",
            "qty": windows_area_m2,
            "price_usd": 145.0,
            "note": "Уточнить после замера (eh_table.csv → замер) [ASSUMPTION]",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "DOOR-EXT-TH",
            "name": "Входные двери термо-стеклопакет Д1 (1400×2100) + Д2 (900×2100)",
            "unit": "м²",
            "qty": ext_glass_doors_area_m2,
            "price_usd": 195.0,
            "note": "Веранда + кухня; сверить порог чистого пола [ASSUMPTION]",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "DOOR-BLR-D3",
            "name": "Дверь техническая утеплённая котельной Д3 (900×2100, вент. ≥250 см²)",
            "unit": "компл.",
            "qty": 1.0,
            "price_usd": 420.0,
            "note": "[Нужна подпись инженера] пом. 6 котельная: приток горения + доводчик",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "DOOR-INT-4",
            "name": "Межкомнатные влагостойкие двери Д4–Д7 (скрытые петли, магн. замок)",
            "unit": "компл.",
            "qty": 4.0,
            "price_usd": 240.0,
            "note": "Сверить сторону открывания на объекте [ASSUMPTION]",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "VER-SLIDE-VG1",
            "name": "Раздвижное алюминиевое остекление веранды ВГ-1 (27.3 м²)",
            "unit": "м²",
            "qty": veranda_glazing_m2,
            "price_usd": 135.0,
            "note": "[ASSUMPTION — обмер проёмов веранды]",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "CAB-KH1-EH",
            "name": f"Кухонный гарнитур КХ-1 ({kitchen_length_mm} мм, МДФ эмаль/Egger, Blum)",
            "unit": "п.м.",
            "qty": round(kitchen_length_mm / 1000.0, 2),
            "price_usd": 680.0,
            "note": "пом. 8 (вдоль стены Wall_06), отступ ТП-9 = 600 мм",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "TOP-KH1-CNC",
            "name": f"Столешница КХ-1-СТ кварц/HPL ({countertop_length_mm} мм, вырезы ЧПУ)",
            "unit": "п.м.",
            "qty": round(countertop_length_mm / 1000.0, 2),
            "price_usd": 290.0,
            "note": "Вырезы мойка ВК-11, смеситель Ø35, варка 2.03 (DXF 1:1)",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "VAN-MV1-P2",
            "name": "Тумба влагостойкая + зеркальный шкаф МВ-1 (пом. 2 Ванная)",
            "unit": "компл.",
            "qty": 1.0,
            "price_usd": 540.0,
            "note": "Учёт вывода ВК-02 и розетки IP44",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "MTL-KM1-SHROUD",
            "name": "Кожух защитный стальной КМ-1 (ШК-1, S=2.0 мм, RAL 7024, лазер+гиб)",
            "unit": "компл.",
            "qty": 1.0,
            "price_usd": 165.0,
            "note": "Производство по KM1_Collector_Shroud.step + DXF 1:1",
        },
        {
            "phase": "Оч.1 EH",
            "sku": "WIN-SILLS-TRIM",
            "name": f"Комплект подоконников, отливов и пароизоляционных лент ({window_marks})",
            "unit": "п.м.",
            "qty": 19.2,
            "price_usd": 18.0,
            "note": "Суммарная длина подоконных узлов EH [ASSUMPTION]",
        },
        {
            "phase": "Оч.2 План",
            "sku": "EMB-SB-ANCHOR",
            "name": "Закладные стальные пластины и термоанкеры остекления SB (Очередь 2)",
            "unit": "компл.",
            "qty": 1.0,
            "price_usd": 310.0,
            "note": "[ASSUMPTION: Очередь 2 — резерв под сауну/террасу]",
        },
    ]

    bom_phase1_usd = round(
        sum(i["qty"] * i["price_usd"] for i in bom_items if i["phase"] == "Оч.1 EH"), 2
    )
    bom_phase2_usd = round(
        sum(i["qty"] * i["price_usd"] for i in bom_items if i["phase"] == "Оч.2 План"), 2
    )

    return {
        "object_name": "Дом мечты в Янгибазаре (KRK-001)",
        "kitchen_length_mm": kitchen_length_mm,
        "countertop_length_mm": countertop_length_mm,
        "countertop_height_mm": countertop_height_mm,
        "veranda_glazing_m2": veranda_glazing_m2,
        "room8_width_mm": pom8["width_mm"],
        "room8_length_mm": pom8["length_mm"],
        "room8_area_m2": pom8["area_m2"],
        "room2_area_m2": pom2["area_m2"],
        "room6_area_m2": pom6["area_m2"],
        "room8_clearance_ok": room8_clearance_ok,
        "o8_sill_mm": int(round(o8_sill_mm)),
        "countertop_vs_o8_delta_mm": o8_delta_mm,
        "o8_warning": o8_warning,
        "openings_total": len(openings_data),
        "openings_measured": measured_count,
        "openings_assumption": assumption_count,
        "windows_area_m2": windows_area_m2,
        "ext_glass_doors_area_m2": ext_glass_doors_area_m2,
        "km1_dims_mm": {
            "width_mm": KM1_WIDTH_MM,
            "depth_mm": KM1_DEPTH_MM,
            "height_mm": KM1_HEIGHT_MM,
            "sheet_mm": KM1_SHEET_MM,
        },
        "bom_phase1_usd": bom_phase1_usd,
        "bom_phase2_usd": bom_phase2_usd,
        "bom_estimated_usd": round(bom_phase1_usd + bom_phase2_usd, 2),
        "openings": openings_data,
        "window_marks": window_marks,
        "door_marks": door_marks,
        "kitchen_modules": kitchen_modules,
        "bom_items": bom_items,
    }


def write_bom_xlsx(summary: dict[str, Any], out_path: Path) -> None:
    wb = openpyxl.Workbook()

    # Sheet 1: BOM_PKG03
    ws1 = wb.active
    ws1.title = "BOM_PKG03"
    headers1 = [
        "№",
        "Очередь",
        "Артикул / Код",
        "Наименование изделия / узла",
        "Ед.",
        "Кол-во",
        "Цена, USD",
        "Сумма, USD",
        "Примечание / Показатель Poka-Yoke",
    ]
    ws1.append(headers1)
    _style_header(ws1, len(headers1))

    items = summary["bom_items"]
    for idx, it in enumerate(items, start=1):
        r = idx + 1
        ws1.append(
            [
                idx,
                it["phase"],
                it["sku"],
                it["name"],
                it["unit"],
                it["qty"],
                it["price_usd"],
                f"=F{r}*G{r}",
                it["note"],
            ]
        )
        fill = RED_FILL if "[RED ZONE]" in it["note"] else None
        for c in range(1, len(headers1) + 1):
            cell = ws1.cell(r, c)
            cell.border = CELL_BORDER
            cell.alignment = Alignment(
                vertical="center",
                horizontal="center" if c in (1, 2, 5) else ("right" if c in (6, 7, 8) else "left"),
                wrap_text=True,
            )
            if fill is not None:
                cell.fill = fill
        ws1.cell(r, 6).number_format = "0.00"
        ws1.cell(r, 7).number_format = "#,##0.00"
        ws1.cell(r, 8).number_format = "#,##0.00"

    last = len(items) + 1
    r_p1 = last + 1
    r_p2 = last + 2
    r_tot = last + 3

    ws1.append(
        [
            "",
            "Оч.1 EH",
            "",
            "Итого Очередь 1 (Старый дом EH)",
            "",
            "",
            "",
            f'=SUMIF(B2:B{last},"Оч.1 EH",H2:H{last})',
            "Подтвердить проёмы замером до запуска в цех",
        ]
    )
    ws1.append(
        [
            "",
            "Оч.2 План",
            "",
            "Итого Очередь 2 (Резерв закладных SB)",
            "",
            "",
            "",
            f'=SUMIF(B2:B{last},"Оч.2 План",H2:H{last})',
            "Оценочный резерв под Очередь 2",
        ]
    )
    ws1.append(
        [
            "",
            "ВСЕГО",
            "",
            "ВСЕГО ПО ПАКЕТУ «Изделия и мебель» (Оч.1 + Оч.2)",
            "",
            f"=SUM(F2:F{last})",
            "",
            f"=SUM(H2:H{last})",
            "Без учёта НДС и монтажа на объекте",
        ]
    )

    for rr, fill in ((r_p1, SUBTOTAL_FILL), (r_p2, SUBTOTAL_FILL), (r_tot, TOTAL_FILL)):
        for c in range(1, len(headers1) + 1):
            cell = ws1.cell(rr, c)
            cell.fill = fill
            cell.font = Font(name="Calibri", size=10, bold=True)
            cell.border = CELL_BORDER
        ws1.cell(rr, 8).number_format = "#,##0.00"
    ws1.cell(r_tot, 6).number_format = "0.00"

    _auto_widths(ws1, [5, 11, 17, 46, 8, 10, 12, 14, 38])
    _configure_print(ws1, landscape=True)

    # Sheet 2: Окна_и_Двери_EH
    ws2 = wb.create_sheet("Окна_и_Двери_EH")
    headers2 = [
        "Марка",
        "Элемент IFC",
        "Помещение",
        "Тип",
        "Ширина, мм",
        "Высота, мм",
        "Низ, мм",
        "Площадь, м²",
        "Статус в eh_table",
        "Допуск в производство",
    ]
    ws2.append(headers2)
    _style_header(ws2, len(headers2))

    ops = summary["openings"]
    for idx, op in enumerate(ops, start=1):
        r = idx + 1
        ws2.append(
            [
                op["mark"],
                op["element_name"],
                op["rooms"],
                op["fill_kind"],
                op["width_mm"],
                op["height_mm"],
                op["sill_mm"],
                f"=ROUND(E{r}*F{r}/1000000,2)",
                op["status"],
                op["gate_label"],
            ]
        )
        row_fill = (
            RED_FILL if op["mark"] == "Д3" else (OK_FILL if op["status"] == "замер" else WARN_FILL)
        )
        for c in range(1, len(headers2) + 1):
            cell = ws2.cell(r, c)
            cell.border = CELL_BORDER
            cell.fill = row_fill
            cell.alignment = Alignment(
                vertical="center",
                horizontal="center" if c in (1, 5, 6, 7, 8, 9) else "left",
                wrap_text=True,
            )
        ws2.cell(r, 8).number_format = "0.00"

    op_last = len(ops) + 1
    ws2.append(
        [
            "ИТОГО",
            f"{len(ops)} проёмов",
            "",
            "",
            "",
            "",
            "",
            f"=SUM(H2:H{op_last})",
            f"замер: {summary['openings_measured']}",
            f"треб. замер: {summary['openings_assumption']}",
        ]
    )
    for c in range(1, len(headers2) + 1):
        cell = ws2.cell(op_last + 1, c)
        cell.fill = TOTAL_FILL
        cell.font = Font(name="Calibri", size=10, bold=True)
        cell.border = CELL_BORDER
    ws2.cell(op_last + 1, 8).number_format = "0.00"
    _auto_widths(ws2, [8, 19, 18, 20, 12, 12, 10, 12, 16, 36])
    _configure_print(ws2, landscape=True)

    # Sheet 3: Кухня_и_Цех_D04
    ws3 = wb.create_sheet("Кухня_и_Цех_D04")
    headers3 = [
        "Код",
        "Наименование модуля / узла",
        "Ширина, мм",
        "Глубина, мм",
        "Высота, мм",
        "Кол-во, шт",
        "Масса, кг",
        "Привязка к смежным разделам",
    ]
    ws3.append(headers3)
    _style_header(ws3, len(headers3))

    mods = summary["kitchen_modules"]
    for idx, m in enumerate(mods, start=1):
        r = idx + 1
        ws3.append(
            [
                m["code"],
                m["name"],
                m["width_mm"],
                m["depth_mm"],
                m["height_mm"],
                m["qty"],
                m["mass_kg"],
                m["binding"],
            ]
        )
        for c in range(1, len(headers3) + 1):
            cell = ws3.cell(r, c)
            cell.border = CELL_BORDER
            cell.alignment = Alignment(
                vertical="center",
                horizontal="center" if c in (1, 3, 4, 5, 6, 7) else "left",
                wrap_text=True,
            )

    m_last = len(mods) + 1
    ws3.append(
        [
            "ИТОГО",
            "База кухни КХ-1 (поз. 1–6) / общая масса позиций",
            "=SUM(C2:C7)",
            "",
            "",
            f"=SUM(F2:F{m_last})",
            f"=SUM(G2:G{m_last})",
            "Сверить длину пом. 8 и низ окна О8",
        ]
    )
    for c in range(1, len(headers3) + 1):
        cell = ws3.cell(m_last + 1, c)
        cell.fill = TOTAL_FILL
        cell.font = Font(name="Calibri", size=10, bold=True)
        cell.border = CELL_BORDER

    _auto_widths(ws3, [10, 46, 12, 12, 12, 11, 11, 34])
    _configure_print(ws3, landscape=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    wb.close()


def main() -> int:
    WIP_D04.mkdir(parents=True, exist_ok=True)
    DELIV_PKG03.mkdir(parents=True, exist_ok=True)
    summary = compute_summary()
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    bom_wip = WIP_D04 / "04_BOM_Spec.xlsx"
    write_bom_xlsx(summary, bom_wip)
    shutil.copy2(bom_wip, DELIV_PKG03 / "04_BOM_Spec.xlsx")
    print(
        f"[FAB CALC OK] Kitchen={summary['kitchen_length_mm']}mm "
        f"TopH={summary['countertop_height_mm']}mm "
        f"| Openings={summary['openings_total']} (measured={summary['openings_measured']}) "
        f"| WinArea={summary['windows_area_m2']}m2 "
        f"| BOM P1=${summary['bom_phase1_usd']} P2=${summary['bom_phase2_usd']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
