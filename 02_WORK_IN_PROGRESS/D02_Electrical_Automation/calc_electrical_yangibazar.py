"""Electrical load, lines and priced materials of the object: the old house and the later stage.

The old house (stage 1, built now) is counted from the section's table of points
(`eo_points.csv`) over the plan of the house, by `karkas_ai.services.electrical`: the same
numbers as on the fitter's sheets. One phase, by the owner's word of 2026-12-22. The new house,
the sauna and the pool (stage 2) are an early estimate kept for the budget only: it was made
for three phases and is to be redone when their design starts.
"""

from __future__ import annotations

import json
import math
import shutil
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from karkas_ai.services import base_plan, electrical, section_files  # noqa: E402

WIP_D02 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation"
DELIV_PKG01 = REPO_ROOT / "03_DELIVERABLES" / "PKG_01_Electrical"


@dataclass(frozen=True)
class Circuit:
    cid: str
    stage: str  # "Очередь 1 (EH)" | "Очередь 2 (План)"
    panel: str
    zone: str
    name: str
    phase: str  # "1Ф" (one-phase input), "L1", "L2", "L3", "3F", "2F(L1+L3)"
    power_w: float
    demand_factor: float
    cos_phi: float
    breaker: str
    rcd: str
    cable: str
    length_m: float
    red_zone: bool = False
    note: str = ""

    @property
    def design_power_w(self) -> float:
        return round(self.power_w * self.demand_factor, 1)

    @property
    def current_a(self) -> float:
        if self.phase == "3F":
            return round(self.power_w / (math.sqrt(3) * 400.0 * self.cos_phi), 1)
        if self.phase.startswith("2F"):
            return round(self.power_w / (2.0 * 230.0 * self.cos_phi), 1)
        return round(self.power_w / (230.0 * self.cos_phi), 1)


STAGE_1, STAGE_2 = "Очередь 1 (Старый дом)", "Очередь 2 (План)"
HOUSE_PANEL, MAIN_PANEL = "Щит дома (зал)", "Основной щит участка (котельная)"
LOW_PANEL = "Слаботочный щит (зал)"
_PANELS = {"panel": HOUSE_PANEL, "panel_input": MAIN_PANEL, "panel_low": LOW_PANEL}
INPUT_M = 10  # the meter hangs on the facade beside the boiler room; to be measured on site


def read_section() -> electrical.Electrics:
    """The section as its table holds it; a line's power may be set by a person."""
    rows = section_files.parse_csv((WIP_D02 / "eo_points.csv").read_text(encoding="utf-8"))
    power = {
        cid: int(float(patch["power_w"]))
        for cid, patch in _overrides().items()
        if "power_w" in patch
    }
    return electrical.of_table(base_plan.load(REPO_ROOT), rows, power)


def house_circuits(eo: electrical.Electrics) -> list[Circuit]:
    """The lines of the old house: what each feeds and where, its cable by walls and ceiling."""
    return [
        Circuit(
            g.number,
            STAGE_1,
            _PANELS.get(g.start, HOUSE_PANEL),
            ", ".join(dict.fromkeys(p.room for p in g.points)),
            g.name,
            "1Ф" if g.watts else "—",
            g.watts,
            g.demand,
            0.95,
            g.breaker,
            g.rcd,
            g.cable,
            g.cable_m,
            red_zone=g.red_zone,
            note="[Нужна подпись инженера]" if g.red_zone else "",
        )
        for g in electrical.groups(eo)
    ]


#: The later stage only; the lines of the old house are added from the table in `main`.
CIRCUITS: list[Circuit] = [
    # --- ОЧЕРЕДЬ 2 (ПЛАН): ЩР-1 Новый дом NH (Кухня-гостиная 39.9 м², Тех. 4.3 м², СЭС) ---
    Circuit(
        "1.01",
        "Очередь 2 (План)",
        "ЩР-1 (Новый дом NH)",
        "NH Техническая 4.3 м²",
        "Тепловой насос воздух-вода (наружный + внутренний блок)",
        "3F",
        5500,
        0.85,
        0.90,
        "C16A 3P",
        "УЗО 4P 40A 30мА (Тип A)",
        "ВВГнг(А)-LS 5×2.5",
        18,
        note="[ASSUMPTION] Подключение при строительстве NH",
    ),
    Circuit(
        "1.02",
        "Очередь 2 (План)",
        "ЩР-1 (Новый дом NH)",
        "NH Техническая 4.3 м²",
        "ТЭН бака 200 л + насосы ТП + внутрипольные конвекторы",
        "L1",
        2800,
        0.70,
        0.98,
        "C16A 1P",
        "Дифавтомат C16 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        14,
    ),
    Circuit(
        "1.03",
        "Очередь 2 (План)",
        "ЩР-1 (Новый дом NH)",
        "NH Техническая 4.3 м²",
        "Стиральная + сушильная машины (колонна)",
        "L2",
        3000,
        0.75,
        0.95,
        "C16A 1P",
        "Дифавтомат C16 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        12,
    ),
    Circuit(
        "1.04",
        "Очередь 2 (План)",
        "ЩР-1 (Новый дом NH)",
        "NH Кухня-гостиная 39.9 м²",
        "Варочная панель (индукция, 2 фазы) на полуострове",
        "2F(L1+L3)",
        7200,
        0.70,
        0.98,
        "C25A 2P+N",
        "УЗО 4P 40A 30мА (Тип A)",
        "ВВГнг(А)-LS 4×4.0",
        18,
    ),
    Circuit(
        "1.05",
        "Очередь 2 (План)",
        "ЩР-1 (Новый дом NH)",
        "NH Кухня-гостиная 39.9 м²",
        'Духовой шкаф + холодильник + ПММ + ТВ 75" + розетки',
        "L2",
        4200,
        0.65,
        0.95,
        "2× C16A 1P",
        "УЗО 2P 40A 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        36,
    ),
    Circuit(
        "1.06",
        "Очередь 2 (План)",
        "ЩР-1 (Новый дом NH)",
        "NH 2 этаж (Спальни 1–3, С/У)",
        "Розетки 2 этажа, санузлы (10 мА), освещение + пергола 6.6×2.2 м",
        "L3",
        3800,
        0.55,
        0.95,
        "B10A + 2× C16A",
        "УЗО 30мА + Диф 10мА",
        "ВВГнг(А)-LS 3×2.5 / 3×1.5",
        95,
    ),
    Circuit(
        "1.07",
        "Очередь 2 (План)",
        "ЩР-1 (Новый дом NH)",
        "NH Кровля (южный скат)",
        "СЭС 7 панелей (~3 кВт) — ввод инвертора в ВРУ (генерация)",
        "L3",
        0,
        0.0,
        1.0,
        "C16A 2P (двунапр.)",
        "УЗИП DC/AC + УЗО 30мА Тип A",
        "ВВГнг(А)-LS 3×4.0",
        20,
        red_zone=True,
        note="Генерация до 3.0 кВт; синхронизация [Нужна подпись инженера]",
    ),
    # --- ОЧЕРЕДЬ 2 (ПЛАН): ЩР-3 Сауна 4.2×9.0м, Бассейн 3.5×7.0м, Барбекю 7.3×3.4м ---
    Circuit(
        "3.01",
        "Очередь 2 (План)",
        "ЩР-3 (Сауна/Бассейн SB)",
        "SB Парная 4.8 м²",
        "Электрокаменка сауны (7.5 кВт, 3 фазы)",
        "3F",
        7500,
        0.90,
        1.00,
        "C16A 3P",
        "УЗО 4P 40A 30мА (Тип A)",
        "SiHF / РКГМ 5×2.5",
        14,
        red_zone=True,
        note="Термостойкий ввод >=180°C + ДСУП [Нужна подпись инженера]",
    ),
    Circuit(
        "3.02",
        "Очередь 2 (План)",
        "ЩР-3 (Сауна/Бассейн SB)",
        "SB Хозблок 5.9 м² / Бассейн",
        "Фильтр-насос, УФ/дозация, ролета бассейна 3.5×7.0 м",
        "L1",
        1900,
        0.85,
        0.88,
        "C16A 1P",
        "УЗО 2P 25A 10мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        16,
        red_zone=True,
        note="Строго УЗО 10мА + ДСУП чаши/лестницы [Нужна подпись инженера]",
    ),
    Circuit(
        "3.03",
        "Очередь 2 (План)",
        "ЩР-3 (Сауна/Бассейн SB)",
        "SB Хозблок 5.9 м²",
        "Тепловой насос бассейна (резерв подключения)",
        "L2",
        3500,
        0.75,
        0.90,
        "C20A 1P",
        "Дифавтомат C20 30мА (Тип A)",
        "ВВГнг(А)-LS 3×4.0",
        12,
    ),
    Circuit(
        "3.04",
        "Очередь 2 (План)",
        "ЩР-3 (Сауна/Бассейн SB)",
        "SB Комната отдыха + Душевая",
        "Мини-кухня сауны + розетки + свет 12/24В парной",
        "L3",
        2000,
        0.60,
        0.95,
        "B10A + C16A",
        "УЗО 2P 25A 10мА",
        "ВВГнг(А)-LS 3×2.5",
        28,
    ),
    Circuit(
        "3.05",
        "Очередь 2 (План)",
        "ЩР-3 (Сауна/Бассейн SB)",
        "Барбекю-павильон 7.3×3.4 м + Сад",
        "Холодильник, розетки столешницы, свет павильона и садовые столбики",
        "L1",
        2400,
        0.65,
        0.95,
        "B10A + C16A",
        "Дифавтомат C16 30мА (IP65)",
        "ВБШвнг(А)-LS 3×2.5",
        42,
    ),
]


def feeders(eo: electrical.Electrics) -> list[dict[str, object]]:
    inp = electrical.rules()["input"]
    cable = "3×10 — предварительно, выбрать по выделенной мощности"
    return [
        {
            "id": "F-00",
            "stage": STAGE_1,
            "from": "Счётчик на фасаде у форточки котельной",
            "to": MAIN_PANEL,
            "cable": str(inp.get("cable_in") or cable),
            "length_m": INPUT_M,
            "breaker": "Вводной 2P: 40, 50 или 63 А — по выделенной мощности",
        },
        {
            "id": "F-01",
            "stage": STAGE_1,
            "from": MAIN_PANEL,
            "to": HOUSE_PANEL,
            "cable": str(inp.get("cable_feed") or "ВВГнг(А)-LS " + cable),
            "length_m": electrical.feeder_m(eo) or 0,
            "breaker": "2P, на ступень меньше вводного",
        },
        {
            "id": "F-02",
            "stage": "Труба сейчас, кабель — Очередь 2",
            "from": MAIN_PANEL,
            "to": "ЩР-1 (новый дом)",
            "cable": "Труба ПНД Ø50 с протяжкой до отмостки",
            "length_m": 22,
            "breaker": "Место в щите",
        },
        {
            "id": "F-03",
            "stage": "Труба сейчас, кабель — Очередь 2",
            "from": MAIN_PANEL,
            "to": "ЩР-3 (сауна и бассейн)",
            "cable": "Труба ПНД Ø50 с протяжкой до отмостки",
            "length_m": 28,
            "breaker": "Место в щите",
        },
    ]


# Format: (sku, name, brand, stage, unit, qty, est_price_usd, note[, when it is bought])
Item = tuple[Any, ...]


def _bought(eo: electrical.Electrics) -> list[electrical.Buy]:
    """The purchase of the old house: the table's materials and the rows of the rules."""
    prices = json.loads((WIP_D02 / "eo_prices.json").read_text(encoding="utf-8"))
    bought = electrical.purchase(eo, prices)
    unknown = [b.name for b in bought if b.price is None]
    if unknown:
        raise SystemExit("Нет цены в eo_prices.json: " + "; ".join(unknown))
    return bought


def house_items(eo: electrical.Electrics) -> list[Item]:
    """What to buy for the old house, by the lots the rules name; what is put off is left
    out of the list (the task names it)."""
    return [
        (f"EO-{n:02d}", b.name, "", STAGE_1, b.unit, b.quantity, b.price, b.note, b.lot)
        for n, b in enumerate((b for b in _bought(eo) if not b.later), 1)
    ]


#: The later stage only; what the old house needs is added from the table in `main`.
BOM_ITEMS: list[Item] = [
    # --- ОЧЕРЕДЬ 2 (План — закупка при строительстве NH, Сауны и Бассейна) ---
    (
        "ENCL-SH1-54",
        "Щит 54 мод. (ЩР-1 Новый дом NH, тех. помещение 4.3 м²)",
        "ABB / Schneider / IEK",
        "Очередь 2 (План NH/SB)",
        "шт",
        1,
        110.0,
        "Этап строительства NH",
    ),
    (
        "ENCL-SH3-36",
        "Щит IP65 36 мод. (ЩР-3 Сауна / Хозблок 5.9 м²)",
        "ABB / Schneider / IEK",
        "Очередь 2 (План NH/SB)",
        "шт",
        1,
        95.0,
        "Этап строительства SB",
    ),
    (
        "PROT-P2-FEED",
        "Автоматы фидеров 4P C32A (×2) + группа NH/SB (3P C16 ×2, 2P C25, 1P ×10)",
        "IEC 60898",
        "Очередь 2 (План NH/SB)",
        "компл",
        1,
        210.0,
        "Автоматика ЩР-1 и ЩР-3",
    ),
    (
        "PROT-P2-RCD",
        "УЗО Тип A 4P (×3), 2P 30мА (×2), 2P 10мА (×2), Дифавтоматы (×4)",
        "IEC 61008/61009",
        "Очередь 2 (План NH/SB)",
        "компл",
        1,
        410.0,
        "Дифзащита ТН, СЭС, сауны и бассейна",
    ),
    (
        "EARTH-KIT-SB",
        "Доп. контур заземления и ДСУП чаши бассейна / сауны (R <= 4 Ом)",
        "Galmar / Zandz",
        "Очередь 2 (План NH/SB)",
        "компл",
        1,
        160.0,
        "Мокрая зона SB [Нужна подпись инженера]",
    ),
    (
        "CBL-VBSHV-5X6",
        "Кабель бронированный ВБШвнг(А)-LS 5×6 мм² (фидеры к ЩР-1 и ЩР-3)",
        "ГОСТ 31996",
        "Очередь 2 (План NH/SB)",
        "м",
        55,
        7.2,
        "Протяжка в заложенные гильзы ПНД",
    ),
    (
        "CBL-P2-POWER",
        "Кабель ВВГнг(А)-LS 4×4 + SiHF 5×2.5 + 3×2.5 + 3×1.5 (NH, Сауна, Барбекю)",
        "ГОСТ / Lapp",
        "Очередь 2 (План NH/SB)",
        "компл",
        1,
        890.0,
        "Разводка Очереди 2 (370 м кабеля)",
    ),
]


def compute_summary(eo: electrical.Electrics) -> dict[str, object]:
    """Totals of the old house, of the later stage, and the lines and feeders themselves."""
    house = [c for c in CIRCUITS if c.stage == STAGE_1]
    later = [c for c in CIRCUITS if c.stage == STAGE_2]
    inp = electrical.rules()["input"]

    eh_installed_kw = round(sum(c.power_w for c in house) / 1000.0, 2)
    eh_design_kw = round(sum(c.design_power_w for c in house) / 1000.0, 2)
    eh_simultaneous_kw = round(eh_design_kw * float(inp["together"]), 2)

    total_installed_kw = round(sum(c.power_w for c in CIRCUITS) / 1000.0, 2)
    sum_panel_design_kw = round(sum(c.design_power_w for c in CIRCUITS) / 1000.0, 2)
    site_simultaneous_kw = round(sum_panel_design_kw * 0.72, 2)

    panel_totals: dict[str, dict[str, float | int]] = {}
    for c in CIRCUITS:
        bucket = panel_totals.setdefault(
            c.panel,
            {"circuits": 0, "installed_kw": 0.0, "design_kw": 0.0},
        )
        bucket["circuits"] = int(bucket["circuits"]) + 1
        bucket["installed_kw"] = round(float(bucket["installed_kw"]) + c.power_w / 1000.0, 2)
        bucket["design_kw"] = round(float(bucket["design_kw"]) + c.design_power_w / 1000.0, 2)

    bom_p1 = round(sum(q * p for _, _, _, st, _, q, p, *_ in BOM_ITEMS if st == STAGE_1), 2)
    bom_p2 = round(sum(q * p for _, _, _, st, _, q, p, *_ in BOM_ITEMS if st != STAGE_1), 2)
    bought = _bought(eo)
    lots: dict[str, float] = {}
    for b in bought:
        if b.lot and not b.later:
            lots[b.lot] = round(lots.get(b.lot, 0.0) + b.quantity * float(b.price or 0), 2)

    return {
        "object_name": "Дом мечты в Янгибазаре (KRK-001)",
        "phases": int(inp["phases"]),
        "total_circuits": len(CIRCUITS),
        "eh_points": len(eo.points),
        "eh_circuits_count": len(house),
        "eh_installed_kw": eh_installed_kw,
        "eh_design_kw": eh_design_kw,
        "eh_simultaneous_kw": eh_simultaneous_kw,
        "eh_simultaneous_a": round(eh_simultaneous_kw * 1000 / float(inp["volts"])),
        "later_circuits_count": len(later),
        "total_installed_kw": total_installed_kw,
        "sum_panel_design_kw": sum_panel_design_kw,
        "site_simultaneous_kw": site_simultaneous_kw,
        "solar_generation_kwp": 3.0,
        "panel_totals": panel_totals,
        "circuits": [
            {
                **asdict(c),
                "design_power_w": c.design_power_w,
                "current_a": c.current_a,
            }
            for c in CIRCUITS
        ],
        "feeders": feeders(eo),
        "lots": [{"name": name, "usd": usd} for name, usd in lots.items()],
        "later": [
            {
                "lot": b.lot,
                "name": b.name,
                "unit": b.unit,
                "quantity": b.quantity,
                "price": b.price,
                "note": b.note,
            }
            for b in bought
            if b.later
        ],
        "bom_phase1_usd": bom_p1,
        "bom_phase2_usd": bom_p2,
        "bom_estimated_usd": round(bom_p1 + bom_p2, 2),
    }


def _style_header(ws: openpyxl.worksheet.worksheet.Worksheet, row_idx: int, col_count: int) -> None:
    fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    font = Font(name="DejaVu Sans", size=10, bold=True, color="FFFFFF")
    for col in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def write_bom_xlsx(target_path: Path, lines_between: list[dict[str, object]]) -> None:
    """Create multi-sheet XLSX with Phase 1 / Phase 2 separation and live SUM/SUMIF formulas."""
    wb = openpyxl.Workbook()

    ws_bom = wb.active
    ws_bom.title = "01_BOM_Spec"
    headers_bom = [
        "Артикул (SKU)",
        "Наименование позиции",
        "Бренд / Стандарт",
        "Очередь закупки",
        "Ед. изм.",
        "Количество (Qty)",
        "Ориент. цена, USD [ASSUMPTION]",
        "Сумма, USD",
        "Примечание / Зона",
        "Когда покупать",
    ]
    ws_bom.append(headers_bom)
    _style_header(ws_bom, 1, len(headers_bom))

    for idx, (sku, name, brand, stage, unit, qty, price, note, *lot) in enumerate(
        BOM_ITEMS, start=2
    ):
        when = lot[0] if lot else ""
        ws_bom.append([sku, name, brand, stage, unit, qty, price, f"=F{idx}*G{idx}", note, when])
        ws_bom.cell(row=idx, column=7).number_format = "#,##0.00"
        ws_bom.cell(row=idx, column=8).number_format = "#,##0.00"

    last_item_row = len(BOM_ITEMS) + 1
    p1_row = last_item_row + 1
    tot_row = last_item_row + 3

    ws_bom.append(
        [
            "",
            "ИТОГО ОЧЕРЕДЬ 1 (Старый дом — закупка сейчас)",
            "",
            "",
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 1*",F2:F{last_item_row})',
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 1*",H2:H{last_item_row})',
            "По таблице точек и листам ЭО",
        ]
    )
    ws_bom.append(
        [
            "",
            "ИТОГО ОЧЕРЕДЬ 2 (новый дом, сауна, бассейн — план)",
            "",
            "",
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 2*",F2:F{last_item_row})',
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 2*",H2:H{last_item_row})',
            "Ранняя оценка, пересчитать при проекте этих построек",
        ]
    )
    ws_bom.append(
        [
            "",
            "ОБЩИЙ ИТОГ ПО ВСЕЙ УСАДЬБЕ (Очередь 1 + Очередь 2)",
            "",
            "",
            "",
            f"=SUM(F2:F{last_item_row})",
            "",
            f"=SUM(H2:H{last_item_row})",
            "Цены [ASSUMPTION] — уточняются по запросу цены",
        ]
    )
    # The old house by the lots it is bought in: each a live sum over its own rows.
    lots = list(dict.fromkeys(item[8] for item in BOM_ITEMS if len(item) > 8 and item[8]))
    for lot in lots:
        ws_bom.append(
            [
                "",
                f"Старый дом, закупка {lot}",
                "",
                "",
                "",
                "",
                "",
                f'=SUMIF(J2:J{last_item_row},"{lot}",H2:H{last_item_row})',
                "",
            ]
        )
    for r in range(p1_row, tot_row + len(lots) + 1):
        for col in range(1, len(headers_bom) + 1):
            ws_bom.cell(row=r, column=col).font = Font(bold=True)
        ws_bom.cell(row=r, column=8).number_format = "#,##0.00"

    # Sheet 2: 02_Loads_Schedule
    ws_loads = wb.create_sheet("02_Loads_Schedule")
    headers_loads = [
        "Линия",
        "Очередь",
        "Щит",
        "Зона / Помещение",
        "Потребитель",
        "Фаза",
        "Р уст., Вт",
        "Кс",
        "Р расч., Вт",
        "I расч., А",
        "Автомат",
        "Дифзащита (УЗО)",
        "Кабель",
        "Длина трассы, м (Length)",
        "Подпись инженера / Примечание",
    ]
    ws_loads.append(headers_loads)
    _style_header(ws_loads, 1, len(headers_loads))

    for idx, c in enumerate(CIRCUITS, start=2):
        rz_prefix = "[RED ZONE] " if c.red_zone else ""
        ws_loads.append(
            [
                c.cid,
                c.stage,
                c.panel,
                c.zone,
                c.name,
                c.phase,
                c.power_w,
                c.demand_factor,
                f"=G{idx}*H{idx}",
                c.current_a,
                c.breaker,
                c.rcd,
                c.cable,
                c.length_m,
                f"{rz_prefix}{c.note}".strip(),
            ]
        )

    loads_total = len(CIRCUITS) + 2
    ws_loads.append(
        [
            "",
            "",
            "ИТОГО",
            "",
            "Сумма установленных и расчётных нагрузок",
            "",
            f"=SUM(G2:G{loads_total - 1})",
            "",
            f"=SUM(I2:I{loads_total - 1})",
            "",
            "",
            "",
            "Сумма трасс:",
            f"=SUM(N2:N{loads_total - 1})",
            "",
        ]
    )
    for col in range(1, len(headers_loads) + 1):
        ws_loads.cell(row=loads_total, column=col).font = Font(bold=True)

    # Sheet 3: 03_Feeders
    ws_feed = wb.create_sheet("03_Feeders")
    headers_feed = ["ID", "Очередь", "Откуда", "Куда", "Кабель", "Длина (Length), м", "Защита"]
    ws_feed.append(headers_feed)
    _style_header(ws_feed, 1, len(headers_feed))
    for f in lines_between:
        ws_feed.append(
            [f["id"], f["stage"], f["from"], f["to"], f["cable"], f["length_m"], f["breaker"]]
        )
    feed_total = len(lines_between) + 2
    ws_feed.append(["", "", "Итого длина магистралей", "", "", f"=SUM(F2:F{feed_total - 1})", ""])
    for col in range(1, len(headers_feed) + 1):
        ws_feed.cell(row=feed_total, column=col).font = Font(bold=True)

    for ws in (ws_bom, ws_loads, ws_feed):
        ws.freeze_panes = "A2"
        for col_idx in range(1, ws.max_column + 1):
            max_len = 12
            for row_idx in range(1, ws.max_row + 1):
                val = ws.cell(row=row_idx, column=col_idx).value
                if val is not None and not str(val).startswith("="):
                    max_len = max(max_len, min(len(str(val)) + 3, 46))
            ws.column_dimensions[get_column_letter(col_idx)].width = max_len

    target_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(target_path)
    wb.close()


def _overrides() -> dict[str, dict[str, object]]:
    path = WIP_D02 / "circuit_overrides.json"
    try:
        found = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError:
        return {}
    if not isinstance(found, dict):
        return {}
    return {str(cid): patch for cid, patch in found.items() if isinstance(patch, dict)}


def _apply_overrides_to_later_stage() -> None:
    overrides = _overrides()
    for idx, circuit in enumerate(CIRCUITS):
        patch = overrides.get(circuit.cid, {})
        updates: dict[str, object] = {}
        if "power_w" in patch:
            updates["power_w"] = float(str(patch["power_w"]))
        for key in ("phase", "note"):
            if key in patch:
                updates[key] = str(patch[key])
        if updates:
            CIRCUITS[idx] = replace(circuit, **updates)


def main() -> None:
    WIP_D02.mkdir(parents=True, exist_ok=True)
    DELIV_PKG01.mkdir(parents=True, exist_ok=True)

    eo = read_section()
    _apply_overrides_to_later_stage()
    CIRCUITS[:0] = house_circuits(eo)
    BOM_ITEMS[:0] = house_items(eo)
    summary = compute_summary(eo)
    summary_path = WIP_D02 / "electrical_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    wip_bom = WIP_D02 / "04_BOM_Spec.xlsx"
    write_bom_xlsx(wip_bom, feeders(eo))
    shutil.copy2(wip_bom, DELIV_PKG01 / "04_BOM_Spec.xlsx")

    print(
        f"[CALC OK] house: {summary['eh_points']} points, {summary['eh_circuits_count']} lines, "
        f"{summary['eh_simultaneous_kw']} kW at once | "
        f"BOM P1=${summary['bom_phase1_usd']} P2=${summary['bom_phase2_usd']}"
    )


if __name__ == "__main__":
    main()
