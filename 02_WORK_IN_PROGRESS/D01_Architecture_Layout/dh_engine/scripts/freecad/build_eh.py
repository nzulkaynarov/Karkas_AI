"""Модель старого дома (EH) в IFC4: фундамент, пол, стены со слоями, проёмы, окна, двери,
перекрытие, потолок, кровля.

Запуск:  scripts/run.sh python scripts/freecad/build_eh.py
Выход:   model/dream_home.ifc, docs/facts/eh_model.md (только этим скриптом)

Откуда числа: стены и проёмы — таблица плана scripts/freecad/eh_table.csv (формат — plan_table.py);
толщины, слои и отметки — params.py. У каждого значения там записаны статус и источник. Модель
SketchUp в сборке стен не участвует: из неё берётся только форма кровли. Все допущения и список
«предварительных» значений записываются в docs/facts/eh_model.md.
У каждого элемента в IFC записано, из каких размеров он собран, со статусом и источником каждого
(наборы свойств DH_Status и DH_Source). Параметры в этот список попадают сами — по журналу чтений
params.READ, пока идёт сборка элемента (`with used()`), поэтому список не может отстать от кода.
В скрипте нет чисел-размеров, кроме технических допусков проверок.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts"))
sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts", "freecad"))
import dhlib
import numpy as np
import shapely
import shapely.geometry
import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as ue
import ifcopenshell.util.shape as ush

import eh_wall_types as WT
import ifc_kit
import params
import plan_rooms
import plan_table as T
import rects
import sketchup_dae as sd
import standard_rules

P = params.get
BUILDING = "EH"
OUT_IFC = dhlib.staged("model", "dream_home.ifc")      # черновик; на место — только при RESULT: PASS
OUT_MD = dhlib.staged("docs", "facts", "eh_model.md")
LAYER = {"struct": "A-Конструкции", "win": "A-Окна-двери", "roof": "A-Кровля-водосток", "fin": "A-Фасад-отделка"}

BRIEF = "docs/brief.md, «Старый дом»: "
SEED = "docs/facts/eh_table_seed.md: "
UNKNOWN = "Не задан"      # материал элемента, про который не говорил владелец и которого нет в SketchUp
# не размер: материалы модели — цвет на видах (sRGB 0..1) и откуда известно, что материал такой
MATERIALS = {
    "Бетон ЖБИ": ((0.62, 0.62, 0.60), BRIEF + "фундамент из железобетонных блоков; перекрытие — плиты ЖБИ"),
    "Клинец утрамбованный": ((0.70, 0.66, 0.58), BRIEF + "пол — утрамбованный клинец, стяжка с сеткой, тёплый пол, вторая стяжка"),
    "Стяжка": ((0.78, 0.77, 0.74), BRIEF + "пол — утрамбованный клинец, стяжка с сеткой, тёплый пол, вторая стяжка"),
    "Тёплый пол": ((0.85, 0.55, 0.35), BRIEF + "пол — утрамбованный клинец, стяжка с сеткой, тёплый пол, вторая стяжка"),
    "Кирпич": ((0.72, 0.42, 0.32), BRIEF + "стены из стандартного кирпича; какой кирпич — вопрос 2a"),
    "Штукатурка ц/п": ((0.85, 0.78, 0.67), BRIEF + "стены оштукатурены цементно-песчаным раствором снаружи и внутри"),
    "Гипсокартон": ((0.93, 0.93, 0.90), BRIEF + "перегородка санузла из гипсокартонных плит; плиты перекрытия снизу обшиваются гипсокартоном"),
    "Профиль с утеплителем": ((0.95, 0.85, 0.45), BRIEF + "перегородка на каркасе из металлического профиля, между плитами утеплитель"),
    "Рама окна": ((0.216, 0.224, 0.235), SEED + "блоки «Рама + Стеклопакет» модели SketchUp; материал рамы не назван"),
    "Стеклопакет": ((0.60, 0.78, 0.88), BRIEF + "входные двери из термо-стеклопакетов; окна — блоки «Рама + Стеклопакет» модели SketchUp"),
    "Полотно двери": ((0.89, 0.86, 0.80), SEED + "блоки «Дверь» модели SketchUp; материал полотна не назван"),
    UNKNOWN: ((0.55, 0.55, 0.55), "материал неизвестен: docs/brief.md, вопрос 2g (кровля старого дома — существующая или новая, как в SketchUp)"),
}
GLASS_TRANSPARENCY = 0.6     # не размер: прозрачность стеклопакета на видах
MM_PER_M = 1000.0            # не размер: метры IFC → миллиметры
MM3_PER_M3 = 1e9             # не размер: кубические миллиметры → кубические метры
# Допуски проверок — насколько результат в IFC может отличаться от расчёта по таблице плана и params.py
TOL_MM = dhlib.TOL_MM        # допуск сравнения координат и размеров тела, мм — один на все скрипты (dhlib.py)
TOL_SUM_MM = 0.01            # не размер: допуск сравнения сумм параметров между собой, мм
TOL_VOLUME_M3 = 0.001        # не размер: допуск сравнения объёма стены, м3
TOL_OVERLAP_M3 = 1e-6        # не размер: общий объём двух тел меньше этого (1 см3) — касание, а не пересечение


class used:
    """`with used() as u:` — после блока в u.names имена параметров, прочитанных внутри него (без повторов)."""

    def __enter__(self):
        self.mark = len(params.READ)
        return self

    def __exit__(self, *exc):
        self.names = list(dict.fromkeys(params.READ[self.mark:]))


class Elev(dict):
    """Отметки, мм. Чтение отметки засчитывается как чтение всех параметров, из которых она сложена."""

    def __init__(self):
        super().__init__()
        self.made_of = {}

    def put(self, key, formula):
        with used() as u:
            value = formula()
        self.made_of[key] = u.names
        self[key] = value

    def __getitem__(self, key):
        params.READ.extend(self.made_of[key])
        return super().__getitem__(key)


def elevations():
    """Отметки по params, мм: земля, низ и верх фундамента, чистый пол, низ пирога пола, потолок, низ и верх плиты."""
    E_ = Elev()
    E_.put("ground", lambda: P("eh.ground_z"))
    E_.put("found_bottom", lambda: E_["ground"] - P("eh.foundation_depth_below_ground"))
    E_.put("found_top", lambda: E_["ground"] + P("eh.foundation_height_above_ground"))
    E_.put("floor", lambda: E_["found_top"] + P("eh.floor_above_foundation"))
    E_.put("pie_bottom", lambda: E_["floor"] - sum(th for _, th in floor_pie()))
    E_.put("ceiling", lambda: E_["floor"] + P("eh.ceiling_height"))
    E_.put("slab0", lambda: E_["ceiling"] + P("eh.ceiling_gkl_drop"))
    E_.put("slab1", lambda: E_["slab0"] + P("eh.slab_thickness"))
    return E_


def floor_pie():
    """Пирог пола по грунту снизу вверх: [(материал, толщина в мм)]. Порядок слоёв — параметр eh.floor_layers."""
    return [(material, P(thickness)) for material, thickness in P("eh.floor_layers")]


def par_sizes(names):
    """Размеры из params.py для записи в IFC: [(имя параметра, статус, источник)]."""
    return [(n, params.PARAMS[n].status, params.PARAMS[n].source) for n in dict.fromkeys(names)]


def rec_sizes(rec, fields=None, foreign=False):
    """Размеры из записи таблицы плана: [(поле, статус, источник)]. foreign — запись чужая, тогда ключ «запись.поле»."""
    return [((rec.name + "." + f) if foreign else f, c.status, c.source) for f, c in rec.cells.items() if fields is None or f in fields]


def outline_sizes(walls):
    """Размеры, задающие контур дома: координаты наружных стен из таблицы плана."""
    return [x for w in walls if w.outer for x in rec_sizes(w.rec, ("координата",), foreign=True)]


def inner_bounds(walls):
    """Контур по внутренним граням наружных стен, мм: (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = T.outline(walls)
    t_out = max(WT.wall_thickness(w.kind) for w in walls if w.outer)
    return x0 + t_out, y0 + t_out, x1 - t_out, y1 - t_out


def wall_parts(kit, w, z0, z1):
    """Тела слоёв стены. Порядок слоёв — от меньшей координаты поперёк стены к большей."""
    layers = WT.wall_layers(w.kind)     # снаружи внутрь
    x0, y0, x1, y1 = w.rect()
    parts, pos = [], (y0 if w.axis == "x" else x0)
    # Идём от меньшей координаты к большей. Если наружная грань на большей — слои надо перевернуть.
    order = layers[::-1] if w.outer == "+" else layers
    for name, th in order:
        a, b = pos, pos + th
        parts.append((kit.box(x0, a, z0, x1, b, z1) if w.axis == "x" else kit.box(a, y0, z0, b, y1, z1), name))
        pos = b
    return parts


def load_plan():
    """План дома из таблицы: стены с координатами и проёмами. Останавливает сборку, если таблица с нарушениями."""
    records, bad = T.load(BUILDING)
    bad += T.problems(records, BUILDING)
    walls, geo = T.resolve(records, BUILDING, WT.wall_thickness) if not bad else ([], [])
    for b in bad + geo:
        dhlib.log("ТАБЛИЦА:", b)
    dhlib.check(not bad and not geo and walls, "таблица плана %s без нарушений: стен %d, проёмов %d, нарушений %d" % (
        BUILDING, len(walls), sum(len(w.openings) for w in walls), len(bad) + len(geo)))
    if bad or geo or not walls:
        raise ValueError("таблица плана с нарушениями — модель по ней не собирается")
    return records, walls


def wbox(kit, w, a0, a1, c0, c1, z0, z1):
    """Параллелепипед в системе стены: вдоль (a0..a1), поперёк (c0..c1), по высоте (z0..z1)."""
    return kit.box(a0, c0, z0, a1, c1, z1) if w.axis == "x" else kit.box(c0, a0, z0, c1, a1, z1)


GLAZED = ("окно", "входная группа")      # заполнения из рамы со стеклопакетом; остальные двери — полотно
CUT_MARGIN = 5.0     # не размер: тело-вырез проёма выступает за грани стены на столько мм, чтобы вырез был сквозным


def fill_parts(kit, w, o, z0, z1):
    """Тела заполнения проёма (рама по контуру + стекло или полотно). Возвращает [(тело, материал)]."""
    cm = w.c
    a0, a1 = o.a0, o.a1
    if o.fill not in GLAZED:
        lt = P("eh.door_leaf_thickness")
        return [(wbox(kit, w, a0, a1, cm - lt / 2, cm + lt / 2, z0, z1), "Полотно двери")]
    fd, fw, gt = P("eh.window_frame_depth"), P("eh.window_frame_width"), P("eh.glass_thickness")
    f0, f1 = cm - fd / 2, cm + fd / 2
    parts = [(wbox(kit, w, a0, a0 + fw, f0, f1, z0, z1), "Рама окна"),
             (wbox(kit, w, a1 - fw, a1, f0, f1, z0, z1), "Рама окна"),
             (wbox(kit, w, a0 + fw, a1 - fw, f0, f1, z1 - fw, z1), "Рама окна")]
    bottom = z0   # низ рамы; у двери это порог
    parts.append((wbox(kit, w, a0 + fw, a1 - fw, f0, f1, bottom, bottom + fw), "Рама окна"))
    parts.append((wbox(kit, w, a0 + fw, a1 - fw, cm - gt / 2, cm + gt / 2, bottom + fw, z1 - fw), "Стеклопакет"))
    return parts     # деление на створки (импосты) не показано: оно неизвестно — docs/brief.md, вопрос 14


NO_FOOTING = ("перегородка ГКЛ",)      # типы стен, под которыми ленты фундамента нет


def footing_grown(walls):
    """Ленты фундамента до подрезки, мм: ({имя стены: прямоугольник}, {имя стены: прочитанные параметры}).

    Лента — стена в плане, расширенная во все стороны до ширины ленты (если стена уже ленты).
    """
    grown, names = {}, {}
    for w in walls:
        if w.kind in NO_FOOTING:
            continue
        with used() as u:
            t = WT.wall_thickness(w.kind)
            e = (max(P("eh.foundation_width"), t) - t) / 2
        x0, y0, x1, y1 = w.rect()
        grown[w.name], names[w.name] = (x0 - e, y0 - e, x1 + e, y1 + e), u.names
    return grown, names


def footing_rects(walls):
    """Ленты фундамента в плане после подрезки в узлах, мм: ({имя стены: прямоугольник}, {имя стены: параметры}).

    Где стена примыкает к другой, её лента подрезается о ленту той стены, поэтому первой укладывается
    лента стены, к которой примыкают. Ленты не входят друг в друга, а вместе закрывают то же место,
    что и до подрезки (проверяется по объёму).
    """
    grown, names = footing_grown(walls)
    placed, left = {}, [w for w in walls if w.name in grown]
    while left:
        ready = [w for w in left if all(w.rec.get(end) in placed or w.rec.get(end) not in grown for end in T.ENDS)]
        if not ready:
            raise ValueError("Ленты фундамента: стены примыкают друг к другу по кругу: %s" % [w.name for w in left])
        for w in ready:
            placed[w.name] = rects.trim_strip(grown[w.name], w.axis, list(placed.values()))
        left = [w for w in left if w.name not in placed]
    return placed, names


def low_doors(walls):
    """Двери с порогом ниже чистого пола дома: [(стена, проём)]. Под ними в ленте фундамента вырез."""
    return [(w, o) for w in walls for o in w.openings if o.z0 < 0]


def notched(kit, rect, w, doors, E_, z0, z1):
    """Лента фундамента (мм) телами: целая, а под низкой дверью её стены — до порога двери."""
    x0, y0, x1, y1 = rect
    lo, hi = (x0, x1) if w.axis == "x" else (y0, y1)

    def piece(a, b, top):
        return kit.box(a, y0, z0, b, y1, top) if w.axis == "x" else kit.box(x0, a, z0, x1, b, top)

    parts, at = [], lo
    for o in sorted(doors, key=lambda o: o.a0):
        if o.a0 > at:
            parts.append(piece(at, o.a0, z1))
        parts.append(piece(o.a0, o.a1, E_["floor"] + o.z0))
        at = o.a1
    if hi > at:
        parts.append(piece(at, hi, z1))
    return parts


def floor_zones(walls, records):
    """Участки пола между лентами фундамента: [(прямоугольник, уровень пола, мм, Record помещения или None)].

    Участок может лежать под несколькими помещениями; пол у них тогда на одном уровне, иначе — ошибка таблицы.
    """
    recs = T.floor_records(records, BUILDING)
    rooms = plan_rooms.rooms(walls, TOL_MM)
    unknown = sorted(set(recs) - {r.number for r in rooms})
    if unknown:
        raise ValueError("уровень пола записан для помещений, которых по стенам нет: %s" % unknown)
    out = []
    for rect in rects.free_rects(inner_bounds(walls), list(footing_rects(walls)[0].values())):
        zone = shapely.box(*rect)
        over = [r for r in rooms if r.shape.intersection(zone).area > TOL_MM * zone.length]
        levels = {T.floor_level(records, BUILDING, r.number) for r in over}
        if len(levels) > 1:
            raise ValueError("под помещениями %s один участок пола, а уровни в таблице разные: %s" % ([r.number for r in over], sorted(levels)))
        out.append((rect, levels.pop() if levels else 0.0, next((recs[r.number] for r in over if r.number in recs), None)))
    return out


def build_base(kit, walls, E_, records):
    """Фундамент и пол по грунту. Возвращает внутренний контур (мм) и число элементов."""
    strips, strip_params = footing_rects(walls)
    for w in walls:
        if w.name not in strips:
            continue
        doors = [o for q, o in low_doors(walls) if q is w]
        with used() as u:
            bodies = notched(kit, strips[w.name], w, doors, E_, E_["found_bottom"], E_["found_top"])
        kit.element("IfcFooting", kit.name_for("EH_F0", "Footing"),
                    "Ленточный фундамент из блоков ЖБИ под стеной (размеры предварительно)",
                    [(body, "Бетон ЖБИ") for body in bodies], storey="F0", predefined="STRIP_FOOTING", layer=LAYER["struct"],
                    sizes=rec_sizes(w.rec, foreign=True) + par_sizes(strip_params[w.name] + u.names)
                    + [x for o in doors for x in rec_sizes(o.rec, ("привязка", "ширина", "низ"), foreign=True)])
    with used() as u:
        inner = inner_bounds(walls)
        zones = floor_zones(walls, records)      # пол лежит между лентами фундамента
        pie = floor_pie()
        z, parts = E_["pie_bottom"], []
        for name, th in pie:
            parts += [(kit.box(r[0], r[1], z + level, r[2], r[3], z + level + th), name) for r, level, _ in zones]
            z += th
    kit.element("IfcSlab", "EH_E1_Slab_01",
                "Пол по грунту между лентами фундамента: клинец, стяжка с сеткой, тёплый пол, стяжка (толщины предварительно)",
                parts, storey="E1", predefined="BASESLAB", layer=LAYER["struct"],
                sizes=outline_sizes(walls) + par_sizes(u.names)
                + [x for _, _, rec in zones if rec for x in rec_sizes(rec, foreign=True)], layer_set=pie)
    return inner, len(strips) + 1


WALL_DESC = {
    "несущая": "Несущая стена: штукатурка ц/п, кирпич 1,5, штукатурка (толщины предварительно)",
    "перегородка": "Перегородка в пол-кирпича со штукатуркой (тип — допущение)",
    "перегородка котельной": "Перегородка котельная — санузел: пол-кирпича со штукатуркой",
    "перегородка ГКЛ": "Перегородка санузла мастер-спальни: ГКЛ на металлическом профиле с утеплителем",
}
# Типы окон и дверей: класс типа, слово в имени, марка на чертеже (docs/standard.md, раздел 4)
FILL_TYPE = {"Window": ("IfcWindowType", "WINDOW", "ОК"), "Door": ("IfcDoorType", "DOOR", "ДВ")}
COMMON = {"IfcWindow": "Pset_WindowCommon", "IfcDoor": "Pset_DoorCommon"}


def fill_type(kit, o, types):
    """Тип окна или двери: один на одинаковые вид, ширину и высоту. types — уже созданные: ключ → тип."""
    word = T.FILLS[o.fill]
    key = (o.fill, round(o.a1 - o.a0), round(o.z1 - o.z0))
    if key not in types:
        ifc_class, predefined, mark = FILL_TYPE[word]
        n = sum(1 for k in types if T.FILLS[k[0]] == word) + 1
        types[key] = kit.type(ifc_class, "EH_%sType_%02d" % (word, n), "%s %d × %d мм (ширина × высота)" % (o.fill, key[1], key[2]),
                              predefined, o.fill, "%s-%d" % (mark, n))
    return types[key]


FILL_DESC = {"окно": "Окно, ", "входная группа": "Входная группа из термо-стеклопакетов, ", "дверь наружная": "Наружная дверь, ",
             "дверь межкомнатная": "Межкомнатная дверь, "}


def size_text(o):
    return "ширина %d, высота %d (по таблице плана; пока нет замера — предварительно)" % (round(o.a1 - o.a0), round(o.z1 - o.z0))


def build_openings(kit, ent, w, E_, info, types):
    """Проёмы стены и их заполнение — как записано в таблице плана. types — типы окон и дверей, общие на весь дом."""
    for o in w.openings:
        with used() as u:
            z0, z1 = E_["floor"] + o.z0, E_["floor"] + o.z1
        half = w.t / 2.0 + CUT_MARGIN
        box = ((o.a0, w.c - half, z0, o.a1, w.c + half, z1) if w.axis == "x"
               else (w.c - half, o.a0, z0, w.c + half, o.a1, z1))
        o.entity = kit.opening(ent, o.name, box, "Проём в стене %s: %s" % (w.name, size_text(o)),
                               sizes=rec_sizes(o.rec) + par_sizes(u.names))
        o.filling = None
        if o.element is None:
            info["passages"] += 1
            continue
        ifc_class = "IfcWindow" if o.fill == "окно" else "IfcDoor"
        with used() as uf:
            parts = fill_parts(kit, w, o, z0, z1)
        o.filling = kit.element(ifc_class, o.element, FILL_DESC[o.fill] + size_text(o), parts, storey="E1",
                                predefined="WINDOW" if o.fill == "окно" else "DOOR", layer=LAYER["win"],
                                sizes=rec_sizes(o.rec) + par_sizes(u.names + uf.names))
        o.filling.OverallWidth, o.filling.OverallHeight = (o.a1 - o.a0) * ifc_kit.M, (o.z1 - o.z0) * ifc_kit.M
        kit.assign_type([o.filling], fill_type(kit, o, types))
        kit.common(o.filling, COMMON[ifc_class], {"IsExternal": w.outer is not None})
        info["windows" if o.fill == "окно" else "doors"] += 1
        kit.fill(o.entity, o.filling)
        info["elements"] += 1


def build_walls(kit, walls, E_, info):
    wall_types, fill_types = {}, {}
    for w in walls:
        with used() as u:
            layers = WT.wall_layers(w.kind)
            layers = layers[::-1] if w.outer == "+" else layers
            parts = wall_parts(kit, w, E_["floor"], E_["slab0"])
        w.entity = kit.element("IfcWall", w.name, WALL_DESC[w.kind], parts, storey="E1",
                               predefined="SOLIDWALL" if w.kind == "несущая" else "PARTITIONING", layer=LAYER["struct"],
                               sizes=rec_sizes(w.rec) + par_sizes(u.names), layer_set=layers, layer_offset=-w.t / 2.0)
        kit.axis(w.entity, *wall_axis(w))
        info["elements"] += 1
        if w.kind not in wall_types:
            wall_types[w.kind] = kit.type("IfcWallType", "EH_WallType_%02d" % (len(wall_types) + 1), WALL_DESC[w.kind],
                                          "SOLIDWALL" if w.kind == "несущая" else "PARTITIONING", w.kind)
        kit.assign_type([w.entity], wall_types[w.kind])
        kit.common(w.entity, "Pset_WallCommon", {"IsExternal": w.outer is not None, "LoadBearing": w.kind == "несущая"})
        build_openings(kit, w.entity, w, E_, info, fill_types)


def wall_axis(w):
    """Ось стены в плане: середина толщины от начала до конца стены, мм. Слои стены отсчитаны от неё."""
    if w.axis == "x":
        return (w.a0, w.c), (w.a1, w.c)
    return (w.c, w.a0), (w.c, w.a1)


def space_name(room):
    return "EH_E1_Space_%02d" % room.number


def build_spaces(kit, walls, E_, info, records):
    """Помещения (IfcSpace): контур — по стенам таблицы плана (plan_rooms.py), высота — от своего чистого пола до потолка."""
    levels = T.floor_records(records, BUILDING)
    rooms = plan_rooms.rooms(walls, TOL_MM)
    names = P("eh.room_names")
    dhlib.check(len(rooms) == len(names), "помещений по стенам %d, названий у владельца %d" % (len(rooms), len(names)))
    for room in rooms:
        dhlib.check(not room.shape.interiors, "помещение %d без внутренних контуров" % room.number)
        ring = list(shapely.geometry.polygon.orient(room.shape, 1.0).exterior.coords)[:-1]
        sp = kit.space(space_name(room), names[room.number - 1],
                       "Помещение %d: %s. Контур — по стенам таблицы плана, название — %s" % (
                           room.number, names[room.number - 1], params.PARAMS["eh.room_names"].source),
                       ring, E_["floor"] + T.floor_level(records, BUILDING, room.number), E_["ceiling"], "E1")
        own = rec_sizes(levels[room.number]) if room.number in levels else []
        kit.put_sizes(sp, own + par_sizes(["eh.room_names", "eh.ceiling_height"]))
    info["rooms"] = rooms


def build_top(kit, walls, E_, info):
    """Плита перекрытия и подвесной потолок из гипсокартона."""
    x0, y0, x1, y1 = T.outline(walls)
    with used() as u:
        body = kit.box(x0, y0, E_["slab0"], x1, y1, E_["slab1"])
    kit.element("IfcSlab", "EH_E1_Slab_02", "Перекрытие: плита ЖБИ (толщина предварительно)",
                [(body, "Бетон ЖБИ")], storey="E1",
                predefined="FLOOR", layer=LAYER["struct"], sizes=outline_sizes(walls) + par_sizes(u.names))
    with used() as u:
        between = rects.free_rects(inner_bounds(walls), [w.rect() for w in walls])      # потолок — между стенами, а не сквозь них
        z0, z1 = E_["ceiling"], E_["ceiling"] + P("eh.gkl_sheet_thickness")
        parts = [(kit.box(r[0], r[1], z0, r[2], r[3], z1), "Гипсокартон") for r in between]
    kit.element("IfcCovering", "EH_E1_Ceiling_01", "Потолок из гипсокартона между стенами (расстояние от плиты предварительно)",
                parts,
                storey="E1", predefined="CEILING", layer=LAYER["fin"], sizes=outline_sizes(walls) + par_sizes(u.names))
    info["elements"] += 2


ROOF_GROUP = "Старый дом: вальмовая кровля"     # группа SketchUp, из которой берётся форма кровли
ROOF_SHAPE = ("форма", "sketchup", "reference/exports/yangibazar.dae, группа «%s»" % ROOF_GROUP)


def build_roof(kit, m, names, E_, info):
    """Кровля старого дома: оболочка вальмовой кровли, кирпичное повышение и подшивка свесов — из SketchUp.

    Форма кровли — замысел из SketchUp (статус `sketchup`); целиком сдвинута по высоте так, чтобы
    её основание легло на верх новой плиты перекрытия (сдвиг dz = верх плиты − eh.sketchup_wall_top_z).
    """
    with used() as u:
        dz = E_["slab1"] - P("eh.sketchup_wall_top_z")
    top = [t for t in m.root.children if names.get(t.name, t.name).startswith(ROOF_GROUP)][0]
    sizes = [ROOF_SHAPE] + par_sizes(u.names)
    world = m.root.matrix @ top.matrix
    made = {"sketchup_ztop": None, "dz": dz, "triangles": 0}

    def shifted(t):
        t = t.copy()
        t[:, :, 2] += dz
        return t

    own, own_m = sd.node_tris(m, top, m.root.matrix, own_only=True)
    own, own_m, _, _ = sd.dedup(own, own_m)
    kit.element("IfcRoof", "EH_R_Roof_01", "Вальмовая кровля, форма из SketchUp (замысел), поставлена на отметку плиты; материал не задан",
                [(kit.mesh(shifted(own)), UNKNOWN)], storey="R", predefined="HIP_ROOF", layer=LAYER["roof"], sizes=sizes)
    made["triangles"] += len(own)
    made["sketchup_ztop"] = float(own[:, :, 2].max())      # конёк в SketchUp, до сдвига
    info["elements"] += 1
    for ch in top.children:
        nm = names.get(ch.name, ch.name)
        t, mt = sd.node_tris(m, ch, world)
        if not len(t):
            continue
        t, mt, _, _ = sd.dedup(t, mt)
        if nm.startswith("Кирпичное повышение"):
            kit.element("IfcWall", kit.name_for("EH_R", "Wall"), "Кирпичное повышение стены под кровлей, из SketchUp (размеры предварительно); материал не задан",
                        [(kit.mesh(shifted(t)), UNKNOWN)], storey="R", predefined="PARAPET", layer=LAYER["struct"], sizes=sizes)
        elif nm.startswith("Подшивка"):
            kit.element("IfcCovering", kit.name_for("EH_R", "Soffit"), "Подшивка свеса кровли, из SketchUp (размеры предварительно); материал не задан",
                        [(kit.mesh(shifted(t)), UNKNOWN)], storey="R", predefined="CEILING", layer=LAYER["roof"], sizes=sizes)
        else:
            continue
        info["elements"] += 1
        made["triangles"] += len(t)
    return made


def make_model():
    failed, n = rects.self_test()
    dhlib.check(not failed, "функции прямоугольников и ящиков испытаны на маленьких примерах: %d, не прошло %d (%s)" % (n, len(failed), failed[:2] or "—"))
    E_ = elevations()
    records, walls = load_plan()
    m = sd.load(dhlib.path("reference", "exports", "yangibazar.dae"))       # из SketchUp — только кровля
    names = sd.original_names(dhlib.path("reference", "exports", "yangibazar.glb"))
    kit = ifc_kit.Kit("Янгибазар: старый дом")
    kit.structure("ST", "Участок", "EH", "Старый дом",
                  [("F0", "Фундамент", E_["found_bottom"]), ("E1", "1 этаж", E_["floor"]), ("R", "Кровля", E_["slab1"])])
    for name, (rgb, source) in MATERIALS.items():
        kit.material(name, rgb, GLASS_TRANSPARENCY if name == "Стеклопакет" else 0.0, source=source)
    info = {"windows": 0, "doors": 0, "passages": 0, "elements": 0}
    inner, n = build_base(kit, walls, E_, records)
    info["elements"] += n
    build_walls(kit, walls, E_, info)
    build_spaces(kit, walls, E_, info, records)
    build_top(kit, walls, E_, info)
    roof = build_roof(kit, m, names, E_, info)
    info.update(inner=inner, roof=roof, E=E_, nwalls=len(walls), records=records, read=set(params.READ))
    kit.save(OUT_IFC)
    return kit, walls, info


def kind_of(el):
    """Вид элемента словами таблицы плана («несущая», «окно», «входная группа»): записан у его типа. None — типа нет."""
    t = ue.get_type(el)
    return t.ElementType if t is not None else None


def extent(st, entity):
    """Габарит элемента IFC в миллиметрах: (минимумы x, y, z), (максимумы), геометрия."""
    shape = ifcopenshell.geom.create_shape(st, entity)
    v = np.array(shape.geometry.verts).reshape(-1, 3) * MM_PER_M      # не размер: три координаты точки
    return v.min(0), v.max(0), shape.geometry


def verify(kit, walls, info):
    """Проверки модели на записанном файле: ожидаемые числа берутся из таблицы плана и params.py, а не из результата.
    Правила оформления здесь не записаны: те, что не требуют Blender, вызываются из модуля standard_rules.py (первая
    проверка ниже — ворота в model/), остальные (docs/standard.ids) проверяет scripts/blender/check_standard.py."""
    g = ifcopenshell.open(OUT_IFC)
    E_ = info["E"]
    off = standard_rules.problems(g, os.path.basename(OUT_IFC))
    dhlib.check(not off, "файл соответствует правилам стандарта вне IDS — иначе в model/ он не попадёт: правил %d, нарушений %d (%s)" % (
        len(standard_rules.RULES), len(off), off[:3] or "—"))
    prods = g.by_type("IfcElement")
    real = [p for p in prods if not p.is_a("IfcOpeningElement")]
    used_by = {}                                             # материал → элементы, в которых он есть
    for p in real:
        for m in ue.get_materials(p):
            used_by.setdefault(m.Name, set()).add(p.Name)
    in_file = {m.Name: m.Description for m in g.by_type("IfcMaterial")}
    wrong = [n for n, d in in_file.items() if n not in MATERIALS or d != MATERIALS[n][1] or n not in used_by]
    dhlib.check(not wrong and set(in_file) == set(MATERIALS), "у каждого материала в IFC записан источник, и каждый материал чем-то занят (материалов %d, нарушений %d: %s)" % (
        len(in_file), len(wrong), wrong or "—"))
    roof_names = {p.Name for p in real if ue.get_container(p).Name == "EH_R"}
    dhlib.check(used_by.get(UNKNOWN) == roof_names and roof_names, "материал «%s» — у элементов кровли и только у них (%d)" % (UNKNOWN, len(roof_names)))
    info["materials"] = [(n, in_file[n], len(used_by[n])) for n in MATERIALS if n in used_by]
    # Высота потолка в чистоте — главный размер, который назвал владелец
    dhlib.check_close(E_["ceiling"] - E_["floor"], P("eh.ceiling_height"), TOL_MM, "потолок в чистоте, мм")
    by_name = {p.Name: p for p in prods}
    st = ifcopenshell.geom.settings()
    c_lo, _, _ = extent(st, by_name["EH_E1_Ceiling_01"])
    _, s_hi, _ = extent(st, by_name["EH_E1_Slab_01"])
    dhlib.check_close(c_lo[2] - s_hi[2], P("eh.ceiling_height"), TOL_MM, "в IFC: от верха пола до низа потолка, мм")

    # Фундамент: от земли вниз на глубину заложения и вверх на высоту цоколя
    foot = [extent(st, p) for p in g.by_type("IfcFooting")]
    dhlib.check_close(min(lo[2] for lo, _, _ in foot), P("eh.ground_z") - P("eh.foundation_depth_below_ground"), TOL_MM,
                      "в IFC: низ фундамента = земля − глубина заложения, мм")
    dhlib.check_close(max(hi[2] for _, hi, _ in foot), P("eh.ground_z") + P("eh.foundation_height_above_ground"), TOL_MM,
                      "в IFC: верх фундамента = земля + высота над землёй, мм")
    # Стены: в файле те же стены, что в таблице; габарит и объём каждой — по таблице и params.py
    floor, slab0 = E_["floor"], E_["slab0"]
    openings = [o for w in walls for o in w.openings]
    in_ifc = sorted(p.Name for p in g.by_type("IfcWall") if ue.get_container(p).Name == "EH_E1")
    dhlib.check(in_ifc == sorted(w.name for w in walls), "стены 1 этажа в IFC — те же, что в таблице плана (%d)" % len(walls))
    wrong = []
    for w in walls:
        lo, hi, geo = extent(st, by_name[w.name])
        x0, y0, x1, y1 = w.rect()
        if max(abs(lo[0] - x0), abs(lo[1] - y0), abs(hi[0] - x1), abs(hi[1] - y1), abs(lo[2] - floor), abs(hi[2] - slab0)) > TOL_MM:
            wrong.append("%s: габарит" % w.name)
        if abs(w.t - WT.wall_thickness(w.kind)) > TOL_SUM_MM or abs(sum(t for _, t in WT.wall_layers(w.kind)) - (hi - lo)[1 if w.axis == "x" else 0]) > TOL_MM:
            wrong.append("%s: толщина" % w.name)
        solid = (w.a1 - w.a0) * w.t * (slab0 - floor) / MM3_PER_M3
        holes = sum((o.a1 - o.a0) * w.t * (o.z1 - max(o.z0, 0)) for o in w.openings) / MM3_PER_M3      # ниже пола — уже не стена, а фундамент
        if abs(ush.get_volume(geo) - (solid - holes)) > TOL_VOLUME_M3:
            wrong.append("%s: объём %.3f м3, а по таблице %.3f − %.3f" % (w.name, ush.get_volume(geo), solid, holes))
    dhlib.check(not wrong, "габарит, толщина и объём каждой стены — как по таблице, проёмы вычтены (стен %d, расхождений %d: %s)" % (
        len(walls), len(wrong), wrong[:3]))
    check_axes_and_layers(by_name, walls)
    check_spaces(g, st, info, E_)

    # Проёмы, окна и двери: в файле ровно то, что в таблице, и там же
    ops = g.by_type("IfcOpeningElement")
    dhlib.check(sorted(o.Name for o in ops) == sorted(o.name for o in openings), "проёмы в IFC — те же, что в таблице плана (%d)" % len(openings))
    dhlib.check(all(o.VoidsElements and o.VoidsElements[0].RelatingBuildingElement.Name == T.wall_of(o.Name) for o in ops),
                "каждый проём вырезает свою стену (%d)" % len(ops))
    filled = {o.Name: o.HasFillings[0].RelatedBuildingElement.Name for o in ops if o.HasFillings}
    dhlib.check(filled == {o.name: o.element for o in openings if o.element},
                "каждый проём заполнен тем, что записано в таблице (заполнено %d, без заполнения %d)" % (len(filled), len(ops) - len(filled)))
    count = {f: sum(o.fill == f for o in openings) for f in T.FILLS}
    dhlib.check(len(g.by_type("IfcWindow")) == count["окно"] and len(g.by_type("IfcDoor")) == sum(count[f] for f in T.FILLS if T.FILLS[f] == "Door"),
                "окон в IFC %d и дверей %d — как в таблице" % (len(g.by_type("IfcWindow")), len(g.by_type("IfcDoor"))))
    wrong = []
    for w in walls:
        for o in w.openings:
            if o.element is None:
                continue
            lo, hi, _ = extent(st, by_name[o.element])
            k = 0 if w.axis == "x" else 1
            if max(abs(lo[k] - o.a0), abs(hi[k] - o.a1), abs(lo[2] - (floor + o.z0)), abs(hi[2] - (floor + o.z1))) > TOL_MM:
                wrong.append(o.element)
    dhlib.check(not wrong, "окна и двери стоят там, где записано в таблице: положение, ширина, низ, высота (расхождений %d: %s)" % (len(wrong), wrong[:4]))
    too_high = [o.name for o in openings if floor + o.z1 > slab0]
    dhlib.check(not too_high, "проёмы не выше низа плиты перекрытия (выше %d: %s)" % (len(too_high), too_high[:3]))
    # Вид стены и заполнения записан у типа элемента (ElementType) — по нему, а не по тексту описания, их находят ведомости и проверки
    kinds = {w.name: w.kind for w in walls}
    kinds.update({o.element: o.fill for o in openings if o.element})
    wrong = [n for n, kind in kinds.items() if kind_of(by_name[n]) != kind]
    dhlib.check(not wrong, "вид каждой стены, окна и двери записан в IFC у типа элемента, как в таблице плана (элементов %d, расхождений %d: %s)" % (
        len(kinds), len(wrong), wrong[:3] or "—"))
    # Владелец назвал две входные двери из термо-стеклопакетов (главный вход и со стороны кухни)
    glass_doors = [d for d in g.by_type("IfcDoor") if kind_of(d) == "входная группа"]
    dhlib.check(len(glass_doors) == count["входная группа"] == len(P("eh.entrance_doors")),
                "входных групп из термо-стеклопакетов в IFC %d, в таблице %d, владелец назвал %d" % (
                    len(glass_doors), count["входная группа"], len(P("eh.entrance_doors"))))
    # Кровля встала на плиту
    _, r_hi, _ = extent(st, by_name["EH_R_Roof_01"])
    on_roof = [p for p in real if ue.get_container(p).Name == "EH_R"]      # кровля, кирпичное повышение под ней, подшивка свесов
    dhlib.check_close(min(extent(st, p)[0][2] for p in on_roof), E_["slab1"], TOL_MM,
                      "в IFC: низ элементов кровли (%d, с кирпичным повышением) стоит на верхе плиты, мм" % len(on_roof))
    dhlib.check_close(r_hi[2], info["roof"]["sketchup_ztop"] + E_["slab1"] - P("eh.sketchup_wall_top_z"), TOL_MM,
                      "в IFC: конёк = конёк SketchUp + сдвиг верха стен, мм")
    info["roof"]["roof_ztop"] = float(r_hi[2])
    # Контур дома: габарит стен 1 этажа, прочитанный из IFC, — тот же, что по таблице плана. С моделью SketchUp
    # здесь ничего не сверяется: таблицу правят замеры, а что дал SketchUp — записано в docs/facts/eh_table_seed.md
    boxes = [extent(st, by_name[w.name]) for w in walls]
    got = (min(lo[0] for lo, _, _ in boxes), min(lo[1] for lo, _, _ in boxes), max(hi[0] for _, hi, _ in boxes), max(hi[1] for _, hi, _ in boxes))
    for side, value, want in zip(("X от", "Y от", "X до", "Y до"), got, T.outline(walls)):
        dhlib.check_close(float(value), want, TOL_MM, "в IFC: наружная грань стен, %s — по таблице плана, мм" % side)
    info["schedule"] = check_schedule(g, st, by_name, walls)
    info["sizes"] = check_sizes(g, walls, info)
    check_bodies(g, real)
    check_volumes(g, st, by_name, walls, E_)
    check_low_doors(st, by_name, walls, info, E_)
    return g


def check_low_doors(st, by_name, walls, info, E_):
    """Дверь ниже пола дома: порог не ниже пола помещения за ней и под ней в фундаменте вырез до порога."""
    wrong = []
    for w, o in low_doors(walls):
        near = [r for r in info["rooms"] if shapely.box(*opening_plan(w, o)).buffer(TOL_MM).intersects(r.shape)]
        floors = [T.floor_level(info["records"], BUILDING, r.number) for r in near]
        if not floors or o.z0 < min(floors) - TOL_MM:
            wrong.append("%s: порог %s, пол за дверью %s" % (o.name, T.fmt(o.z0), floors))
    names = [w.name + ": " + T.fmt(o.z0) for w, o in low_doors(walls)]
    dhlib.check(not wrong, "двери ниже пола дома: порог не ниже пола помещения за дверью (дверей %d, нарушений %d: %s)" % (len(names), len(wrong), wrong[:2] or names or "—"))


def opening_plan(w, o):
    """Просвет проёма в плане на всю толщину стены, мм: (x0, y0, x1, y1)."""
    h = w.t / 2.0
    return (o.a0, w.c - h, o.a1, w.c + h) if w.axis == "x" else (w.c - h, o.a0, w.c + h, o.a1)


def check_axes_and_layers(by_name, walls):
    """Ось каждой стены — середина её толщины по таблице плана; слои привязаны к оси и в сумме дают толщину."""
    wrong = []
    for w in walls:
        el = by_name[w.name]
        axes = [r for r in el.Representation.Representations if r.RepresentationIdentifier == "Axis"]
        if len(axes) != 1:
            wrong.append("%s: осей %d" % (w.name, len(axes)))
            continue
        pts = [tuple(c * MM_PER_M for c in p.Coordinates) for p in axes[0].Items[0].Points]
        if len(pts) != 2 or max(abs(a - b) for p, q in zip(pts, wall_axis(w)) for a, b in zip(p, q)) > TOL_MM:
            wrong.append("%s: ось %s" % (w.name, pts))
        usage = ue.get_material(el, should_skip_usage=False)
        if usage is None or not usage.is_a("IfcMaterialLayerSetUsage"):
            wrong.append("%s: слои не привязаны к оси" % w.name)
            continue
        layers = usage.ForLayerSet.MaterialLayers
        total = sum(ly.LayerThickness for ly in layers) * MM_PER_M
        want = WT.wall_layers(w.kind)
        want = want[::-1] if w.outer == "+" else want
        if abs(total - w.t) > TOL_MM or abs(usage.OffsetFromReferenceLine * MM_PER_M + w.t / 2.0) > TOL_MM:
            wrong.append("%s: толщина слоёв %.1f, сдвиг %.1f" % (w.name, total, usage.OffsetFromReferenceLine * MM_PER_M))
        if [ly.Material.Name for ly in layers] != [n for n, _ in want]:
            wrong.append("%s: порядок слоёв" % w.name)
    dhlib.check(not wrong, "у каждой стены ось по середине толщины, слои привязаны к оси и в сумме дают толщину (стен %d, расхождений %d: %s)" % (
        len(walls), len(wrong), wrong[:3] or "—"))


def check_spaces(g, st, info, E_):
    """Помещения в IFC — те же, что по стенам таблицы плана: номер, название владельца, площадь, высота в чистоте."""
    rooms, names = info["rooms"], P("eh.room_names")
    spaces = {s.Name: s for s in g.by_type("IfcSpace")}
    dhlib.check(sorted(spaces) == sorted(space_name(r) for r in rooms),
                "помещения в IFC — те же, что по стенам таблицы плана (%d)" % len(rooms))
    wrong = []
    for room in rooms:
        sp = spaces[space_name(room)]
        lo, hi, geo = extent(st, sp)
        area = ush.get_volume(geo) * MM3_PER_M3 / (hi[2] - lo[2])
        if sp.LongName != names[room.number - 1]:
            wrong.append("%s: название %s" % (sp.Name, sp.LongName))
        if abs(area - room.area) > TOL_MM * room.shape.length:
            wrong.append("%s: площадь %.0f, а по плану %.0f мм2" % (sp.Name, area, room.area))
        level = T.floor_level(info["records"], BUILDING, room.number)
        if abs(lo[2] - E_["floor"] - level) > TOL_MM or abs(hi[2] - E_["ceiling"]) > TOL_MM:
            wrong.append("%s: высота" % sp.Name)
        if not sp.Decomposes or sp.Decomposes[0].RelatingObject.Name != "EH_E1":
            wrong.append("%s: не в этаже EH_E1" % sp.Name)
    dhlib.check(not wrong, "у каждого помещения название владельца, площадь по плану и высота от пола до потолка (помещений %d, расхождений %d: %s)" % (
        len(rooms), len(wrong), wrong[:3] or "—"))


def check_volumes(g, st, by_name, walls, E_):
    """Объёмы фундамента, пола и потолка в IFC равны расчёту по таблице плана и params.py.

    Расчёт идёт от площадей, а не от того, как сборка нарезала тела: лента — стена, расширенная до ширины
    ленты; пол — внутренний контур без лент; потолок — внутренний контур без стен.
    """
    def volume(el):
        return ush.get_volume(extent(st, el)[2])

    inner = inner_bounds(walls)
    grown = list(footing_grown(walls)[0].values())
    strips_m3 = rects.union_area(grown) * (E_["found_top"] - E_["found_bottom"]) / MM3_PER_M3
    by_wall = footing_grown(walls)[0]
    for w, o in low_doors(walls):      # вырезы под низкими дверями: ширина двери × ширина ленты × от порога до верха ленты
        x0, y0, x1, y1 = by_wall[w.name]
        wide = (y1 - y0) if w.axis == "x" else (x1 - x0)
        strips_m3 -= (o.a1 - o.a0) * wide * (E_["found_top"] - E_["floor"] - o.z0) / MM3_PER_M3
    dhlib.check_close(sum(volume(p) for p in g.by_type("IfcFooting")), strips_m3, TOL_VOLUME_M3,
                      "объём лент фундамента = площадь лент без двойного счёта в узлах × высота − вырезы под низкими дверями, м3")
    pie = sum(th for _, th in floor_pie())
    floor_m3 = (rects.area(inner) - rects.union_area([c for c in (rects.clip(r, inner) for r in grown) if c])) * pie / MM3_PER_M3
    dhlib.check_close(volume(by_name["EH_E1_Slab_01"]), floor_m3, TOL_VOLUME_M3, "объём пола по грунту = (внутренний контур − ленты) × толщина пирога, м3")
    under_walls = rects.union_area([c for c in (rects.clip(w.rect(), inner) for w in walls) if c])
    ceiling_m3 = (rects.area(inner) - under_walls) * P("eh.gkl_sheet_thickness") / MM3_PER_M3
    dhlib.check_close(volume(by_name["EH_E1_Ceiling_01"]), ceiling_m3, TOL_VOLUME_M3, "объём потолка = (внутренний контур − стены) × толщина листа, м3")


def ifc_boxes(el):
    """Тело элемента в IFC как ящики, мм: [(x0, y0, z0, x1, y1, z1)]. None — тело не из ящиков (сетка из SketchUp)."""
    out = []
    for rep in el.Representation.Representations:
        if rep.RepresentationIdentifier != "Body":       # ось стены — линия, а не тело
            continue
        for item in rep.Items:
            if not item.is_a("IfcExtrudedAreaSolid") or not item.SweptArea.is_a("IfcRectangleProfileDef"):
                return None
            cx, cy = item.SweptArea.Position.Location.Coordinates
            dx, dy = item.SweptArea.XDim, item.SweptArea.YDim
            z0 = item.Position.Location.Coordinates[2]
            out.append(tuple(v * MM_PER_M for v in (cx - dx / 2, cy - dy / 2, z0, cx + dx / 2, cy + dy / 2, z0 + item.Depth)))
    return out


def check_bodies(g, real):
    """Никакие два тела модели не входят друг в друга. Тело — ящики элемента без его проёмов, как записано в IFC."""
    solid, meshes = {}, []
    for p in real:
        plus = ifc_boxes(p)
        if plus is None:
            meshes.append(p.Name)
            continue
        minus = [b for rel in p.HasOpenings for b in ifc_boxes(rel.RelatedOpeningElement)]
        solid[p.Name] = (plus, minus)
    names = sorted(solid)
    clash = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = rects.common_volume(solid[a][0], solid[a][1], solid[b][0], solid[b][1]) / MM3_PER_M3
            if v > TOL_OVERLAP_M3:
                clash.append((v, a, b))
    clash.sort(reverse=True)
    for v, a, b in clash:
        dhlib.log("ПЕРЕСЕЧЕНИЕ:", "%s × %s — %.3f м3" % (a, b, v))
    dhlib.check(not clash and len(names) > 1, "тела не входят друг в друга: тел из ящиков %d, пар %d, пересечений %d на %.2f м3 (%s); сеток из SketchUp без проверки %d" % (
        len(names), len(names) * (len(names) - 1) // 2, len(clash), sum(c[0] for c in clash),
        "; ".join("%s × %s" % c[1:] for c in clash[:2]) or "—", len(meshes)))


def opening_schedule(g, st):
    """Ведомость окон и дверей только по файлу IFC, без чтения описаний: список строк-словарей, по одной на элемент.

    Марка и вид — у типа элемента, ширина и высота — в атрибутах, стена — через проём, низ — от отметки этажа,
    «наружная» — стандартное свойство, статусы размеров — набор DH_Status.
    """
    rows = []
    for el in g.by_type("IfcWindow") + g.by_type("IfcDoor"):
        t = ue.get_type(el)
        storey = el.ContainedInStructure[0].RelatingStructure if el.ContainedInStructure else None
        psets = ue.get_psets(el)
        common = psets.get(COMMON[el.is_a()], {})
        status = psets.get("DH_Status", {})
        rows.append({
            "name": el.Name, "type": t.Name if t else None, "mark": t.Tag if t else None, "kind": t.ElementType if t else None,
            "width": el.OverallWidth * MM_PER_M if el.OverallWidth else None,
            "height": el.OverallHeight * MM_PER_M if el.OverallHeight else None,
            "wall": el.FillsVoids[0].RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement.Name,
            "storey": storey.Name if storey else None,
            "sill": extent(st, el)[0][2] - storey.Elevation * MM_PER_M if storey else None,
            "external": common.get("IsExternal"),
            "status": sorted({status.get(k) for k in ("ширина", "высота", "низ")} - {None}, key=params.STATUSES.index),
        })
    return sorted(rows, key=lambda r: r["name"])


def check_schedule(g, st, by_name, walls):
    """Сведения для ведомостей и чертежей записаны в IFC и совпадают с таблицей плана. Возвращает ведомость окон и дверей."""
    rows = opening_schedule(g, st)
    plan = {o.element: (o, w) for w in walls for o in w.openings if o.element}
    off = [r["name"] for r in rows if r["storey"] != "EH_E1"]
    dhlib.check(not off and len(rows) == len(plan), "у каждого окна и двери своя привязка к этажу (окон и дверей %d, без привязки %d: %s)" % (
        len(rows), len(off), off[:3] or "—"))
    wrong = [r["name"] for r in rows if r["width"] is None or r["height"] is None
             or abs(r["width"] - (plan[r["name"]][0].a1 - plan[r["name"]][0].a0)) > TOL_SUM_MM
             or abs(r["height"] - (plan[r["name"]][0].z1 - plan[r["name"]][0].z0)) > TOL_SUM_MM]
    dhlib.check(not wrong, "ширина и высота каждого окна и двери записаны в атрибутах IFC, как в таблице плана (расхождений %d: %s)" % (
        len(wrong), wrong[:3] or "—"))
    low = [r["name"] for r in rows if r["sill"] is None or abs(r["sill"] - plan[r["name"]][0].z0) > TOL_MM]
    dhlib.check(not low, "низ каждого окна и двери над отметкой этажа в IFC — как в таблице плана (расхождений %d: %s)" % (len(low), low[:3] or "—"))
    # Типы: одинаковые вид, ширина и высота — один тип; разные — разные; у каждого типа своя марка
    by_key, by_type = {}, {}
    for r in rows:
        o = plan[r["name"]][0]
        key = (o.fill, round(o.a1 - o.a0), round(o.z1 - o.z0))
        by_key.setdefault(key, set()).add(r["type"])
        by_type.setdefault(r["type"], set()).add(key)
    marks = [r["mark"] for r in {r["type"]: r for r in rows}.values()]
    split = [k for k, v in by_key.items() if len(v) != 1] + [t for t, v in by_type.items() if len(v) != 1 or t is None]
    dhlib.check(not split and None not in marks and len(set(marks)) == len(marks),
                "типы окон и дверей: одинаковые вид и размер — один тип, разные — разные, марки не повторяются (типов %d, нарушений %d: %s)" % (
                    len(by_type), len(split), split[:2] or "—"))
    # Стандартные свойства: «наружная» и «несущая» у стен, «наружная» у окон и дверей — по таблице плана
    wrong = []
    for w in walls:
        got = ue.get_psets(by_name[w.name]).get("Pset_WallCommon", {})
        if got.get("IsExternal") is not (w.rec.get("наружу") != "нет") or got.get("LoadBearing") is not (w.kind == "несущая"):
            wrong.append(w.name)
    wrong += [r["name"] for r in rows if r["external"] is not (plan[r["name"]][1].rec.get("наружу") != "нет")]
    dhlib.check(not wrong, "свойства «наружная» и «несущая» в IFC — как в таблице плана (стен %d, окон и дверей %d, расхождений %d: %s)" % (
        len(walls), len(rows), len(wrong), wrong[:3] or "—"))
    return rows


def ifc_sizes(el):
    """Размеры элемента, записанные в IFC: {размер: (статус, источник)}. None — записи нет или наборы свойств не парные."""
    ps = ue.get_psets(el)
    status = {k: v for k, v in ps.get("DH_Status", {}).items() if k != "id"}
    source = {k: v for k, v in ps.get("DH_Source", {}).items() if k != "id"}
    if not status or list(status) != list(source):
        return None
    return {k: (status[k], source[k]) for k in status}


def check_sizes(g, walls, info):
    """Статус и источник размеров в записанном файле: есть у каждого элемента и совпадают с таблицей плана и params.py.

    Возвращает {имя элемента: {размер: (статус, источник)}} — как прочитано из IFC.
    """
    records = info["records"]
    openings = [o for w in walls for o in w.openings]
    own = {w.name: w.rec for w in walls}                     # элемент IFC → его запись в таблице плана
    own.update({o.name: o.rec for o in openings})
    own.update({o.element: o.rec for o in openings if o.element})
    own.update(T.spaces(records, BUILDING))
    sizes = {e.Name: ifc_sizes(e) for e in g.by_type("IfcElement") + g.by_type("IfcSpace")}
    none = [n for n, v in sizes.items() if v is None]
    dhlib.check(not none, "у каждого элемента, проёма и помещения в IFC записаны размеры — статус и источник парами (элементов %d, без записи %d: %s)" % (
        len(sizes), len(none), none[:3]))
    wrong, written, total = [], set(), 0
    for name, got in sizes.items():
        for key, pair in (got or {}).items():
            total += 1
            rec_name, _, field = key.rpartition(".")
            want = None
            if key in params.PARAMS:
                want = (params.PARAMS[key].status, params.PARAMS[key].source)
                written.add(key)
            elif key == ROOF_SHAPE[0] and name.startswith("EH_R_"):
                want = ROOF_SHAPE[1:]
            elif rec_name in records and field in records[rec_name].cells:
                want = (records[rec_name].cells[field].status, records[rec_name].cells[field].source)
            elif name in own and key in own[name].cells:
                want = (own[name].cells[key].status, own[name].cells[key].source)
            if pair != want:
                wrong.append("%s: %s" % (name, key))
    dhlib.check(not wrong and total, "статус и источник каждого размера в IFC — как в таблице плана и params.py (размеров %d, расхождений %d: %s)" % (
        total, len(wrong), wrong[:3]))
    lost = ["%s: %s" % (n, f) for n, rec in own.items() for f in rec.cells if f not in (sizes.get(n) or {})]
    dhlib.check(not lost, "каждое значение таблицы плана записано у своего элемента: стен %d, проёмов %d, окон и дверей %d (пропущено %d: %s)" % (
        len(walls), len(openings), sum(1 for o in openings if o.element), len(lost), lost[:3]))
    dhlib.check(written == info["read"], "параметры, прочитанные сборкой, и параметры, записанные у элементов, — одни и те же (%d; только прочитаны: %s; только записаны: %s)" % (
        len(written), sorted(info["read"] - written) or "—", sorted(written - info["read"]) or "—"))
    # Опорные примеры: что обязано быть у элемента и чего у него быть не должно (список составлен по смыслу, не по результату)
    must = [("стены", [w.name for w in walls], ("координата", "eh.ceiling_height", "eh.floor_above_foundation")),
            ("несущие стены", [w.name for w in walls if w.kind == "несущая"], ("eh.wall_bearing_bricks", "eh.brick_length", "eh.brick_width", "eh.brick_joint")),
            ("пол по грунту", ["EH_E1_Slab_01"], ("eh.floor_layers", "eh.floor_gravel_thickness")),
            ("проёмы", [o.name for o in openings], ("ширина", "низ", "eh.floor_above_foundation")),
            ("окна", [o.element for o in openings if o.fill == "окно"], ("ширина", "eh.window_frame_width", "eh.glass_thickness")),
            ("ленты фундамента", [e.Name for e in g.by_type("IfcFooting")], ("eh.foundation_width", "eh.foundation_depth_below_ground")),
            ("плита перекрытия", ["EH_E1_Slab_02"], ("eh.slab_thickness", "eh.ceiling_gkl_drop")),
            ("потолок", ["EH_E1_Ceiling_01"], ("eh.ceiling_height", "eh.gkl_sheet_thickness")),
            ("кровля", [e.Name for e in g.by_type("IfcRoof")], (ROOF_SHAPE[0], "eh.sketchup_wall_top_z"))]
    never = [("окна", [o.element for o in openings if o.fill == "окно"], ("eh.door_leaf_thickness",)),
             ("перегородки ГКЛ", [w.name for w in walls if w.kind == "перегородка ГКЛ"], ("eh.plaster_inner_thickness", "eh.brick_width")),
             ("потолок", ["EH_E1_Ceiling_01"], ("eh.slab_thickness",))]
    miss = ["%s: нет %s" % (n, k) for _, names, keys in must for n in names for k in keys if k not in (sizes.get(n) or {})]
    extra = ["%s: лишнее %s" % (n, k) for _, names, keys in never for n in names for k in keys if k in (sizes.get(n) or {})]
    empty = [what for what, names, _ in must + never if not names]
    dhlib.check(not miss and not extra and not empty, "опорные примеры: у элемента есть его размеры и нет чужих (групп %d, нарушений %d: %s)" % (
        len(must) + len(never), len(miss) + len(extra) + len(empty), (miss + extra + empty)[:3]))
    return sizes


def pre_values():
    """Все параметры старого дома со статусом «предварительно» — для отчёта."""
    return [(n, p) for n, p in params.PARAMS.items() if p.status == "предварительно"]


def statuses(rec):
    """Статусы значений записи таблицы, без повторов, в порядке params.STATUSES."""
    return ", ".join(s for s in params.STATUSES if any(c.status == s for c in rec.cells.values()))


def height_binding(info):
    """Раздел отчёта: высотная привязка модели и её сдвиг относительно подложки SketchUp."""
    E_, roof = info["E"], info["roof"]
    ground = params.PARAMS["eh.ground_z"]
    rows = [("Земля у дома", E_["ground"], ground.value, "`eh.ground_z`: %s" % ground.source),
            ("Чистый пол", E_["floor"], P("eh.sketchup_floor_z"), "`eh.sketchup_floor_z`: %s" % params.PARAMS["eh.sketchup_floor_z"].source),
            ("Верх стен, низ кровли", E_["slab1"], P("eh.sketchup_wall_top_z"),
             "`eh.sketchup_wall_top_z`: %s" % params.PARAMS["eh.sketchup_wall_top_z"].source),
            ("Конёк кровли", roof["roof_ztop"], roof["sketchup_ztop"], "геометрия группы «%s» в reference/exports/yangibazar.dae" % ROOF_GROUP)]
    L_ = ["## Высотная привязка", "",
          "Нуль высот модели — нулевая плоскость модели SketchUp; землёй у дома принята отметка `eh.ground_z` (%s; %s)." % (
              ground.status, ground.note),
          "От неё вверх и вниз считаются фундамент, пол, перекрытие и кровля — по `params.py`. Поэтому **по высоте модель с подложкой",
          "SketchUp не совпадает**; в плане совпадает.", "",
          "| Что | В модели, мм | В SketchUp, мм | Сдвиг, мм | Откуда отметка SketchUp |", "|---|---|---|---|---|"]
    for what, new, old, source in rows:
        shift = round(new - old)
        L_.append("| %s | %d | %d | %s | %s |" % (what, round(new), round(old), ("%+d" % shift) if shift else "0", source))
    L_ += ["",
           "Окна и двери стоят над полом на той же высоте, что в SketchUp, поэтому сдвинуты вместе с полом; кровля сдвинута целиком",
           "вместе с верхом плиты перекрытия.", ""]
    return L_


def report(g, walls, info):
    E_ = info["E"]
    pre = pre_values()
    cells = [c for r in info["records"].values() for c in r.cells.values()]
    by_status = ", ".join("%s — %d" % (s, sum(c.status == s for c in cells)) for s in params.STATUSES if any(c.status == s for c in cells))
    L_ = ["# Модель старого дома (EH)", "",
          "> Файл создан скриптом `scripts/freecad/build_eh.py`. Руками не править.", "",
          "**Это версия «из того, что есть», а не обмер.** Стены и проёмы взяты из таблицы плана",
          "`scripts/freecad/eh_table.csv`: пока нет замеров, в ней записан замысел из SketchUp. Толщины, слои и",
          "отметки — из `scripts/freecad/params.py`: со слов владельца или типовые значения со статусом",
          "`предварительно`. Замеры владельца заменяют значения в таблице и параметрах; модель после этого",
          "пересобирается скриптом.", "",
          "## Итог", "", "| Показатель | Значение |", "|---|---|",
          "| Стен и перегородок | %d |" % info["nwalls"], "| Окон | %d |" % info["windows"],
          "| Дверей (из них входных групп из термо-стеклопакетов) | %d (%d) |" % (
              info["doors"], len([d for d in g.by_type("IfcDoor") if kind_of(d) == "входная группа"])),
          "| Проёмов без заполнения | %d |" % info["passages"],
          "| Помещений (IfcSpace) | %d |" % len(info["rooms"]),
          "| Всего элементов IFC | %d |" % len([p for p in g.by_type("IfcElement") if not p.is_a("IfcOpeningElement")]),
          "| Значений в таблице плана по статусам | %s |" % by_status,
          "| Параметров со статусом «предварительно» | %d |" % len(pre),
          "| Записей о размерах в IFC (у всех элементов), из них со статусом «замер» | %d, %d |" % (
              sum(len(v) for v in info["sizes"].values()), sum(st == "замер" for v in info["sizes"].values() for st, _ in v.values())), "",
          "## Отметки, мм (по params.py)", "", "| Что | Отметка |", "|---|---|",
          "| Низ фундамента | %d |" % E_["found_bottom"], "| Земля | %d |" % E_["ground"], "| Верх фундамента | %d |" % E_["found_top"],
          "| Низ пирога пола | %d |" % E_["pie_bottom"], "| Чистый пол | %d |" % E_["floor"],
          "| Потолок из гипсокартона | %d (в чистоте %d мм) |" % (E_["ceiling"], E_["ceiling"] - E_["floor"]),
          "| Низ плиты перекрытия | %d |" % E_["slab0"], "| Верх плиты перекрытия | %d |" % E_["slab1"],
          "| Конёк кровли | %d |" % round(info["roof"]["roof_ztop"]), ""]
    L_ += height_binding(info)
    L_ += ["## Стены", "",
          "| Имя | Тип | Толщина, мм | Длина, мм | Наружу | Проёмов | Статусы значений в таблице |", "|---|---|---|---|---|---|---|"]
    for w in walls:
        L_.append("| %s | %s | %s | %s | %s | %d | %s |" % (w.name, w.kind, T.fmt(w.t), T.fmt(w.a1 - w.a0), w.rec.get("наружу").replace("нет", "—"),
                                                          len(w.openings), statuses(w.rec)))
    L_ += ["", "## Помещения", "", "Контур — по стенам таблицы плана, название — %s." % params.PARAMS["eh.room_names"].source, "",
           "| Имя | Номер | Название | Площадь, м² |", "|---|---|---|---|"]
    names = P("eh.room_names")
    for room in info["rooms"]:
        L_.append("| %s | %d | %s | %.2f |" % (space_name(room), room.number, names[room.number - 1], room.area / 1e6))
    L_ += ["", "## Проёмы", "", "Привязка — расстояние вдоль стены от её начала до ближнего края проёма; низ — над чистым полом.", "",
           "| Имя | Заполнение | Элемент | Привязка, мм | Ширина, мм | Низ, мм | Высота, мм | Статусы значений в таблице |",
           "|---|---|---|---|---|---|---|---|"]
    for w in walls:
        for o in w.openings:
            L_.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                o.name, o.fill, o.element or "—", T.fmt(o.a0 - w.a0), T.fmt(o.a1 - o.a0), T.fmt(o.z0), T.fmt(o.z1 - o.z0), statuses(o.rec)))
    L_ += ["", "## Допущения этой версии", "",
           "- План (стены, их тип, проёмы, окна и двери) — из таблицы плана. Как она получена из SketchUp и что в ней",
           "  не разобрано — [eh_table_seed.md](eh_table_seed.md). Владелец сообщил, что SketchUp-модель старого дома",
           "  не совпадает с построенным (в ней стены 350 мм, цоколь 750 мм), поэтому всё со статусом `sketchup` — замысел.",
           "- Наружная грань наружных стен стоит на месте из SketchUp, стена утолщена внутрь до толщины по `params.py`.",
           "- Рама и стеклопакет окон и входных групп — типовые размеры из `params.py`. Окно показано рамой по контуру и одним",
           "  стеклом: на сколько створок оно поделено, неизвестно (вопрос 14 в `docs/brief.md`).",
           "- Кровля — форма из SketchUp, поставлена на новую отметку плиты: сдвиг по высоте %d мм, потому что пол, плита и потолок" % round(info["roof"]["dz"]),
           "  получили свои отметки из `params.py`.",
           "- Не смоделировано: лестница, крыльцо, котельная и веранда как отдельные объёмы, ступени, оборудование.", "",
           "## Ведомость окон и дверей (собрана из IFC)", "",
           "Собрана только по файлу модели: марка и вид — у типа элемента, размеры — в его атрибутах, стена — через проём,",
           "низ — от отметки этажа. Тип — это одинаковые вид, ширина и высота. Все размеры пока не замерены: статус в последней графе.", "",
           "| Марка | Вид | Ширина × высота, мм | Шт. | Наружные | Элементы: стена, низ над полом, мм | Статус размеров |", "|---|---|---|---|---|---|---|"]
    by_type = {}
    for r in info["schedule"]:
        by_type.setdefault(r["type"], []).append(r)
    for t in sorted(by_type):
        rows = by_type[t]
        where = "; ".join("%s: %s, %s" % (r["name"], r["wall"], T.fmt(round(r["sill"], 1))) for r in rows)
        status = ", ".join(st for st in params.STATUSES if any(st in r["status"] for r in rows))
        L_.append("| %s | %s | %s × %s | %d | %s | %s | %s |" % (
            rows[0]["mark"], rows[0]["kind"], T.fmt(round(rows[0]["width"], 1)), T.fmt(round(rows[0]["height"], 1)), len(rows),
            "да" if all(r["external"] for r in rows) else ("нет" if not any(r["external"] for r in rows) else "часть"), where, status))
    L_ += ["",
           "## Материалы (прочитано из IFC)", "",
           "Источник записан в самом файле модели — в описании материала.", "",
           "| Материал | В скольких элементах | Откуда известно |", "|---|---|---|"]
    L_ += ["| %s | %d | %s |" % (n, count, src) for n, src, count in info["materials"]]
    L_ += ["",
           "## Статусы размеров по элементам (прочитано из IFC)", "",
           "У каждого элемента и проёма в файле модели два набора свойств с одинаковыми ключами: `DH_Status` (размер → статус)",
           "и `DH_Source` (размер → откуда взят). Ключ — поле записи таблицы плана (`ширина`), значение чужой записи",
           "(`EH_E1_Wall_01.координата`) или параметр из `params.py` (`eh.ceiling_height`). В таблице — сколько размеров",
           "элемента имеет каждый статус.", "",
           "| Элемент | Размеров | %s |" % " | ".join(params.STATUSES[:-1]), "|---|---|%s" % ("---|" * (len(params.STATUSES) - 1))]
    for name in sorted(info["sizes"]):
        got = [st for st, _ in info["sizes"][name].values()]
        L_.append("| %s | %d | %s |" % (name, len(got), " | ".join(str(got.count(st)) for st in params.STATUSES[:-1])))
    L_ += ["",
           "## Параметры со статусом «предварительно» (заменяются замером)", "", "| Параметр | Значение | Что это | Откуда взято |", "|---|---|---|---|"]
    for n, p in pre:
        L_.append("| `%s` | %s | %s | %s |" % (n, p.value, p.note, p.source))
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L_) + "\n")


def main():
    kit, walls, info = make_model()
    dhlib.log("стен", info["nwalls"], "окон", info["windows"], "дверей", info["doors"], "проёмов без заполнения", info["passages"],
              "элементов", info["elements"])
    g = verify(kit, walls, info)
    report(g, walls, info)
    dhlib.log("собрано:", os.path.basename(OUT_IFC), "%.1f МБ" % (os.path.getsize(OUT_IFC) / 1e6))      # не размер: байты → мегабайты


if __name__ == "__main__":
    dhlib.run(main)
