"""Reproducible electrical load, phase balance, cable sizing, and phased BOM generator for KRK-001.

Phasing (verified against 00_MASTER_CONTEXT/inputs_measurements/facts/brief.md):
  - Phase 1 (Active construction now): Existing House EH (пом. 1..8, 13.0 x 10.3 m)
    + Boiler Room 28 kW + Veranda 27.3 m2 + Main VRU + PND sleeves for Phase 2.
  - Phase 2 (Future conceptual stage): New House NH (Кухня-гостиная 39.9 m2, Tech 4.3 m2,
    Heat Pump, Solar 3 kWp) + Sauna/Pool/BBQ SB.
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

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WIP_D02 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation"
DELIV_PKG01 = REPO_ROOT / "03_DELIVERABLES" / "PKG_01_Electrical"


@dataclass(frozen=True)
class Circuit:
    cid: str
    stage: str  # "Очередь 1 (EH)" | "Очередь 2 (План)"
    panel: str
    zone: str
    name: str
    phase: str  # "L1", "L2", "L3", "3F", "2F(L1+L3)"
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


CIRCUITS: list[Circuit] = [
    # --- ОЧЕРЕДЬ 1: ЩР-2 + ВРУ (Старый дом EH, пом. 1..8 + Веранда 27.3 м²) ---
    Circuit(
        "2.01",
        "Очередь 1 (EH)",
        "ВРУ + ЩР-2 (EH, строит.)",
        "пом. 6 Котельная 4.47 м²",
        "Газовый котёл 28 кВт + насосы + БКН 150 л (через ИБП 1.5 кВА)",
        "L1",
        900,
        0.90,
        0.92,
        "B10A 1P",
        "Дифавтомат B10 30мА (Тип A)",
        "ВВГнг(А)-LS 3×1.5",
        10,
        red_zone=True,
        note="ВРУ вынесен в пом. 5 (стена С6); приёмка котельной газовой службой [Нужна подпись инженера]",
    ),
    Circuit(
        "2.02",
        "Очередь 1 (EH)",
        "ВРУ + ЩР-2 (EH, строит.)",
        "пом. 6 Котельная 4.47 м²",
        "САКЗ: датчик CH4 + датчик CO + клапан-отсекатель газа",
        "L1",
        100,
        1.00,
        0.95,
        "B6A 1P",
        "Неотключаемая линия от ИБП",
        "ВВГнг(А)-LS 3×1.5",
        8,
        red_zone=True,
        note="Обязательная автоматика безопасности газа [Нужна подпись инженера]",
    ),
    Circuit(
        "2.03",
        "Очередь 1 (EH)",
        "ВРУ + ЩР-2 (EH, строит.)",
        "пом. 8 Кухня 13.32 м²",
        "Колонна духовой шкаф + СВЧ",
        "L2",
        3500,
        0.70,
        0.98,
        "C16A 1P",
        "Дифавтомат C16 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        16,
    ),
    Circuit(
        "2.04",
        "Очередь 1 (EH)",
        "ВРУ + ЩР-2 (EH, строит.)",
        "пом. 8 Кухня 13.32 м²",
        "Посудомоечная машина + холодильник + вытяжка + розетки фартука",
        "L3",
        3400,
        0.70,
        0.95,
        "2× C16A 1P",
        "УЗО 2P 40A 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        28,
        note="Привязки уточнить после замера окон О8/О9 (пакет «Общестрой»)",
    ),
    Circuit(
        "2.05",
        "Очередь 1 (EH)",
        "ВРУ + ЩР-2 (EH, строит.)",
        "пом. 7 Душевая + пом. 2 Ванная",
        "Стиральная машина (пом. 7) + розетки санузлов + полотенцесушители",
        "L1",
        2600,
        0.75,
        0.95,
        "2× C16A 1P",
        "УЗО 2P 25A 10мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        32,
        note="Мокрая зона — строго УЗО 10мА",
    ),
    Circuit(
        "2.06",
        "Очередь 1 (EH)",
        "ВРУ + ЩР-2 (EH, строит.)",
        "пом. 5 Гостиная-столовая 42 м²",
        "Розетки гостиной, столовой, прихожей (у Д1/Д2)",
        "L3",
        2400,
        0.60,
        0.95,
        "C16A 1P",
        "УЗО 2P 40A 30мА",
        "ВВГнг(А)-LS 3×2.5",
        38,
    ),
    Circuit(
        "2.07",
        "Очередь 1 (EH)",
        "ВРУ + ЩР-2 (EH, строит.)",
        "пом. 1 Детская + пом. 3 Спальня + пом. 4 Холл",
        "Розетки жилой зоны (2 шлейфа: Детская 17.89 м², Спальня 14.28 м²)",
        "L2",
        2400,
        0.60,
        0.95,
        "2× C16A 1P",
        "УЗО 2P 40A 30мА",
        "ВВГнг(А)-LS 3×2.5",
        48,
    ),
    Circuit(
        "2.08",
        "Очередь 1 (EH)",
        "ВРУ + ЩР-2 (EH, строит.)",
        "EH (пом. 1–8) + Веранда 27.3 м² + Въезд",
        "Освещение EH, веранды, привод ворот 2.8 м и видеодомофон",
        "L1",
        2000,
        0.65,
        0.95,
        "2× B10A + C10A",
        "УЗО 2P 25A 30мА",
        "ВВГнг(А)-LS 3×1.5 / ВБШвнг 3×2.5",
        95,
    ),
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


FEEDERS: list[dict[str, object]] = [
    {
        "id": "F-00",
        "stage": "Очередь 1 (EH)",
        "from": "Опора РЭС / ЩУЭ (граница въезда)",
        "to": "ВРУ + ЩР-2 (пом. 5 Старого дома, стена С6)",
        "cable": "ВБШвнг(А)-LS 5×10",
        "length_m": 25,
        "breaker": "Рубильник 63А 4P + C40A 4P [ASSUMPTION: ТУ 25кВт]",
    },
    {
        "id": "F-01",
        "stage": "Очередь 1 (гильза ПНД) -> Очередь 2",
        "from": "ВРУ (пом. 5 Старого дома)",
        "to": "ЩР-1 (Новый дом NH, тех. 4.3 м²)",
        "cable": "ПНД Ø50 сейчас / ВБШвнг(А)-LS 5×6.0 в Очередь 2",
        "length_m": 22,
        "breaker": "C32A 4P (резервное место во ВРУ)",
    },
    {
        "id": "F-02",
        "stage": "Очередь 1 (гильза ПНД) -> Очередь 2",
        "from": "ВРУ (пом. 5 Старого дома)",
        "to": "ЩР-3 (Хозблок сауны/бассейна SB)",
        "cable": "ПНД Ø50 сейчас / ВБШвнг(А)-LS 5×6.0 в Очередь 2",
        "length_m": 28,
        "breaker": "C32A 4P (резервное место во ВРУ)",
    },
]


# Format: (sku, name, brand, stage, unit, qty, est_price_usd, note)
BOM_ITEMS: list[tuple[str, str, str, str, str, float, float, str]] = [
    # --- ОЧЕРЕДЬ 1 (Закупка и монтаж сейчас: EH + ВРУ + Закладные гильзы) ---
    (
        "ENCL-VRU-54",
        "Щит общий ВРУ + ЩР-2 на 54 мод. (пом. 5, стена С6 вне котельной)",
        "ABB / Schneider / IEK",
        "Очередь 1 (EH + ВРУ)",
        "шт",
        1,
        135.0,
        "Главный щит участка + линии EH",
    ),
    (
        "PROT-IN-C40-4P",
        "Вводной рубильник 63А 4P + автомат C40A 4P 6кА + кросс-модуль",
        "IEC 60898",
        "Очередь 1 (EH + ВРУ)",
        "компл",
        1,
        82.0,
        "Ввод с запасом под Очередь 2",
    ),
    (
        "PROT-SPD-T12",
        "УЗИП Тип 1+2 3P+N (грозозащита ввода 40кА)",
        "OBO / Phoenix / IEK",
        "Очередь 1 (EH + ВРУ)",
        "шт",
        1,
        185.0,
        "Обязательно во ВРУ",
    ),
    (
        "PROT-REL-3F",
        "Реле контроля напряжения 63А (3 шт. на L1/L2/L3)",
        "ZUBR / Новатек",
        "Очередь 1 (EH + ВРУ)",
        "компл",
        3,
        38.0,
        "Защита котла и техники EH",
    ),
    (
        "PROT-EH-MCB",
        "Автоматы для EH: B10A (3 шт.), B6A (1 шт.), C16A (7 шт.), C10A (1 шт.)",
        "IEC 60898",
        "Очередь 1 (EH + ВРУ)",
        "шт",
        12,
        6.8,
        "Линии 2.01–2.08",
    ),
    (
        "PROT-EH-RCD",
        "УЗО 2P 40A 30мА (2 шт.) + УЗО 2P 25A 10мА (1 шт.) + Диф B10 30мА + Диф C16 30мА",
        "IEC 61008/61009",
        "Очередь 1 (EH + ВРУ)",
        "шт",
        5,
        42.0,
        "Дифзащита EH + мокрые зоны 10мА",
    ),
    (
        "UPS-BOILER-1500",
        "ИБП онлайн 1.5 кВА + АКБ 100 А·ч для котла 28 кВт и САКЗ (пом. 6)",
        "APC / Stark / Mustang",
        "Очередь 1 (EH + ВРУ)",
        "компл",
        1,
        340.0,
        "Резерв котельной >= 4 ч [Нужна подпись инженера]",
    ),
    (
        "EARTH-KIT-EH",
        "Комплект модульного заземления ВРУ (R <= 4 Ом) + ДСУП пом. 2/6/7",
        "Galmar / Zandz",
        "Очередь 1 (EH + ВРУ)",
        "компл",
        1,
        165.0,
        "Контур ВРУ + акт замера [Нужна подпись инженера]",
    ),
    (
        "CBL-VBSHV-5X10",
        "Кабель бронированный ВБШвнг(А)-LS 5×10 мм² (ЩУЭ -> ВРУ)",
        "ГОСТ 31996",
        "Очередь 1 (EH + ВРУ)",
        "м",
        30,
        11.5,
        "Траншея ввода 700 мм",
    ),
    (
        "CBL-EH-VVG3X25",
        "Кабель ВВГнг(А)-LS 3×2.5 мм² (розетки, кухня, санузлы EH)",
        "ГОСТ 31996",
        "Очередь 1 (EH + ВРУ)",
        "м",
        210,
        1.45,
        "Линии 2.03–2.07 с запасом 15%",
    ),
    (
        "CBL-EH-VVG3X15",
        "Кабель ВВГнг(А)-LS 3×1.5 мм² (свет EH, веранда, котёл, САКЗ)",
        "ГОСТ 31996",
        "Очередь 1 (EH + ВРУ)",
        "м",
        140,
        0.95,
        "Линии 2.01, 2.02, 2.08",
    ),
    (
        "CBL-EH-GATE",
        "Кабель ВБШвнг(А)-LS 3×2.5 мм² (ворота 2.8м и домофон от EH)",
        "ГОСТ 31996",
        "Очередь 1 (EH + ВРУ)",
        "м",
        35,
        2.4,
        "Вывод ко въезду",
    ),
    (
        "CONS-PND-SLEEVES",
        "Закладные гильзы ПНД Ø50 мм в плите/отмостке EH под Очередь 2 + лента",
        "ПНД тех.",
        "Очередь 1 (EH + ВРУ)",
        "м",
        65,
        1.6,
        "Трассы резерва к NH и SB до заливки отмостки",
    ),
    (
        "CONS-EH-MOUNT",
        "Гофра, подрозетники, шины N/PE, клеммы WAGO, маркировка для EH",
        "DKC / Schneider",
        "Очередь 1 (EH + ВРУ)",
        "компл",
        1,
        130.0,
        "Монтажный комплект EH",
    ),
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


def _phase_breakdown(circuits: list[Circuit]) -> tuple[dict[str, float], dict[str, float], float]:
    ph_inst = {"L1": 0.0, "L2": 0.0, "L3": 0.0}
    ph_des = {"L1": 0.0, "L2": 0.0, "L3": 0.0}
    for c in circuits:
        if c.phase == "3F":
            for ph in ("L1", "L2", "L3"):
                ph_inst[ph] += c.power_w / 3.0
                ph_des[ph] += c.design_power_w / 3.0
        elif c.phase in {"2F(L1+L2)", "2F(L1+L3)", "2F(L2+L3)"}:
            pair = (
                ("L1", "L3")
                if "L1+L3" in c.phase
                else ("L1", "L2")
                if "L1+L2" in c.phase
                else ("L2", "L3")
            )
            for ph in pair:
                ph_inst[ph] += c.power_w / 2.0
                ph_des[ph] += c.design_power_w / 2.0
        elif c.phase in ph_inst:
            ph_inst[c.phase] += c.power_w
            ph_des[c.phase] += c.design_power_w

    max_ph = max(ph_des.values()) if ph_des else 0.0
    min_ph = min(ph_des.values()) if ph_des else 0.0
    unbalance = round(((max_ph - min_ph) / max_ph) * 100.0, 1) if max_ph else 0.0
    return ph_inst, ph_des, unbalance


def compute_summary() -> dict[str, object]:
    """Compute Phase 1 (EH), Phase 2 (NH/SB), and site-wide electrical totals."""
    eh_circuits = [c for c in CIRCUITS if c.stage.startswith("Очередь 1")]
    eh_inst, eh_des, eh_unbalance = _phase_breakdown(eh_circuits)
    all_inst, all_des, all_unbalance = _phase_breakdown(CIRCUITS)

    eh_installed_kw = round(sum(c.power_w for c in eh_circuits) / 1000.0, 2)
    eh_design_kw = round(sum(c.design_power_w for c in eh_circuits) / 1000.0, 2)
    eh_simultaneous_kw = round(eh_design_kw * 0.78, 2)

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

    bom_p1 = round(sum(q * p for _, _, _, st, _, q, p, _ in BOM_ITEMS if "Очередь 1" in st), 2)
    bom_p2 = round(sum(q * p for _, _, _, st, _, q, p, _ in BOM_ITEMS if "Очередь 2" in st), 2)

    return {
        "object_name": "Дом мечты в Янгибазаре (KRK-001)",
        "total_circuits": len(CIRCUITS),
        "eh_circuits_count": len(eh_circuits),
        "eh_installed_kw": eh_installed_kw,
        "eh_design_kw": eh_design_kw,
        "eh_simultaneous_kw": eh_simultaneous_kw,
        "eh_phase_design_w": {k: round(v, 1) for k, v in eh_des.items()},
        "eh_unbalance_pct": eh_unbalance,
        "total_installed_kw": total_installed_kw,
        "sum_panel_design_kw": sum_panel_design_kw,
        "site_simultaneous_kw": site_simultaneous_kw,
        "solar_generation_kwp": 3.0,
        "recommended_grid_tu_kw": 25.0,
        "assumed_grid_tu_kw": 15.0,
        "phase_installed_w": {k: round(v, 1) for k, v in all_inst.items()},
        "phase_design_w": {k: round(v, 1) for k, v in all_des.items()},
        "phase_unbalance_pct": all_unbalance,
        "panel_totals": panel_totals,
        "circuits": [
            {
                **asdict(c),
                "design_power_w": c.design_power_w,
                "current_a": c.current_a,
            }
            for c in CIRCUITS
        ],
        "feeders": FEEDERS,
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


def write_bom_xlsx(target_path: Path) -> None:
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
    ]
    ws_bom.append(headers_bom)
    _style_header(ws_bom, 1, len(headers_bom))

    for idx, (sku, name, brand, stage, unit, qty, price, note) in enumerate(BOM_ITEMS, start=2):
        ws_bom.append([sku, name, brand, stage, unit, qty, price, f"=F{idx}*G{idx}", note])
        ws_bom.cell(row=idx, column=7).number_format = "#,##0.00"
        ws_bom.cell(row=idx, column=8).number_format = "#,##0.00"

    last_item_row = len(BOM_ITEMS) + 1
    p1_row = last_item_row + 1
    p2_row = last_item_row + 2
    tot_row = last_item_row + 3

    ws_bom.append(
        [
            "",
            "ИТОГО ОЧЕРЕДЬ 1 (Старый дом EH + ВРУ + Закладные ПНД — ЗАКУПКА СЕЙЧАС)",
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
            "ИТОГО ОЧЕРЕДЬ 2 (Новый дом NH + Сауна/Бассейн — ПЛАН)",
            "",
            "",
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 2*",F2:F{last_item_row})',
            "",
            f'=SUMIF(D2:D{last_item_row},"Очередь 2*",H2:H{last_item_row})',
            "Отложенная закупка",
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
    for r in (p1_row, p2_row, tot_row):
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
            "ИТОГО ПО УЧАСТКУ",
            "",
            "Сумма установленных и расчётных нагрузок",
            "3Ф 380В",
            f"=SUM(G2:G{loads_total - 1})",
            "",
            f"=SUM(I2:I{loads_total - 1})",
            "",
            "",
            "",
            "Сумма трасс:",
            f"=SUM(N2:N{loads_total - 1})",
            "С учётом Кс участка 0.72 — см. ТЗ",
        ]
    )
    for col in range(1, len(headers_loads) + 1):
        ws_loads.cell(row=loads_total, column=col).font = Font(bold=True)

    # Sheet 3: 03_Feeders
    ws_feed = wb.create_sheet("03_Feeders")
    headers_feed = ["ID", "Очередь", "Откуда", "Куда", "Кабель", "Длина (Length), м", "Защита"]
    ws_feed.append(headers_feed)
    _style_header(ws_feed, 1, len(headers_feed))
    for f in FEEDERS:
        ws_feed.append(
            [f["id"], f["stage"], f["from"], f["to"], f["cable"], f["length_m"], f["breaker"]]
        )
    feed_total = len(FEEDERS) + 2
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


def _apply_circuit_overrides() -> None:
    ov_path = WIP_D02 / "circuit_overrides.json"
    if not ov_path.is_file():
        return
    try:
        overrides = json.loads(ov_path.read_text(encoding="utf-8"))
    except ValueError:
        return
    if not isinstance(overrides, dict):
        return
    for idx, circuit in enumerate(CIRCUITS):
        patch = overrides.get(circuit.cid)
        if not isinstance(patch, dict):
            continue
        updates: dict[str, object] = {}
        if "power_w" in patch:
            updates["power_w"] = float(patch["power_w"])
        if "phase" in patch:
            updates["phase"] = str(patch["phase"])
        if "note" in patch:
            updates["note"] = str(patch["note"])
        if updates:
            CIRCUITS[idx] = replace(circuit, **updates)


def main() -> None:
    WIP_D02.mkdir(parents=True, exist_ok=True)
    DELIV_PKG01.mkdir(parents=True, exist_ok=True)

    _apply_circuit_overrides()
    summary = compute_summary()
    summary_path = WIP_D02 / "electrical_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    wip_bom = WIP_D02 / "04_BOM_Spec.xlsx"
    write_bom_xlsx(wip_bom)
    shutil.copy2(wip_bom, DELIV_PKG01 / "04_BOM_Spec.xlsx")

    print(
        f"[CALC OK] EH={summary['eh_circuits_count']} lines "
        f"({summary['eh_simultaneous_kw']}kW, unbalance={summary['eh_unbalance_pct']}%) | "
        f"Full={summary['total_circuits']} lines ({summary['site_simultaneous_kw']}kW, "
        f"unbalance={summary['phase_unbalance_pct']}%) | "
        f"BOM P1=${summary['bom_phase1_usd']} P2=${summary['bom_phase2_usd']}"
    )


if __name__ == "__main__":
    main()
