"""Таблица соответствий: группа SketchUp → постройка, этаж, класс IFC, тип в имени, слой.

Читает scripts/freecad/convert_reference.py. Правила — по стандарту docs/standard.md.
Имена групп — исходные, как в SketchUp (с пробелами и знаками). Регулярные выражения
проверяются по порядку, срабатывает первое. Группа, не попавшая ни под одно правило,
роняет конвертацию (CHECK FAIL) — так ни один объект не потеряется молча.

Решения по безымянным группам (group_N, instance_N) приняты по габариту, материалам и
рендеру (docs/facts/reference_audit.md, раздел 2.1) и помечены «опознано» — их стоит
подтвердить у владельца.

Служебные имена (group_N, instance_N) даёт экспортёр SketchUp: при повторном экспорте номера могут
сместиться, и под именем group_4 окажется другая группа. Поэтому имена записаны в одном месте —
SERVICE_GROUPS, с «паспортом» каждой группы (число треугольников и габарит), а скрипты, которые по
ним работают, сначала вызывают service_problems(): подмена группы роняет проверку.
"""
import re

import sketchup_dae as sd

TOTAL_TRIANGLES = 1201862      # треугольников во всей модели SketchUp (docs/facts/reference_audit.md, раздел 1)

# роль: (служебное имя, треугольников, габарит (x0, y0, z0, x1, y1, z1) в мм с точностью 0,1)
# Снято 2026-12-09 с reference/exports/yangibazar.dae; те же числа — в docs/facts/reference_audit.md, раздел 2.1.
SERVICE_GROUPS = {
    "газон": ("group_0", 2, (100.0, -2000.0, 0.0, 30000.0, 28000.0, 0.0)),
    "пол веранды": ("group_1", 72, (18536.7, 10300.0, 50.0, 26314.0, 13300.0, 650.0)),
    "основание участка": ("group_2", 172, (99.6, -2000.0, 0.0, 30000.0, 28000.0, 50.0)),
    "ограждение": ("group_3", 280, (-340.2, 0.0, 0.0, 30300.0, 28402.0, 2500.0)),
    "стены старого дома": ("group_4", 698, (13314.0, 0.0, 0.0, 26314.0, 10300.0, 3750.0)),
    "перегородки старого дома": ("group_5", 184, (13814.0, 4554.0, 750.0, 18214.0, 6650.0, 3750.0)),
    "автомобиль": ("instance_143", 219562, (10124.5, 1193.1, 245.9, 12212.9, 6169.0, 1663.2)),
    "стекло в раме": ("instance_244", 47600, (23024.0, 4750.0, 750.0, 23064.0, 6200.0, 3070.0)),
    "зеркало": ("instance_250", 9608, (16814.0, 5024.4, 1250.0, 16949.5, 6183.6, 3164.0)),
}


def service(role):
    """Служебное имя группы SketchUp по её роли («стены старого дома» → group_4)."""
    return SERVICE_GROUPS[role][0]


def _rule(role):
    return re.escape(service(role)) + "$"


def passport(model, node):
    """Паспорт группы верхнего уровня: (число треугольников, габарит (x0, y0, z0, x1, y1, z1) в мм); без граней — (0, None)."""
    tris, _ = sd.node_tris(model, node, model.root.matrix)
    if not len(tris):
        return 0, None
    pts = tris.reshape(-1, 3)
    return len(tris), tuple(float(v) for v in list(pts.min(0)) + list(pts.max(0)))


def service_problems(model, tol_mm, groups=None):
    """Проверка «это те самые группы»: [нарушения]. Пусто — каждая служебная группа одна и её паспорт сошёлся.

    tol_mm — допуск сверки габарита; groups — таблица вида SERVICE_GROUPS (по умолчанию она сама).
    """
    tops = {}
    for top in model.root.children:
        tops.setdefault(top.name, []).append(top)
    bad = []
    for role, (name, n_want, box_want) in (SERVICE_GROUPS if groups is None else groups).items():
        found = tops.get(name, [])
        if len(found) != 1:
            bad.append("«%s»: групп с именем %s в модели %d, а должна быть одна" % (role, name, len(found)))
            continue
        n, box = passport(model, found[0])
        if n != n_want:
            bad.append("«%s»: в группе %s треугольников %d, а в паспорте %d — это другая группа" % (role, name, n, n_want))
        elif max(abs(a - b) for a, b in zip(box, box_want)) > tol_mm:
            bad.append("«%s»: габарит группы %s — %s, а в паспорте %s — это другая группа" % (
                role, name, tuple(round(v, 1) for v in box), box_want))
    return bad


class C:
    """Класс элемента: IFC-класс, PredefinedType, тип в имени, слой, ObjectType (для USERDEFINED и Proxy)."""

    def __init__(self, ifc, pre, typ, layer, ot=None):
        self.ifc, self.pre, self.typ, self.layer, self.ot = ifc, pre, typ, layer, ot


L_STR, L_WIN, L_ROOF, L_FAC = "A-Конструкции", "A-Окна-двери", "A-Кровля-водосток", "A-Фасад-отделка"
L_FURN, L_SAN, L_MEP = "A-Мебель", "A-Сантехника-техника", "A-Инженерия"
L_LAND, L_PLANT, L_AUX = "L-Благоустройство", "L-Озеленение", "Z-Служебное"

WALL = C("IfcWall", "SOLIDWALL", "Wall", L_STR)
PART = C("IfcWall", "PARTITIONING", "Partition", L_STR)
SLAB = C("IfcSlab", "FLOOR", "Slab", L_STR)
PAVE = C("IfcSlab", "USERDEFINED", "Paving", L_LAND, "PAVING")
FOOT = C("IfcFooting", "STRIP_FOOTING", "Footing", L_STR)
ROOF_HIP = C("IfcRoof", "HIP_ROOF", "Roof", L_ROOF)
ROOF_FLAT = C("IfcRoof", "FLAT_ROOF", "Roof", L_ROOF)
WIN = C("IfcWindow", "WINDOW", "Window", L_WIN)
DOOR = C("IfcDoor", "DOOR", "Door", L_WIN)
GATE = C("IfcDoor", "GATE", "Gate", L_LAND)
STAIR = C("IfcStair", "STRAIGHT_RUN_STAIR", "Stair", L_STR)
RAIL = C("IfcRailing", "GUARDRAIL", "Railing", L_STR)
HRAIL = C("IfcRailing", "HANDRAIL", "Railing", L_STR)
FENCE = C("IfcRailing", "USERDEFINED", "Fence", L_LAND, "FENCE")
COL = C("IfcColumn", "COLUMN", "Column", L_STR)
BEAM = C("IfcBeam", "BEAM", "Beam", L_STR)
MOLD = C("IfcCovering", "MOLDING", "Molding", L_FAC)
CLAD = C("IfcCovering", "CLADDING", "Cladding", L_FAC)
SOFFIT = C("IfcCovering", "CEILING", "Soffit", L_ROOF)
FLOORING = C("IfcCovering", "FLOORING", "Flooring", L_STR)
FURN = C("IfcFurniture", "NOTDEFINED", "Furniture", L_FURN)
SAN = C("IfcSanitaryTerminal", "NOTDEFINED", "Sanitary", L_SAN)
APPL = C("IfcElectricAppliance", "NOTDEFINED", "Appliance", L_SAN)
AV = C("IfcAudioVisualAppliance", "NOTDEFINED", "AV", L_SAN)
GUTTER = C("IfcPipeSegment", "GUTTER", "Gutter", L_ROOF)
DOWNPIPE = C("IfcPipeSegment", "RIGIDSEGMENT", "Downpipe", L_ROOF)
PIPE = C("IfcPipeSegment", "RIGIDSEGMENT", "Pipe", L_MEP)
FITTING = C("IfcPipeFitting", "JUNCTION", "Fitting", L_MEP)
HEATER_R = C("IfcSpaceHeater", "RADIATOR", "Heater", L_MEP)
HEATER_C = C("IfcSpaceHeater", "CONVECTOR", "Heater", L_MEP)
BOILER = C("IfcBoiler", "WATER", "Boiler", L_MEP)
TANK = C("IfcTank", "STORAGE", "Tank", L_MEP)
EXPTANK = C("IfcTank", "EXPANSION", "Tank", L_MEP)
PUMP = C("IfcPump", "CIRCULATOR", "Pump", L_MEP)
HEATPUMP = C("IfcUnitaryEquipment", "USERDEFINED", "HeatPump", L_MEP, "HEATPUMP")
CHIMNEY = C("IfcChimney", "NOTDEFINED", "Chimney", L_MEP)
VALVE_G = C("IfcValve", "GASCOCK", "Valve", L_MEP)
VALVE_S = C("IfcValve", "SAFETYCUTOFF", "Valve", L_MEP)
SENS_GAS = C("IfcSensor", "GASSENSOR", "Sensor", L_MEP)
SENS_CO = C("IfcSensor", "COSENSOR", "Sensor", L_MEP)
FIRE = C("IfcFireSuppressionTerminal", "USERDEFINED", "Extinguisher", L_MEP, "EXTINGUISHER")
GRILLE = C("IfcAirTerminal", "GRILLE", "AirTerminal", L_MEP)
SOLAR = C("IfcSolarDevice", "SOLARPANEL", "Solar", L_ROOF)
LIGHT = C("IfcLightFixture", "POINTSOURCE", "Light", L_LAND)
ACCESS = C("IfcDiscreteAccessory", "USERDEFINED", "Accessory", L_WIN, "HANDLE")
LAWN = C("IfcGeographicElement", "USERDEFINED", "Lawn", L_PLANT, "LAWN")
PLANT = C("IfcGeographicElement", "USERDEFINED", "Plant", L_PLANT, "PLANT")
AUX = C("IfcVirtualElement", None, "Zone", L_AUX)


def PROXY(ot, layer=L_LAND):
    return C("IfcBuildingElementProxy", "USERDEFINED", "Proxy", layer, ot)


DUCT = C("IfcDuctSegment", "RIGIDSEGMENT", "Duct", L_MEP)
POOL = PROXY("POOL")
SPORT = PROXY("SPORT")
BED = C("IfcFurniture", "BED", "Furniture", L_FURN)

# Режимы:
#   children — каждый прямой потомок группы = отдельный элемент (класс по CHILD_RULES,
#              иначе — класс группы); собственные грани группы = элемент класса группы
#   whole    — вся группа = один элемент
#   block    — группа = один элемент-габаритный блок (тяжёлая декоративная модель)
#   drop     — не переносится; причина обязательна
# (регулярное выражение, постройка, уровень, режим, класс, описание или причина)
TOP_RULES = [
    # --- Безымянные группы: опознаны по габариту, материалам, рендеру (аудит, раздел 2.1)
    (_rule("газон"), "ST", "GR", "whole", LAWN, "Газон участка, подложка (опознано)"),
    (_rule("пол веранды"), "EH", "E1", "whole", SLAB, "Пол веранды существующего дома (опознано)"),
    (_rule("основание участка"), "ST", "GR", "whole", PAVE, "Бетонное основание участка (опознано)"),
    (_rule("ограждение"), "ST", "GR", "whole", FENCE, "Ограждение участка по периметру, тег «02» (опознано)"),
    (_rule("стены старого дома"), "EH", "E1", "whole", WALL, "Стены существующего дома, тег «10» (опознано)"),
    (_rule("перегородки старого дома"), "EH", "E1", "whole", PART, "Перегородки существующего дома (опознано)"),
    (_rule("автомобиль"), None, None, "drop", None,
     "автомобиль Mercedes из 3D Warehouse (18 % треугольников модели), к проекту не относится"),
    (_rule("стекло в раме"), "EH", "E1", "whole", PART, "Остеклённая перегородка в металлической раме (опознано)"),
    (_rule("зеркало"), "EH", "E1", "whole", FURN, "Зеркало в раме (опознано)"),
    (r"Подписи", None, None, "drop", None, "подписи и размеры: граней нет, текст есть в PDF-экспорте"),
    # --- Новый дом
    (r"Новый дом: плита пола 1 этажа", "NH", "E1", "whole", SLAB, None),
    (r"Новый дом: перекрытие 2 этажа", "NH", "E2", "whole", SLAB, None),
    (r"Новый дом: 1 этаж, стены", "NH", "E1", "children", WALL, None),
    (r"Новый дом: 2 этаж, стены", "NH", "E2", "children", WALL, None),
    (r"Новый дом: лестница", "NH", "E1", "whole", STAIR, None),
    (r"Новый дом: терраса", "NH", "E1", "children", SLAB, None),
    (r"Новый дом: пергола", "NH", "E1", "children", BEAM, None),
    (r"Новый дом: балкон", "NH", "E2", "children", SLAB, None),
    (r"Новый дом: цокольный пояс", "NH", "F0", "whole", MOLD, None),
    (r"Новый дом: междуэтажный пояс", "NH", "E2", "whole", MOLD, None),
    (r"Новый дом: мебель 1 этажа", "NH", "E1", "children", FURN, None),
    (r"Новый дом: мебель 2 этажа", "NH", "E2", "children", FURN, None),
    (r"Мебель: спальня \d", "NH", "E2", "block", BED,
     "тяжёлая модель из 3D Warehouse заменена габаритным блоком"),
    (r"Новый дом: тепловой насос", "NH", "E1", "children", HEATER_C, None),
    (r"Новый дом: вальмовая кровля", "NH", "R", "children", ROOF_HIP, None),
    (r"Новый дом: солнечные панели", "NH", "R", "whole", SOLAR, None),
    (r"Новый дом: желоба", "NH", "R", "children", GUTTER, None),
    (r"Отмостка нового дома", "NH", "F0", "children", PAVE, None),
    # --- Существующий дом
    (r"Старый дом: фундамент", "EH", "F0", "whole", FOOT, None),
    (r"Старый дом: фасад", "EH", "E1", "children", MOLD, None),
    (r"Старый дом: окна и двери", "EH", "E1", "children", WIN, None),
    (r"Старый дом: мебель", "EH", "E1", "children", FURN, None),
    (r"Старый дом: радиаторы", "EH", "E1", "children", HEATER_R, None),
    (r"Старый дом: вальмовая кровля", "EH", "R", "children", ROOF_HIP, None),
    (r"Старый дом: желоба", "EH", "R", "children", GUTTER, None),
    (r"Веранда 3,5 м: раздвижное", "EH", "E1", "children", WIN, None),
    (r"Веранда 3,5 м: лёгкая плоская кровля", "EH", "R", "children", ROOF_FLAT, None),
    (r"Котельная: чистовой пол", "EH", "E1", "whole", FLOORING, None),
    (r"Котельная старого дома", "EH", "E1", "children", FITTING, None),
    # --- Сауна
    (r"Сауна: плита пола", "SB", "E1", "whole", SLAB, None),
    (r"Сауна 4,2", "SB", "E1", "children", WALL, None),
    (r"Сауна: вальмовая кровля", "SB", "R", "children", ROOF_HIP, None),
    (r"Сауна: желоба", "SB", "R", "children", GUTTER, None),
    # --- Участок
    (r"Навес над въездом", "ST", "GR", "children", BEAM, None),
    (r"Бассейн", "ST", "GR", "children", POOL, None),
    (r"Барбекю-павильон", "ST", "GR", "children", FURN, None),
    (r"Новое мощение", "ST", "GR", "children", PAVE, None),
    (r"Баскетбольное кольцо", "ST", "GR", "children", SPORT, None),
    (r"Уличное ограждение", "ST", "GR", "children", FENCE, None),
    (r"Правый забор", "ST", "GR", "children", FENCE, None),
    (r"Озеленение", "ST", "GR", "children", PLANT, None),
    (r"Освещение: садовые", "ST", "GR", "children", LIGHT, None),
]

# Класс потомка по его имени. Порядок важен: частные правила — раньше общих.
# Не нашлось правила — потомок получает класс группы.
CHILD_RULES = [
    # Стены, перегородки, проёмы
    (r"^Наружные стены|^Перемычки и подоконные|^Кирпичное повышение|^Стенка-экран", WALL),
    (r"^Перегородк|^Перемычки перегородок", PART),
    (r"^Остекление|^Рамы|^Рама$|^Стеклопакет|^Импост|^Фрамуга|^Створка|^Стекло 8 мм|направляющая$", WIN),
    (r"^Наличник|^Сандрик|^Отлив|^Карниз|^Цокольный пояс|^Бортовой камень|^Подоконник$", MOLD),
    (r"^Руст$", CLAD),
    (r"^Двери и дуги|^Дверь$|^Раздвижная дверь", DOOR),
    (r"приточная решётка", GRILLE),
    (r"^Ограждение (лестницы|стеклянное)", RAIL),
    (r"^Поручень", HRAIL),
    # Плиты, ступени, кровли
    (r"^Терраса|^Крыльцо|^Плита балкона|^Расширение плиты|^Заделка прежних|^Пол павильона", SLAB),
    (r"^Ступен", STAIR),
    (r"^Козырёк|^Плита кровли|^Фальц|^Кровля павильона", ROOF_FLAT),
    (r"^Подшивка свеса", SOFFIT),
    (r"^Желоб", GUTTER),
    (r"^Водосточная труба", DOWNPIPE),
    # Каркас и ограждения
    (r"^Стойка|^Столб |^Столб$|^Угловая стойка", COL),
    (r"^Ламель|^Балка|^Продольная балка|^Поперечная балка|^Вынос$", BEAM),
    (r"^Глухая панель|^Реечный забор|^Защитная сетка", FENCE),
    (r"^Ворота|^Калитка", GATE),
    (r"^Ручка", ACCESS),
    (r"^Брусчатка|^Отмостка|^Дорожка|^Плитка шаговой", PAVE),
    # Инженерия
    (r"^Насос", PUMP),
    (r"котёл", BOILER),
    (r"^Бойлер|гидромодуль и бак", TANK),
    (r"^Расширительный бак", EXPTANK),
    (r"^Гидрострелка|^Коллектор|коллектор тёплого пола", FITTING),
    (r"^Газопровод", PIPE),
    (r"^Кран газовый", VALVE_G),
    (r"^Клапан-отсекатель", VALVE_S),
    (r"^Сигнализатор загазованности", SENS_GAS),
    (r"^Датчик угарного", SENS_CO),
    (r"^Огнетушитель", FIRE),
    (r"^Зона обслуживания", AUX),
    (r"^Вытяжной канал", DUCT),
    (r"^Дымоход", CHIMNEY),
    (r"^Наружный блок теплового насоса", HEATPUMP),
    (r"^Конвектор", HEATER_C),
    (r"^Радиатор|^Полотенцесушитель", HEATER_R),
    (r"^Плафон|^Столбик$", LIGHT),
    # Мебель с мойкой — мебель; затем сантехника и техника
    (r"[Хх]олодильник|духовк|варочная|посудомоечная|стиральн|[Вв]ытяжка", APPL),
    (r"Столешница|столешница", FURN),
    (r"[Уу]нитаз|[Рр]аковин|[Вв]анна\b|поддон|[Мм]ойка|стекло душа|[Шш]торка|Душевая: стекло|Уличный душ", SAN),
    (r"телевизор", AV),
    # Бассейн, павильон, спорт, улица
    (r"^Дно чаши", PROXY("POOL_BASIN")),
    (r"^Вода, зеркало", PROXY("POOL_WATER")),
    (r"^Ролета", PROXY("POOL_COVER")),
    (r"^Мангал", PROXY("GRILL")),
    (r"^Вытяжной зонт", PROXY("GRILL_HOOD")),
    (r"^Щит |^Кольцо, высота|^Кронштейн кольца|^Штрафная линия", SPORT),
    (r"^Мусорный бак", PROXY("BIN")),
    (r"^Видеодомофон", PROXY("INTERCOM")),
    # Озеленение
    (r"^Газон", LAWN),
    (r"^Лаванда|^Дерево|^Можжевельник|^Кустарник|^Живая изгородь|^Гряда|^Шпалера|^Виноград", PLANT),
    # Мебель — в конце, по ключевым словам
    (r"[Сс]камья|Шезлонг|Дровница|^Стол |[Шш]каф|стеллаж|кроват|[Сс]тул|[Нн]ожка|[Дд]иван|[Кк]ресло|"
     r"[Сс]тол|[Тт]умба|[Кк]омод|[Кк]овёр|[Бб]анкетка|[Зз]еркало|Оборудование и мебель|[Сс]пинка|[Пп]одголовник", FURN),
]


def class_by_name(name, default):
    """Класс элемента по имени потомка; default — класс группы."""
    import re
    for pattern, cls in CHILD_RULES:
        if re.search(pattern, name):
            return cls
    return default


def top_rule(name):
    """Правило для группы верхнего уровня или None, если правила нет."""
    import re
    for rule in TOP_RULES:
        if re.match(rule[0], name):
            return rule
    return None
