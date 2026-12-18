"""Reproducible electrical load, phase balance, cable sizing, and BOM generator for KRK-001.

Object: Yangibazar residential complex (New House 2F, Old House + Boiler Room,
Sauna + Pool 3.5x7m, BBQ Pavilion + Yard).
Outputs:
  - 02_WORK_IN_PROGRESS/D02_Electrical_Automation/electrical_summary.json
  - 02_WORK_IN_PROGRESS/D02_Electrical_Automation/04_BOM_Spec.xlsx
  - 03_DELIVERABLES/PKG_01_Electrical/04_BOM_Spec.xlsx
"""

from __future__ import annotations

import json
import math
import shutil
from dataclasses import asdict, dataclass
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
    panel: str
    zone: str
    name: str
    phase: str  # "L1", "L2", "L3", "3F", "2F(L1+L2)"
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
    # --- ЩР-1: Новый дом (2 этажа) ---
    Circuit(
        "1.01",
        "ЩР-1 (Новый дом)",
        "Техническая 4.3 м²",
        "Тепловой насос воздух-вода (наружный + внутренний блок)",
        "3F",
        5500,
        0.85,
        0.90,
        "C16A 3P",
        "УЗО 4P 40A 30мА (Тип A)",
        "ВВГнг(А)-LS 5×2.5",
        18,
        note="[ASSUMPTION: мощность ТН по паспорту уточнить]",
    ),
    Circuit(
        "1.02",
        "ЩР-1 (Новый дом)",
        "Техническая 4.3 м²",
        "Резервный ТЭН бака 200 л + насосы ТП + конвекторы",
        "L1",
        2800,
        0.70,
        0.98,
        "C16A 1P",
        "Дифавтомат C16 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        12,
    ),
    Circuit(
        "1.03",
        "ЩР-1 (Новый дом)",
        "Техническая 4.3 м²",
        "Стиральная + сушильная машины (колонна)",
        "L2",
        3000,
        0.75,
        0.95,
        "C16A 1P",
        "Дифавтомат C16 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        10,
    ),
    Circuit(
        "1.04",
        "ЩР-1 (Новый дом)",
        "Кухня 15.1 м²",
        "Варочная панель (индукция, 2 фазы)",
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
        "ЩР-1 (Новый дом)",
        "Кухня 15.1 м²",
        "Духовой шкаф + СВЧ (колонна)",
        "L3",
        3500,
        0.70,
        0.98,
        "C16A 1P",
        "УЗО 2P 40A 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        18,
    ),
    Circuit(
        "1.06",
        "ЩР-1 (Новый дом)",
        "Кухня 15.1 м²",
        "Посудомоечная машина + холодильник + розетки фартука",
        "L1",
        3200,
        0.65,
        0.95,
        "C16A 1P",
        "Дифавтомат C16 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        22,
    ),
    Circuit(
        "1.07",
        "ЩР-1 (Новый дом)",
        "Гостиная / Прихожая",
        'Розетки 1 этажа + ТВ 75" + внутрипольные конвекторы',
        "L2",
        2600,
        0.55,
        0.95,
        "C16A 1P",
        "УЗО 2P 40A 30мА",
        "ВВГнг(А)-LS 3×2.5",
        45,
    ),
    Circuit(
        "1.08",
        "ЩР-1 (Новый дом)",
        "Спальни 1–3 (2 этаж)",
        "Розетки 2 этажа (2 шлейфа: Спальня 1–3, Холл)",
        "L3",
        3000,
        0.50,
        0.95,
        "2× C16A 1P",
        "УЗО 2P 40A 30мА",
        "ВВГнг(А)-LS 3×2.5",
        75,
    ),
    Circuit(
        "1.09",
        "ЩР-1 (Новый дом)",
        "Санузел 1 и 2 эт.",
        "Санузлы (фены, полотенцесушители, зеркала)",
        "L3",
        2000,
        0.60,
        0.95,
        "C16A 1P",
        "Дифавтомат C16 10мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        35,
    ),
    Circuit(
        "1.10",
        "ЩР-1 (Новый дом)",
        "1–2 эт. + Терраса/Балкон",
        "Освещение Новый дом + пергола 6.6×2.2м + балкон",
        "L1",
        1200,
        0.65,
        0.95,
        "2× B10A 1P",
        "УЗО 2P 25A 30мА",
        "ВВГнг(А)-LS 3×1.5",
        95,
    ),
    Circuit(
        "1.11",
        "ЩР-1 (Новый дом)",
        "Кровля (южный скат)",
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
        note="Генерация до 3.0 кВт; синхронизация и защита от встречного напряжения [RED ZONE]",
    ),
    # --- ЩР-2: Старый дом, Котельная и Веранда 27.3 м² ---
    Circuit(
        "2.01",
        "ЩР-2 (Старый дом)",
        "Котельная 5.5 м²",
        "Газовый котёл 28 кВт + насосы + БКН (через ИБП 1.5 кВА)",
        "L1",
        900,
        0.90,
        0.92,
        "B10A 1P",
        "Дифавтомат B10 30мА (Тип A)",
        "ВВГнг(А)-LS 3×1.5",
        12,
        red_zone=True,
        note="Критическая группа через ИБП; приёмка пусконаладки газовой организацией",
    ),
    Circuit(
        "2.02",
        "ЩР-2 (Старый дом)",
        "Котельная 5.5 м²",
        "САКЗ: датчик газа CH4 + датчик CO + клапан-отсекатель",
        "L1",
        100,
        1.00,
        0.95,
        "B6A 1P",
        "Питание от ИБП (неотключаемая)",
        "ВВГнг(А)-LS 3×1.5",
        10,
        red_zone=True,
        note="Неотключаемая линия безопасности котельной [RED ZONE]",
    ),
    Circuit(
        "2.03",
        "ЩР-2 (Старый дом)",
        "Кухня-гостиная 39.9 м²",
        "Духовка + СВЧ (колонна) + посудомойка",
        "L2",
        3800,
        0.70,
        0.98,
        "C20A 1P",
        "Дифавтомат C20 30мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        24,
    ),
    Circuit(
        "2.04",
        "ЩР-2 (Старый дом)",
        "Кухня-гостиная 39.9 м²",
        "Розетки кухни, холодильник, вытяжка, гостиная",
        "L3",
        2800,
        0.60,
        0.95,
        "C16A 1P",
        "УЗО 2P 40A 30мА",
        "ВВГнг(А)-LS 3×2.5",
        35,
    ),
    Circuit(
        "2.05",
        "ЩР-2 (Старый дом)",
        "Душевая 4.8 м²",
        "Стиральная машина + розетка душевой",
        "L2",
        2400,
        0.75,
        0.95,
        "C16A 1P",
        "Дифавтомат C16 10мА (Тип A)",
        "ВВГнг(А)-LS 3×2.5",
        18,
    ),
    Circuit(
        "2.06",
        "ЩР-2 (Старый дом)",
        "Детская 17.8 + Спальня 15 м²",
        "Розетки спальни и детской (2 группы)",
        "L2",
        2400,
        0.50,
        0.95,
        "2× C16A 1P",
        "УЗО 2P 40A 30мА",
        "ВВГнг(А)-LS 3×2.5",
        55,
    ),
    Circuit(
        "2.07",
        "ЩР-2 (Старый дом)",
        "Веранда 27.3 м² + комнаты",
        "Освещение Старого дома + веранда + розетки веранды",
        "L3",
        1800,
        0.60,
        0.95,
        "B10A + C16A",
        "УЗО 2P 40A 30мА",
        "ВВГнг(А)-LS 3×1.5 / 3×2.5",
        65,
    ),
    # --- ЩР-3: Сауна 4.2×9.0м, Бассейн 3.5×7.0м, Барбекю и Двор ---
    Circuit(
        "3.01",
        "ЩР-3 (Сауна/Бассейн)",
        "Парная 4.8 м²",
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
        note="Термостойкий ввод в парную >=180°C; ДСУП обязательна",
    ),
    Circuit(
        "3.02",
        "ЩР-3 (Сауна/Бассейн)",
        "Хозблок 5.9 м² / Бассейн",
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
        note="Зона бассейна: строго УЗО 10мА + ДСУП чаши/лестницы [RED ZONE]",
    ),
    Circuit(
        "3.03",
        "ЩР-3 (Сауна/Бассейн)",
        "Хозблок 5.9 м²",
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
        "ЩР-3 (Сауна/Бассейн)",
        "Сауна (комната отдыха + душ)",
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
        "ЩР-3 (Сауна/Бассейн)",
        "Барбекю-павильон 7.3×3.4 м",
        "Холодильник, розетки столешницы, свет и вытяжка мангала",
        "L1",
        2200,
        0.65,
        0.95,
        "B10A + C16A",
        "Дифавтомат C16 30мА (IP65)",
        "ВБШвнг(А)-LS 3×2.5",
        22,
    ),
    Circuit(
        "3.06",
        "ЩР-3 (Сауна/Бассейн)",
        "Въезд / Ворота / Двор",
        "Привод ворот 2.8м + видеодомофон + садовые столбики 0.7м",
        "L3",
        1200,
        0.70,
        0.92,
        "B10A + C10A",
        "Дифавтомат C16 30мА",
        "ВБШвнг(А)-LS 3×2.5",
        48,
    ),
]


FEEDERS: list[dict[str, object]] = [
    {
        "id": "F-00",
        "from": "Опора РЭС / ЩУЭ",
        "to": "ВРУ-Участок (в котельной / технической)",
        "cable": "ВБШвнг(А)-LS 5×10",
        "length_m": 25,
        "breaker": "Вводной выключатель нагрузки + C40A 4P [ASSUMPTION: ТУ 25кВт]",
    },
    {
        "id": "F-01",
        "from": "ВРУ-Участок",
        "to": "ЩР-1 (Новый дом, тех. помещение)",
        "cable": "ВВГнг(А)-LS 5×6.0",
        "length_m": 18,
        "breaker": "C32A 4P",
    },
    {
        "id": "F-02",
        "from": "ВРУ-Участок",
        "to": "ЩР-2 (Старый дом, котельная/тамбур)",
        "cable": "ВБШвнг(А)-LS 5×6.0",
        "length_m": 24,
        "breaker": "C25A 4P",
    },
    {
        "id": "F-03",
        "from": "ВРУ-Участок",
        "to": "ЩР-3 (Хозблок сауны/бассейна)",
        "cable": "ВБШвнг(А)-LS 5×6.0",
        "length_m": 32,
        "breaker": "C32A 4P",
    },
]


# Standard estimated market prices in USD for RFQ baseline comparison (unit prices tagged [ASSUMPTION])
BOM_ITEMS: list[tuple[str, str, str, str, float, float, str]] = [
    (
        "ENCL-VRU-36",
        "Щит навесной IP65 на 36 модулей (ВРУ-Участок)",
        "ABB / Schneider / IEK",
        "шт",
        1,
        95.0,
        "Главный щит участка",
    ),
    (
        "ENCL-SH1-54",
        "Щит встраиваемый/навесной 54 мод. (ЩР-1 Новый дом)",
        "ABB / Schneider / IEK",
        "шт",
        1,
        110.0,
        "Тех. помещение 4.3 м²",
    ),
    (
        "ENCL-SH2-36",
        "Щит навесной IP54 на 36 мод. (ЩР-2 Старый дом)",
        "ABB / Schneider / IEK",
        "шт",
        1,
        75.0,
        "Котельная / прихожая",
    ),
    (
        "ENCL-SH3-36",
        "Щит влагозащищённый IP65 на 36 мод. (ЩР-3 Сауна/Бассейн)",
        "ABB / Schneider / IEK",
        "шт",
        1,
        95.0,
        "Хозблок 5.9 м²",
    ),
    (
        "PROT-IN-C40-4P",
        "Автомат вводной 4P C40A 6кА + рубильник 63A 4P",
        "IEC 60898",
        "компл",
        1,
        68.0,
        "[ASSUMPTION: под ТУ 25 кВт]",
    ),
    (
        "PROT-SPD-T12",
        "УЗИП Тип 1+2 3P+N (грозозащита ввода 40кА)",
        "OBO / Phoenix / IEK",
        "шт",
        1,
        185.0,
        "Обязательно при СЭС и заземлении",
    ),
    (
        "PROT-REL-3F",
        "Реле контроля напряжения 3×63А (на каждую фазу + задержки)",
        "ZUBR / Новатек",
        "компл",
        3,
        38.0,
        "Защита ТН и быт. техники",
    ),
    (
        "PROT-FEED-4P",
        "Автомат распределительный 4P C32A (×2) + C25A (×1)",
        "IEC 60898",
        "шт",
        3,
        28.0,
        "Отходящие фидеры ЩР-1..3",
    ),
    (
        "PROT-MCB-3P16",
        "Автомат 3P C16A (ТН Новый дом + Электрокаменка)",
        "IEC 60898",
        "шт",
        2,
        22.0,
        "3-фазные потребители",
    ),
    (
        "PROT-MCB-2P25",
        "Автомат 2P C25A (варочная панель) + C16A 2P (СЭС)",
        "IEC 60898",
        "шт",
        2,
        16.0,
        "Двухполюсные линии",
    ),
    (
        "PROT-MCB-1P16",
        "Автомат 1P C16A 6кА (розеточные и силовые линии)",
        "IEC 60898",
        "шт",
        12,
        6.5,
        "Освещение и розетки",
    ),
    (
        "PROT-MCB-1P10",
        "Автомат 1P B10A / B6A (освещение, котёл, САКЗ)",
        "IEC 60898",
        "шт",
        8,
        7.0,
        "Защита линий 1.5 мм²",
    ),
    (
        "PROT-RCD-4P40",
        "УЗО 4P 40A 30мА Тип A (ТН, плита, электрокаменка)",
        "IEC 61008",
        "шт",
        3,
        55.0,
        "Тип A для инверторов/ТН",
    ),
    (
        "PROT-RCD-2P40",
        "УЗО 2P 40A 30мА Тип AC/A (групповые шины розеток)",
        "IEC 61008",
        "шт",
        6,
        38.0,
        "Групповая дифзащита",
    ),
    (
        "PROT-RCD-10MA",
        "УЗО / Дифавтомат 2P 25A 10мА (Бассейн, Сауна, Санузлы)",
        "IEC 61009",
        "шт",
        4,
        48.0,
        "Мокрые зоны — 10 мА",
    ),
    (
        "PROT-RCBO-16",
        "Дифавтомат 1P+N C16A 30мА Тип A (стирка, ПММ, барбекю)",
        "IEC 61009",
        "шт",
        6,
        36.0,
        "Индивидуальная защита",
    ),
    (
        "UPS-BOILER-1500",
        "ИБП онлайн 1.5 кВА + АКБ 100 А·ч для котельной 28 кВт",
        "APC / Stark / Mustang",
        "компл",
        1,
        340.0,
        "Резерв котла и САКЗ >= 4 ч",
    ),
    (
        "CBL-VBSHV-5X10",
        "Кабель бронированный ВБШвнг(А)-LS 5×10 мм² (ввод)",
        "ГОСТ 31996",
        "м",
        30,
        11.5,
        "Прокладка в траншее PND/сигн. лента",
    ),
    (
        "CBL-VBSHV-5X6",
        "Кабель бронированный ВБШвнг(А)-LS 5×6 мм² (ЩР-2, ЩР-3)",
        "ГОСТ 31996",
        "м",
        65,
        7.2,
        "Межблочные подземные фидеры",
    ),
    (
        "CBL-VBSHV-3X25",
        "Кабель бронированный ВБШвнг(А)-LS 3×2.5 мм² (двор/барбекю)",
        "ГОСТ 31996",
        "м",
        80,
        2.4,
        "Наружные линии двора",
    ),
    (
        "CBL-VVG-5X6",
        "Кабель ВВГнг(А)-LS 5×6 мм² (ЩР-1 от ВРУ)",
        "ГОСТ 31996",
        "м",
        25,
        6.4,
        "Внутренний фидер",
    ),
    (
        "CBL-VVG-4X4",
        "Кабель ВВГнг(А)-LS 4×4 мм² / 3×4 мм² (плита, СЭС, ТН басс.)",
        "ГОСТ 31996",
        "м",
        60,
        3.6,
        "Силовые 4 мм²",
    ),
    (
        "CBL-SIHF-5X25",
        "Кабель термостойкий SiHF / РКГМ 5×2.5 мм² (печь сауны)",
        "Lapp / РКГМ",
        "м",
        20,
        5.8,
        "Ввод в высокотемпературную зону",
    ),
    (
        "CBL-VVG-3X25",
        "Кабель ВВГнг(А)-LS 3×2.5 мм² (розеточные линии)",
        "ГОСТ 31996",
        "м",
        450,
        1.45,
        "С запасом 15% на спуски",
    ),
    (
        "CBL-VVG-3X15",
        "Кабель ВВГнг(А)-LS 3×1.5 мм² (освещение, котёл, датчики)",
        "ГОСТ 31996",
        "м",
        320,
        0.95,
        "Светильники, выключатели, САКЗ",
    ),
    (
        "EARTH-KIT-4",
        "Комплект модульного штыревого заземления (R <= 4 Ом) + ДСУП",
        "Galmar / Zandz",
        "компл",
        2,
        160.0,
        "Контур ВРУ + контур котельной/бассейна [RED ZONE]",
    ),
    (
        "CONS-TRENCH-PND",
        "Труба ПНД Ø32-40 мм + лента сигнальная + гильзы прохода",
        "ПНД тех.",
        "м",
        120,
        1.2,
        "Защита траншейных кабелей",
    ),
    (
        "CONS-MOUNT",
        "Гофра ПВХ, подрозетники, шины N/PE, клеммы WAGO, маркировка",
        "DKC / Schneider",
        "компл",
        1,
        240.0,
        "Расходные монтажные материалы",
    ),
]


def compute_summary() -> dict[str, object]:
    """Compute per-panel, per-phase, and total site electrical load metrics."""
    phase_installed = {"L1": 0.0, "L2": 0.0, "L3": 0.0}
    phase_design = {"L1": 0.0, "L2": 0.0, "L3": 0.0}

    for c in CIRCUITS:
        if c.phase == "3F":
            for ph in ("L1", "L2", "L3"):
                phase_installed[ph] += c.power_w / 3.0
                phase_design[ph] += c.design_power_w / 3.0
        elif c.phase in {"2F(L1+L2)", "2F(L1+L3)", "2F(L2+L3)"}:
            phases = (
                ("L1", "L2")
                if "L1+L2" in c.phase
                else ("L1", "L3")
                if "L1+L3" in c.phase
                else ("L2", "L3")
            )
            for ph in phases:
                phase_installed[ph] += c.power_w / 2.0
                phase_design[ph] += c.design_power_w / 2.0
        elif c.phase in phase_installed:
            phase_installed[c.phase] += c.power_w
            phase_design[c.phase] += c.design_power_w

    total_installed_kw = round(sum(c.power_w for c in CIRCUITS) / 1000.0, 2)
    # Apply site-level simultaneity factor 0.65 across buildings (excluding solar generation)
    sum_panel_design_kw = round(sum(c.design_power_w for c in CIRCUITS) / 1000.0, 2)
    site_simultaneous_kw = round(sum_panel_design_kw * 0.72, 2)
    max_ph = max(phase_design.values())
    min_ph = min(phase_design.values())
    unbalance_pct = round(((max_ph - min_ph) / max_ph) * 100.0, 1) if max_ph else 0.0

    panel_totals: dict[str, dict[str, float | int]] = {}
    for c in CIRCUITS:
        bucket = panel_totals.setdefault(
            c.panel,
            {"circuits": 0, "installed_kw": 0.0, "design_kw": 0.0},
        )
        bucket["circuits"] = int(bucket["circuits"]) + 1
        bucket["installed_kw"] = round(float(bucket["installed_kw"]) + c.power_w / 1000.0, 2)
        bucket["design_kw"] = round(float(bucket["design_kw"]) + c.design_power_w / 1000.0, 2)

    return {
        "object_name": "Дом мечты в Янгибазаре (KRK-001)",
        "total_circuits": len(CIRCUITS),
        "total_installed_kw": total_installed_kw,
        "sum_panel_design_kw": sum_panel_design_kw,
        "site_simultaneous_kw": site_simultaneous_kw,
        "solar_generation_kwp": 3.0,
        "recommended_grid_tu_kw": 25.0,
        "assumed_grid_tu_kw": 15.0,
        "phase_installed_w": {k: round(v, 1) for k, v in phase_installed.items()},
        "phase_design_w": {k: round(v, 1) for k, v in phase_design.items()},
        "phase_unbalance_pct": unbalance_pct,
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
        "bom_estimated_usd": round(sum(qty * price for _, _, _, _, qty, price, _ in BOM_ITEMS), 2),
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
    """Create multi-sheet XLSX with live Excel SUM and multiplication formulas."""
    wb = openpyxl.Workbook()

    # Sheet 1: 01_BOM_Spec (Main procurement specification)
    ws_bom = wb.active
    ws_bom.title = "01_BOM_Spec"
    headers_bom = [
        "Артикул (SKU)",
        "Наименование позиции",
        "Бренд / Стандарт",
        "Ед. изм.",
        "Количество (Qty)",
        "Ориент. цена, USD [ASSUMPTION]",
        "Сумма, USD",
        "Примечание / Зона",
    ]
    ws_bom.append(headers_bom)
    _style_header(ws_bom, 1, len(headers_bom))

    for idx, (sku, name, brand, unit, qty, price, note) in enumerate(BOM_ITEMS, start=2):
        ws_bom.append([sku, name, brand, unit, qty, price, f"=E{idx}*F{idx}", note])
        ws_bom.cell(row=idx, column=6).number_format = "#,##0.00"
        ws_bom.cell(row=idx, column=7).number_format = "#,##0.00"

    total_row = len(BOM_ITEMS) + 2
    ws_bom.append(
        [
            "",
            "ИТОГО ПО ВЕДОМОСТИ МАТЕРИАЛОВ (без монтажных работ)",
            "",
            "",
            f"=SUM(E2:E{total_row - 1})",
            "",
            f"=SUM(G2:G{total_row - 1})",
            "Цены [ASSUMPTION] — уточняются по RFQ",
        ]
    )
    for col in range(1, len(headers_bom) + 1):
        ws_bom.cell(row=total_row, column=col).font = Font(bold=True)
    ws_bom.cell(row=total_row, column=7).number_format = "#,##0.00"

    # Sheet 2: 02_Loads_Schedule (Circuit-by-circuit electrical load calculation)
    ws_loads = wb.create_sheet("02_Loads_Schedule")
    headers_loads = [
        "Линия",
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
        "Red Zone / Примечание",
    ]
    ws_loads.append(headers_loads)
    _style_header(ws_loads, 1, len(headers_loads))

    for idx, c in enumerate(CIRCUITS, start=2):
        rz_prefix = "[RED ZONE] " if c.red_zone else ""
        ws_loads.append(
            [
                c.cid,
                c.panel,
                c.zone,
                c.name,
                c.phase,
                c.power_w,
                c.demand_factor,
                f"=F{idx}*G{idx}",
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
            "ИТОГО ПО УЧАСТКУ",
            "",
            "Сумма установленных и расчётных нагрузок",
            "3Ф 380В",
            f"=SUM(F2:F{loads_total - 1})",
            "",
            f"=SUM(H2:H{loads_total - 1})",
            "",
            "",
            "",
            "Сумма трасс:",
            f"=SUM(M2:M{loads_total - 1})",
            "При Кс участка 0.72: см. отчёт",
        ]
    )
    for col in range(1, len(headers_loads) + 1):
        ws_loads.cell(row=loads_total, column=col).font = Font(bold=True)

    # Sheet 3: 03_Feeders_Summary
    ws_feed = wb.create_sheet("03_Feeders")
    headers_feed = ["ID", "Откуда", "Куда", "Кабель", "Длина (Length), м", "Защита"]
    ws_feed.append(headers_feed)
    _style_header(ws_feed, 1, len(headers_feed))
    for f in FEEDERS:
        ws_feed.append([f["id"], f["from"], f["to"], f["cable"], f["length_m"], f["breaker"]])
    feed_total = len(FEEDERS) + 2
    ws_feed.append(["", "Итого длина магистралей", "", "", f"=SUM(E2:E{feed_total - 1})", ""])
    for col in range(1, len(headers_feed) + 1):
        ws_feed.cell(row=feed_total, column=col).font = Font(bold=True)

    # Auto-fit column widths reasonably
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


def main() -> None:
    WIP_D02.mkdir(parents=True, exist_ok=True)
    DELIV_PKG01.mkdir(parents=True, exist_ok=True)

    summary = compute_summary()
    summary_path = WIP_D02 / "electrical_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    wip_bom = WIP_D02 / "04_BOM_Spec.xlsx"
    deliv_bom = DELIV_PKG01 / "04_BOM_Spec.xlsx"
    write_bom_xlsx(wip_bom)
    shutil.copy2(wip_bom, deliv_bom)

    print(
        f"[CALC OK] circuits={summary['total_circuits']} "
        f"installed={summary['total_installed_kw']}kW "
        f"simultaneous={summary['site_simultaneous_kw']}kW "
        f"unbalance={summary['phase_unbalance_pct']}% "
        f"bom_usd={summary['bom_estimated_usd']}"
    )


if __name__ == "__main__":
    main()
