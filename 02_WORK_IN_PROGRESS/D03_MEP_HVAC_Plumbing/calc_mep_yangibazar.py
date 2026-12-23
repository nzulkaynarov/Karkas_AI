"""Deterministic heating (UFH + radiators), DHW, cold water, and sewer calculation for KRK-001.

Rooms, loops of the heated floor, radiators and fixtures come from the section's table
(`vk_points.csv`) and the plan of the house through `services/plumbing.py`, the same count
the plumber's sheets are drawn from; the lists below are what was assumed before the table
and stay for a checkout that has none.

Phase 1 scope: Old House EH (пом. 1–8, 104.97 m² net, 28 kW gas boiler in пом. 6).
Phase 2 reserve: Insulated heat-trace sleeve PEX 2x25 + cold water PND Ø32 toward Sauna/Pool (SB).

Outputs:
  1. 02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/mep_summary.json
  2. 02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/04_BOM_Spec.xlsx
  3. 03_DELIVERABLES/PKG_02_MEP_HVAC/04_BOM_Spec.xlsx
"""

from __future__ import annotations

import json
import math
import shutil
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from karkas_ai.services import base_plan, plumbing, section_files

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WIP_D03 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D03_MEP_HVAC_Plumbing"
DELIV_PKG02 = REPO_ROOT / "03_DELIVERABLES" / "PKG_02_MEP_HVAC"

DESIGN_T_OUT_C = -14.0  # [ASSUMPTION: ШНК 2.01.01 Tashkent region winter design temp]
UFH_DELTA_T_K = 7.0
UFH_SUPPLY_C = 38.0
UFH_RETURN_C = 31.0
RAD_SUPPLY_C = 65.0
RAD_RETURN_C = 50.0
CEILING_HEIGHT_M = 2.7


@dataclass(frozen=True)
class RoomHeating:
    room_num: int
    room_name: str
    area_m2: float
    t_in_c: float
    heat_loss_w: float
    ufh_power_w: float
    aux_type: str
    aux_power_w: float
    note: str = ""


@dataclass(frozen=True)
class UfhLoop:
    loop_id: str
    room_num: int
    zone: str
    pipe: str
    pitch_mm: str
    area_m2: float
    length_m: float
    power_w: float
    note: str = ""

    @property
    def flow_l_min(self) -> float:
        # Q = 1.163 * m_kg_h * dT  ->  l/min = Q / (1.163 * dT * 60)
        return round(self.power_w / (1.163 * UFH_DELTA_T_K * 60.0), 2)

    @property
    def pressure_drop_pa(self) -> int:
        # Approximate Darcy-Weisbach drop for PE-Xa 16x2.0 (ID 12 mm) in water at ~35°C
        id_m = 0.012
        area_m2 = math.pi * (id_m / 2.0) ** 2
        v_ms = (self.flow_l_min / 60000.0) / area_m2
        # Linear friction (approx lambda=0.032) + 25% minor bend losses
        dp_pa = 1.25 * 0.032 * (self.length_m / id_m) * 994.0 * (v_ms**2) / 2.0
        return int(round(max(2200.0, dp_pa)))


@dataclass(frozen=True)
class RadiatorUnit:
    rad_id: str
    room_num: int
    location: str
    kind: str
    power_w: int
    connection: str
    note: str = ""


@dataclass(frozen=True)
class WaterSewerPoint:
    point_id: str
    room_num: int
    fixture: str
    cold_pipe: str
    hot_pipe: str
    drain_mm: int
    recirc: bool
    note: str = ""


ROOMS_HEATING: list[RoomHeating] = [
    RoomHeating(
        1, "Детская", 18.39, 22.0, 2080, 1280, "Радиатор Р-1", 1200, "Окно О1 (низ 500 мм)"
    ),
    RoomHeating(2, "Ванная", 5.38, 24.0, 640, 480, "ПС-1", 500, "ГВС с рециркуляцией"),
    RoomHeating(
        3, "Мастер-спальня", 14.37, 22.0, 1720, 920, "Радиатор Р-2", 1200, "Окно О4 (низ 500 мм)"
    ),
    RoomHeating(4, "Холл", 2.50, 22.0, 160, 160, "Транзит ТП", 0, "Транзитные линии ТП-1..4"),
    RoomHeating(
        5,
        "Гостиная-столовая",
        40.49,
        22.0,
        3860,
        2520,
        "Радиаторы Р-3, Р-4",
        2400,
        "О2 + витраж/вход Д1",
    ),
    RoomHeating(
        6,
        "Котельная 28 кВт [Нужна подпись инженера]",
        5.41,
        18.0,
        480,
        0,
        "Обвязка котла / БКН",
        480,
        "Без петли ТП под оборудованием",
    ),
    RoomHeating(
        7,
        "Душевая и стирка",
        4.54,
        24.0,
        540,
        420,
        "ПС-2",
        500,
        "Коллекторный шкаф ШК-1",
    ),
    RoomHeating(
        8,
        "Кухня",
        13.89,
        22.0,
        1680,
        900,
        "Радиатор Р-5",
        1000,
        "[ASSUMPTION: сверить подоконник О8/О9]",
    ),
]

UFH_LOOPS: list[UfhLoop] = [
    UfhLoop("ТП-1", 1, "пом. 1 Детская (юг, у О1)", "PE-Xa/EVOH 16×2.0", "150/200", 9.2, 64, 660),
    UfhLoop("ТП-2", 1, "пом. 1 Детская (север)", "PE-Xa/EVOH 16×2.0", "150/200", 9.2, 62, 620),
    UfhLoop("ТП-3", 2, "пом. 2 Ванная (мокрая зона)", "PE-Xa/EVOH 16×2.0", "150", 5.4, 38, 480),
    UfhLoop("ТП-4", 3, "пом. 3 Мастер-спальня", "PE-Xa/EVOH 16×2.0", "150/200", 14.4, 78, 920),
    UfhLoop("ТП-5", 5, "пом. 5 Гостиная (юг, у О2)", "PE-Xa/EVOH 16×2.0", "150/200", 13.5, 76, 860),
    UfhLoop("ТП-6", 5, "пом. 5 Гостиная (центр)", "PE-Xa/EVOH 16×2.0", "200", 13.5, 74, 800),
    UfhLoop(
        "ТП-7", 5, "пом. 5 Гостиная (север, у Д1)", "PE-Xa/EVOH 16×2.0", "150/200", 13.5, 78, 860
    ),
    UfhLoop("ТП-8", 7, "пом. 7 Душевая / стирка", "PE-Xa/EVOH 16×2.0", "150", 4.5, 34, 420),
    UfhLoop(
        "ТП-9",
        8,
        "пом. 8 Кухня (отступ 600 мм)",
        "PE-Xa/EVOH 16×2.0",
        "150/200",
        10.2,
        72,
        900,
        "Не укладывать под шкафами гарнитура",
    ),
]

RADIATORS: list[RadiatorUnit] = [
    RadiatorUnit("Р-1", 1, "под окном О1", "Стальной панельный Т22 300×1200", 1200, "Нижнее"),
    RadiatorUnit("Р-2", 3, "под окном О4", "Стальной панельный Т22 300×1200", 1200, "Нижнее"),
    RadiatorUnit("Р-3", 5, "под окном О2", "Стальной панельный Т22 300×1400", 1400, "Нижнее"),
    RadiatorUnit("Р-4", 5, "простенок у О5/Д1", "Стальной панельный Т22 300×1000", 1000, "Нижнее"),
    RadiatorUnit(
        "Р-5",
        8,
        "под окном О8",
        "Стальной панельный Т22 500×800",
        1000,
        "Нижнее",
        "[ASSUMPTION: сверить низ О8]",
    ),
    RadiatorUnit(
        "ПС-1", 2, "пом. 2 Ванная", "Полотенцесушитель водяной 500×800", 500, "ГВС рецирк."
    ),
    RadiatorUnit(
        "ПС-2", 7, "пом. 7 Душевая", "Полотенцесушитель водяной 500×800", 500, "ГВС рецирк."
    ),
]

# iPhone LiDAR RoomPlan survey (2026-12-19): net room areas replace SketchUp-era values.
# Heat loss, UFH power, loop area and pipe length are scaled in proportion to the area ratio.
LIDAR_ROOM_AREAS_M2: dict[int, float] = {
    1: 17.89,
    2: 5.17,
    3: 14.28,
    4: 2.50,
    5: 41.85,
    6: 4.47,
    7: 5.01,
    8: 13.32,
}


def _round10(value: float) -> float:
    return float(int(round(value / 10.0)) * 10)


def _apply_lidar_areas() -> None:
    old_area = {r.room_num: r.area_m2 for r in ROOMS_HEATING}
    ratio = {n: LIDAR_ROOM_AREAS_M2[n] / old_area[n] for n in old_area}
    ROOMS_HEATING[:] = [
        replace(
            r,
            area_m2=LIDAR_ROOM_AREAS_M2[r.room_num],
            heat_loss_w=_round10(r.heat_loss_w * ratio[r.room_num]),
            ufh_power_w=_round10(r.ufh_power_w * ratio[r.room_num]),
            note=(r.note + " · площадь по LiDAR 2026-12-19").strip(" ·"),
        )
        for r in ROOMS_HEATING
    ]
    UFH_LOOPS[:] = [
        replace(
            lp,
            area_m2=round(lp.area_m2 * ratio[lp.room_num], 1),
            length_m=round(lp.length_m * ratio[lp.room_num]),
            power_w=_round10(lp.power_w * ratio[lp.room_num]),
        )
        for lp in UFH_LOOPS
    ]


_apply_lidar_areas()


WATER_SEWER_POINTS: list[WaterSewerPoint] = [
    WaterSewerPoint("ВК-01", 2, "Ванна / смеситель с душем", "PEX Ø16", "PEX Ø16", 50, True),
    WaterSewerPoint("ВК-02", 2, "Раковина с тумбой (пом. 2)", "PEX Ø16", "PEX Ø16", 40, False),
    WaterSewerPoint("ВК-03", 2, "Инсталляция / унитаз (пом. 2)", "PEX Ø16", "—", 110, False),
    WaterSewerPoint("ВК-04", 2, "Гигиенический душ", "PEX Ø16", "PEX Ø16", 0, False),
    WaterSewerPoint(
        "ВК-05", 6, "Ввод ХВС в дом (фильтр, редуктор, счётчик)", "ПНД Ø32", "—", 0, False
    ),
    WaterSewerPoint(
        "ВК-06", 6, "Подпитка котла 28 кВт + БКН", "PPR Ø20", "PPR Ø25", 50, True, "Сбросной трап"
    ),
    WaterSewerPoint(
        "ВК-07", 7, "Душевая в пол (трап сухой затвор)", "PEX Ø16", "PEX Ø16", 50, True
    ),
    WaterSewerPoint("ВК-08", 7, "Унитаз (пом. 7)", "PEX Ø16", "—", 110, False),
    WaterSewerPoint("ВК-09", 7, "Раковина (пом. 7)", "PEX Ø16", "PEX Ø16", 40, False),
    WaterSewerPoint("ВК-10", 7, "Стиральная машина (пом. 7)", "PEX Ø16", "—", 40, False),
    WaterSewerPoint("ВК-11", 8, "Мойка кухни + осмос", "PEX Ø16", "PEX Ø16", 50, True),
    WaterSewerPoint("ВК-12", 8, "Посудомоечная машина", "PEX Ø16", "—", 40, False),
    WaterSewerPoint("ВК-13", 0, "Уличный морозостойкий кран (Веранда)", "PEX Ø20", "—", 0, False),
    WaterSewerPoint(
        "ВК-14", 0, "Выпуск канализации К1 к септику (юг)", "—", "—", 110, False, "Уклон i=0.02"
    ),
]

# Format: (sku, name, brand, stage, unit, qty, est_price_usd, note)
BOM_ITEMS: list[tuple[str, str, str, str, str, float, float, str]] = [
    # --- ОЧЕРЕДЬ 1 (Старый дом EH: котельная 28 кВт, ТП, радиаторы, ХВС/ГВС, К1) ---
    (
        "BLR-GAS-28",
        "Котёл газовый конденсационный одноконтурный 28 кВт + коаксиальный дымоход",
        "Baxi / Vaillant / Navien",
        "Очередь 1 (EH)",
        "компл",
        1,
        1350.0,
        "пом. 6 [Нужна подпись инженера: пуск газовой службой]",
    ),
    (
        "DHW-BKN-150",
        "Бойлер косвенного нагрева 150 л (нерж. змеевик) + группа безопасности",
        "Drazice / Hajdu",
        "Очередь 1 (EH)",
        "компл",
        1,
        620.0,
        "Приоритет ГВС от котла 28 кВт",
    ),
    (
        "HYD-SEP-GRP",
        "Гидрострелка + коллектор котельной на 3 контура (Радиаторы, ТП, Резерв SB)",
        "Meibes / Barberi / Valtec",
        "Очередь 1 (EH)",
        "компл",
        1,
        410.0,
        "Запас тепловой мощности под Оч.2",
    ),
    (
        "PUMP-MIX-SET",
        "Насосно-смесительная группа ТП (38/31 °C) + насосы (Рад., БКН, Рецирк.)",
        "Grundfos / Wilo / Valtec",
        "Очередь 1 (EH)",
        "компл",
        1,
        590.0,
        "Питание от ИБП 1.5 кВА (линия котла)",
    ),
    (
        "EXP-TANK-KIT",
        "Расширительные баки (отопление 24 л + ГВС 18 л) + арматура/краны/фильтры",
        "Reflex / Flamco / Valtec",
        "Очередь 1 (EH)",
        "компл",
        1,
        245.0,
        "Обязательная группа безопасности 3 бар",
    ),
    (
        "UFH-MAN-9",
        "Коллектор ТП на 9 выходов с расходомерами + шкаф ШК-1 встраиваемый",
        "Valtec / Uponor / Stout",
        "Очередь 1 (EH)",
        "компл",
        1,
        295.0,
        "Стена П1 (пом. 7 Душевая)",
    ),
    (
        "UFH-PEXA-16",
        "Труба тёплого пола PE-Xa/EVOH 16×2.0 мм (9 петель + запас 10%)",
        "Rehau / Uponor / Stout",
        "Очередь 1 (EH)",
        "м",
        640,
        1.05,
        "Опрессовка 6 бар ДО заливки стяжки",
    ),
    (
        "UFH-INSUL-XPS",
        "Плита ЭППС 50 мм + отражающая плёнка + демпферная лента + якорные скобы",
        "ТехноНИКОЛЬ / Пеноплэкс",
        "Очередь 1 (EH)",
        "м²",
        102,
        4.6,
        "Пирог пола EH (клинец→стяжка→ЭППС→ТП→стяжка)",
    ),
    (
        "RAD-T22-SET",
        "Стальные панельные радиаторы Тип 22 (Р-1..Р-5) с термоголовками",
        "Kermi / Purmo / Buderus",
        "Очередь 1 (EH)",
        "шт",
        5,
        118.0,
        "Уточнить высоту Р-5 под окном О8",
    ),
    (
        "TWL-SS-800",
        "Полотенцесушители водяные нерж. 500×800 мм (ПС-1, ПС-2)",
        "Сунержа / Terminus",
        "Очередь 1 (EH)",
        "шт",
        2,
        145.0,
        "пом. 2 Ванная и пом. 7 Душевая",
    ),
    (
        "PIPE-RAD-PEX",
        "Трубы магистральные радиаторов/ХВС/ГВС (PEX Ø16–25 + теплоизоляция)",
        "Rehau / Stout / PPR",
        "Очередь 1 (EH)",
        "компл",
        1,
        540.0,
        "Разводка 14 точек ВК + 5 радиаторов",
    ),
    (
        "WTR-INLET-KIT",
        "Узел ввода ХВС (счётчик, грязевик, фильтр 10BB, редуктор 3 бар, ПНД Ø32)",
        "Honeywell / Valtec",
        "Очередь 1 (EH)",
        "компл",
        1,
        215.0,
        "Глубина ввода ХВС >= 1.0 м",
    ),
    (
        "SEW-PP-110",
        "Канализация внутренняя бесшумная/PP Ø110/50/40 + трапы + выпуск наружный Ø110",
        "Ostendorf / Политек",
        "Очередь 1 (EH)",
        "компл",
        1,
        360.0,
        "Уклон i=0.02 (Ø110) / i=0.03 (Ø50)",
    ),
    (
        "VENT-BOIL-150",
        "Естественная вытяжка котельной пом. 6 Ø150 + приточная решётка [Нужна подпись инженера]",
        "Нерж. / оцинковка",
        "Очередь 1 (EH)",
        "компл",
        1,
        195.0,
        "3-кратный воздухообмен + требование газа",
    ),
    # --- ОЧЕРЕДЬ 2 (Закладные сейчас под Сауну/Бассейн SB) ---
    (
        "SLV-SB-THERM",
        "Закладная гильза теплотрассы Ø110 + утеплённая трасса PEX 2×25 мм (до SB)",
        "Uponor / Флексален",
        "Очередь 2 (План SB)",
        "м",
        28,
        18.5,
        "Уложить гильзу до заливки отмостки EH",
    ),
    (
        "SLV-SB-WATER",
        "Закладная гильза и труба ПНД Ø32 (ХВС на Сауну/Бассейн/Барбекю)",
        "ПНД SDR11",
        "Очередь 2 (План SB)",
        "м",
        30,
        2.8,
        "Трасса в траншее ниже промерзания",
    ),
]


TABLE = WIP_D03 / "vk_points.csv"


def read_section() -> plumbing.Plumbing | None:
    """The section counted from its table; none where the table or the plan is not there."""
    if not TABLE.is_file() or not (REPO_ROOT / base_plan.PLAN).is_file():
        return None
    rows = section_files.parse_csv(TABLE.read_text(encoding="utf-8"))
    return plumbing.of_table(base_plan.load(REPO_ROOT), rows)


def _apply_table(p: plumbing.Plumbing) -> None:
    """Rooms, loops, radiators, fixtures and the quantities of the list: from the table."""
    number = {str(r["name"]): int(r["number"]) for r in p.plan["rooms"]}
    area = {str(r["name"]): float(r["area_m2"]) for r in p.plan["rooms"]}
    warm = {r.room_num: r.t_in_c for r in ROOMS_HEATING}
    ROOMS_HEATING[:] = [
        RoomHeating(
            number[h.room], h.room, area[h.room], warm.get(number[h.room], 22.0),
            h.loss_w, h.floor_w, "Радиаторы" if h.radiators_w else "—", h.radiators_w,
        )
        for h in plumbing.heat(p)
    ]  # fmt: skip
    laid = plumbing.loops(p)
    UFH_LOOPS[:] = [
        UfhLoop(
            x.name, number[x.room], x.room, "PE-Xa/EVOH 16×2.0", str(x.pitch_mm),
            x.area_m2, x.length_m, x.power_w,
        )
        for x in laid
    ]  # fmt: skip
    radiators, rails = p.of("radiator"), p.of("towel_rail")
    per_m = float(p.item(radiators[0]).get("w_per_m", 1000)) if radiators else 0.0
    RADIATORS[:] = [
        RadiatorUnit(
            f"Р-{i}", number.get(r.room, 0), f"№ {r.number}: {r.place}, {r.along} от угла",
            f"{p.name(r)} {r.length} мм", round(r.length / 1000 * per_m), "Нижнее",
        )
        for i, r in enumerate(radiators, 1)
    ] + [
        RadiatorUnit(
            f"ПС-{i}", number.get(r.room, 0), f"№ {r.number}: {r.place}, {r.along} от угла",
            f"{p.name(r)} {r.note}".strip(), 500, "ГВС рецирк.",
        )
        for i, r in enumerate(rails, 1)
    ]  # fmt: skip
    ends: dict[int, dict[str, int]] = {}
    for o in plumbing.outlets(p):
        ends.setdefault(o.number, {})[o.what] = o.d
    WATER_SEWER_POINTS[:] = [
        WaterSewerPoint(
            f"ВК-{r.number:02d}", number.get(r.room, 0), p.name(r),
            f"PEX Ø{ends[r.number]['cold']}" if "cold" in ends[r.number] else "—",
            f"PEX Ø{ends[r.number]['hot']}" if "hot" in ends[r.number] else "—",
            ends[r.number].get("drain", 0), "hot" in ends[r.number], r.note,
        )
        for r in p.rows
        if {"cold", "hot", "drain"} & set(ends.get(r.number, {}))
    ]  # fmt: skip
    pipes: dict[int, float] = {}
    for run in plumbing.runs(p):
        pipes[run.d] = pipes.get(run.d, 0) + run.length_m
    drains: dict[int, float] = {}
    for stretch in plumbing.sewer(p):
        drains[stretch.d] = drains.get(stretch.d, 0) + stretch.length_m
    floor_m = math.ceil(sum(x.length_m for x in laid) * 1.1)
    heated = round(sum(area[room] for room in {x.room for x in laid}))
    change: dict[str, dict[int, object]] = {  # position in a line of the list → its new value
        "UFH-MAN-9": {
            1: f"Коллектор ТП на {len(laid)} выходов с расходомерами + шкаф встраиваемый",
            7: "Место — по таблице приборов",
        },
        "UFH-PEXA-16": {
            1: f"Труба тёплого пола PE-Xa/EVOH 16×2.0 мм ({len(laid)} контуров + запас 10%)",
            5: floor_m,
        },
        "UFH-INSUL-XPS": {5: heated},
        "RAD-T22-SET": {
            1: "Стальные панельные радиаторы Тип 22 с термоголовками",
            5: len(radiators),
            7: "Длины — по таблице приборов",
        },
        "TWL-SS-800": {
            1: "Полотенцесушители водяные нерж. 500×800 мм",
            5: len(rails),
            7: "По таблице приборов",
        },
        "PIPE-RAD-PEX": {
            7: ", ".join(f"Ø{d} — {math.ceil(m)} м" for d, m in sorted(pipes.items()))
            + " по таблице приборов",
        },
        "SEW-PP-110": {
            7: ", ".join(f"Ø{d} — {math.ceil(m)} м" for d, m in sorted(drains.items()))
            + "; уклон 20 мм на метр для Ø110, 30 для Ø50",
        },
    }
    for i, item in enumerate(BOM_ITEMS):
        new = list(item)
        for at, value in change.get(item[0], {}).items():
            new[at] = value
        BOM_ITEMS[i] = tuple(new)  # type: ignore[assignment]


SECTION = read_section()
if SECTION is not None:
    _apply_table(SECTION)


def _load_mep_overrides() -> dict[str, object]:
    ov_path = WIP_D03 / "mep_overrides.json"
    if not ov_path.is_file():
        return {}
    try:
        data = json.loads(ov_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def compute_summary() -> dict[str, object]:
    overrides = _load_mep_overrides()
    boiler_kw = float(overrides.get("boiler_kw", 28.0))
    bkn_liters = int(overrides.get("bkn_liters", 150))

    bom_items = list(BOM_ITEMS)
    if "boiler_kw" in overrides:
        for i, item in enumerate(bom_items):
            if item[0] == "BLR-GAS-28":
                bom_items[i] = (
                    item[0],
                    f"Котёл газовый конденсационный одноконтурный {boiler_kw:g} кВт + дымоход",
                    *item[2:],
                )
    if "bkn_liters" in overrides:
        for i, item in enumerate(bom_items):
            if item[0] == "DHW-BKN-150":
                bom_items[i] = (
                    item[0],
                    f"Бойлер косвенного нагрева {bkn_liters} л (нерж. змеевик) + группа безоп.",
                    *item[2:],
                )

    rooms = list(ROOMS_HEATING)
    if "boiler_kw" in overrides:
        rooms[5] = replace(
            rooms[5], room_name=f"Котельная {boiler_kw:g} кВт [Нужна подпись инженера]"
        )

    total_area_m2 = round(sum(r.area_m2 for r in rooms), 2)
    total_heat_loss_w = sum(r.heat_loss_w for r in rooms)
    total_ufh_w = sum(lp.power_w for lp in UFH_LOOPS)
    total_ufh_m = sum(lp.length_m for lp in UFH_LOOPS)
    total_flow_l_min = round(sum(lp.flow_l_min for lp in UFH_LOOPS), 2)
    max_dp_pa = max(lp.pressure_drop_pa for lp in UFH_LOOPS)
    total_rad_w = sum(rd.power_w for rd in RADIATORS)
    reserve_kw = round(max(0.0, boiler_kw - (total_heat_loss_w / 1000.0) - 3.3), 2)

    bom_p1 = round(sum(q * p for _, _, _, st, _, q, p, _ in bom_items if "Очередь 1" in st), 2)
    bom_p2 = round(sum(q * p for _, _, _, st, _, q, p, _ in bom_items if "Очередь 2" in st), 2)

    return {
        "object_name": "Дом мечты в Янгибазаре (KRK-001)",
        "design_t_out_c": DESIGN_T_OUT_C,
        "ufh_supply_return_c": f"{UFH_SUPPLY_C:.0f}/{UFH_RETURN_C:.0f}",
        "rad_supply_return_c": f"{RAD_SUPPLY_C:.0f}/{RAD_RETURN_C:.0f}",
        "boiler_kw": boiler_kw,
        "bkn_liters": bkn_liters,
        "total_area_m2": total_area_m2,
        "total_heat_loss_kw": round(total_heat_loss_w / 1000.0, 2),
        "total_ufh_kw": round(total_ufh_w / 1000.0, 2),
        "total_ufh_loops": len(UFH_LOOPS),
        "total_ufh_pipe_m": total_ufh_m,
        "total_ufh_flow_l_min": total_flow_l_min,
        "max_loop_dp_pa": max_dp_pa,
        "total_radiators_kw": round(total_rad_w / 1000.0, 2),
        "sb_thermal_reserve_kw": reserve_kw,
        "water_sewer_points_count": len(WATER_SEWER_POINTS),
        "bom_phase1_usd": bom_p1,
        "bom_phase2_usd": bom_p2,
        "bom_estimated_usd": round(bom_p1 + bom_p2, 2),
        "rooms": [asdict(r) for r in rooms],
        "ufh_loops": [
            {
                **asdict(lp),
                "flow_l_min": lp.flow_l_min,
                "pressure_drop_pa": lp.pressure_drop_pa,
            }
            for lp in UFH_LOOPS
        ],
        "radiators": [asdict(rd) for rd in RADIATORS],
        "water_sewer_points": [asdict(pt) for pt in WATER_SEWER_POINTS],
        "from_table": SECTION is not None,
        "remarks": plumbing.remarks(SECTION) if SECTION is not None else [],
        "_bom_items": bom_items,
    }


def _style_header(ws: openpyxl.worksheet.worksheet.Worksheet, row_idx: int, col_count: int) -> None:
    fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    font = Font(name="DejaVu Sans", size=10, bold=True, color="FFFFFF")
    for col in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def write_bom_xlsx(summary: dict[str, object], target_path: Path) -> None:
    """Create 3-sheet MEP BOM XLSX with live SUM, SUMIF, and row multiplication formulas."""
    bom_items: list[tuple[str, str, str, str, str, float, float, str]] = summary["_bom_items"]  # type: ignore[assignment]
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
    ]
    ws_bom.append(headers_bom)
    _style_header(ws_bom, 1, len(headers_bom))

    for idx, (sku, name, brand, stage, unit, qty, price, note) in enumerate(bom_items, start=2):
        ws_bom.append([sku, name, brand, stage, unit, qty, price, f"=F{idx}*G{idx}", note])
        ws_bom.cell(row=idx, column=7).number_format = "#,##0.00"
        ws_bom.cell(row=idx, column=8).number_format = "#,##0.00"

    last_item_row = len(bom_items) + 1
    p1_row = last_item_row + 1
    p2_row = last_item_row + 2
    tot_row = last_item_row + 3

    ws_bom.append(
        [
            "",
            "ИТОГО ОЧЕРЕДЬ 1 (Котельная EH, ТП, радиаторы, ХВС/ГВС/К1 — СЕЙЧАС)",
            "",
            "",
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 1*",F2:F{last_item_row})',
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 1*",H2:H{last_item_row})',
            "Активная стройка EH",
        ]
    )
    ws_bom.append(
        [
            "",
            "ИТОГО ОЧЕРЕДЬ 2 (Закладная теплотрасса и ХВС к Сауне/Бассейну SB)",
            "",
            "",
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 2*",F2:F{last_item_row})',
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 2*",H2:H{last_item_row})',
            "Закладные до отмостки",
        ]
    )
    ws_bom.append(
        [
            "",
            "ОБЩИЙ ИТОГ ОВ / ВК (Очередь 1 + Очередь 2)",
            "",
            "",
            "",
            f"=SUM(F2:F{last_item_row})",
            "",
            f"=SUM(H2:H{last_item_row})",
            "Цены [ASSUMPTION] — уточняются по запросу цены",
        ]
    )
    for r in (p1_row, p2_row, tot_row):
        for col in range(1, len(headers_bom) + 1):
            ws_bom.cell(row=r, column=col).font = Font(bold=True)
        ws_bom.cell(row=r, column=8).number_format = "#,##0.00"

    # Sheet 2: Heating & UFH Hydraulic Schedule
    ws_heat = wb.create_sheet("02_Heating_UFH_Schedule")
    headers_heat = [
        "Петля",
        "Пом.",
        "Зона раскладки",
        "Труба",
        "Шаг, мм",
        "Площадь, м²",
        "Длина, м",
        "Мощность, Вт",
        "Расход, л/мин",
        "Потери напора, Па",
        "Примечание",
    ]
    ws_heat.append(headers_heat)
    _style_header(ws_heat, 1, len(headers_heat))
    for lp in UFH_LOOPS:
        ws_heat.append(
            [
                lp.loop_id,
                f"пом. {lp.room_num}",
                lp.zone,
                lp.pipe,
                lp.pitch_mm,
                lp.area_m2,
                lp.length_m,
                lp.power_w,
                lp.flow_l_min,
                lp.pressure_drop_pa,
                lp.note,
            ]
        )
    heat_tot = len(UFH_LOOPS) + 2
    ws_heat.append(
        [
            "",
            "",
            "ИТОГО 9 петель ТП (ШК-1)",
            "",
            "",
            f"=SUM(F2:F{heat_tot - 1})",
            f"=SUM(G2:G{heat_tot - 1})",
            f"=SUM(H2:H{heat_tot - 1})",
            f"=SUM(I2:I{heat_tot - 1})",
            "",
            "Опрессовка 6 бар до стяжки",
        ]
    )
    for col in range(1, len(headers_heat) + 1):
        ws_heat.cell(row=heat_tot, column=col).font = Font(bold=True)

    # Sheet 3: Water & Sewer Fixture Schedule
    ws_ws = wb.create_sheet("03_Water_Sewer_Points")
    headers_ws = [
        "Точка",
        "Пом.",
        "Сантехприбор / Узел",
        "ХВС",
        "ГВС",
        "Слив Ø, мм",
        "Рецирк. ГВС",
        "Количество (Qty)",
        "Примечание",
    ]
    ws_ws.append(headers_ws)
    _style_header(ws_ws, 1, len(headers_ws))
    for pt in WATER_SEWER_POINTS:
        ws_ws.append(
            [
                pt.point_id,
                f"пом. {pt.room_num}" if pt.room_num else "Участок",
                pt.fixture,
                pt.cold_pipe,
                pt.hot_pipe,
                pt.drain_mm,
                "Да" if pt.recirc else "Нет",
                1,
                pt.note,
            ]
        )
    ws_tot = len(WATER_SEWER_POINTS) + 2
    ws_ws.append(
        [
            "",
            "",
            "ИТОГО точек водоснабжения / канализации",
            "",
            "",
            "",
            "",
            f"=SUM(H2:H{ws_tot - 1})",
            "",
        ]
    )
    for col in range(1, len(headers_ws) + 1):
        ws_ws.cell(row=ws_tot, column=col).font = Font(bold=True)

    for ws in (ws_bom, ws_heat, ws_ws):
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


def main() -> None:
    WIP_D03.mkdir(parents=True, exist_ok=True)
    DELIV_PKG02.mkdir(parents=True, exist_ok=True)

    summary = compute_summary()
    wip_bom = WIP_D03 / "04_BOM_Spec.xlsx"
    write_bom_xlsx(summary, wip_bom)
    shutil.copy2(wip_bom, DELIV_PKG02 / "04_BOM_Spec.xlsx")

    public_summary = {k: v for k, v in summary.items() if not k.startswith("_")}
    summary_path = WIP_D03 / "mep_summary.json"
    summary_path.write_text(
        json.dumps(public_summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(
        f"[MEP CALC OK] Boiler={summary['boiler_kw']}kW BKN={summary['bkn_liters']}L | "
        f"EH loss={summary['total_heat_loss_kw']}kW | UFH={summary['total_ufh_loops']} loops "
        f"({summary['total_ufh_pipe_m']}m, {summary['total_ufh_flow_l_min']} l/min) | "
        f"BOM P1=${summary['bom_phase1_usd']} P2=${summary['bom_phase2_usd']}"
    )


if __name__ == "__main__":
    main()
