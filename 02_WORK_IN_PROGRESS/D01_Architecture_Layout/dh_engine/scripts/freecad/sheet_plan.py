"""Лист «План 1 этажа» старого дома (шаг 6.2 плана): прямой вывод из IFC — без FreeCAD и без Blender.

Запуск:  scripts/run.sh python scripts/freecad/sheet_plan.py
Выход:   out/sheets/plan_e1.pdf (лист A3 альбомный, М 1:50), out/sheets/plan_e1.png (он же для просмотра)

Что делает: читает model/dream_home.ifc, режет тела стен, окон и дверей этажа горизонтальной плоскостью
(ifc_section) и рисует сечение в matplotlib (sheet_kit). Всё нарисованное и все числа размеров взяты из IFC;
таблица плана (eh_table.csv) и params.py дают высоту разреза и ожидаемые значения проверок.

Высота разреза (условность чертежа, не размер дома): базовый уровень — треть высоты этажа над чистым полом;
плоскость ставится в середину промежутка между соседними низами и верхами проёмов таблицы, в который попал
базовый уровень. Проём, который плоскость не пересекла, показан местным сечением на середине своей высоты:
контур проёма — штриховой, рядом — высота низа над чистым полом.

Стены: одним контуром полной толщины (все слои вместе), контуры стен с одним материалом несущего слоя слиты —
в узлах линий нет; штриховка — по материалу несущего слоя; состав стен — в таблице «Типы стен» на листе.

Размеры: по граням стен полной толщины. Снаружи — цепочки вдоль четырёх наружных стен от угла до угла и габариты;
внутри — размеры каждого помещения в чистоте вдоль X и Y. Толщина стены — звено цепочки там, где стена подходит
к наружной стене; у стены, которая до наружных не доходит, — отдельный размер. Округление — sheet_kit.numbers:
округляются расстояния от угла дома, число — разность соседних, поэтому сумма цепочки равна габариту.

Чего на листе нет: направления открывания дверей (в модели его нет), осей, названий и площадей помещений,
отметок уровней, штампа по ГОСТ. Числа в этом скрипте — оформление листа (миллиметры бумаги, кегль, линии),
а не размеры дома.
"""
import os
import re
import sys
import textwrap
import time

sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts"))
sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts", "freecad"))
import dhlib

import eh_wall_types as WT
import ifc_section as S
import params
import plan_rooms
import plan_table as T
import sheet_kit as SK

P = params.get
BUILDING = "EH"
STOREY = "EH_E1"
IFC_PATH = dhlib.path("model", "dream_home.ifc")
CLASSES = ("IfcWall", "IfcWindow", "IfcDoor")
TITLE = "План 1 этажа. Старый дом (EH)"
STATUS = "ПРЕДВАРИТЕЛЬНО. НЕ ДЛЯ СТРОИТЕЛЬСТВА"
STATUS_NOTE = "статус каждого размера (замер / предварительно) — в таблице плана"
WINDOWS_NOTE = "Размеры и положение окон со статусом «замер» сняты LiDAR (±20 мм); перед заказом перепроверить рулеткой"
LEVEL_PARTS = 3              # не размер: условность чертежа — базовый уровень разреза на трети высоты этажа над чистым полом
TOL_MM = dhlib.TOL_MM        # допуск сверки размеров с таблицей плана, мм — один на все скрипты
TOL_AREA_MM2 = 1.0           # не размер: допуск сверки площади сечения элемента двумя способами, мм²
# Оформление листа — миллиметры бумаги
SCALE = 50                   # не размер: масштаб листа 1:50
SHEET_MM = SK.A3_LANDSCAPE_MM
FRAME_MM = (20.0, 5.0, 5.0, 5.0)   # не размер: поля рамки — слева, снизу, справа, сверху
COLUMN_MM = 76.0             # не размер: ширина правой колонки (таблица типов стен, пояснения, блок названия)
BAND_MM = 14.0               # не размер: полоса над планом под отметку статуса
# не размер: поля вокруг плана под размеры и подписи сторон
FIELD_MM = {"-X": 33.0, "+X": 24.0, "-Y": 36.0, "+Y": 24.0}
DIM_OFF_MM = 10.0            # не размер: первая размерная линия отстоит от габарита плана
DIM_STEP_MM = 9.0            # не размер: шаг между размерными линиями
SIDE_OFF_MM = 7.0            # не размер: подпись стороны отстоит от последней размерной линии
SIDE_SHELF_MM = 10.5         # не размер: то же там, где за последней линией идёт ряд полок-выносок
AXIS_MM = 10.0               # не размер: длина стрелок «+X», «+Y» в углу листа
MARK_OFF_MM = 3.0            # не размер: марка окна или двери отстоит от грани стены
MARK_OVER_MM = 6.0           # не размер: на листе марка проёма над другим проёмом отодвинута дальше от стены, мм бумаги
LOW_OFF_MM = 3.0             # не размер: подпись «низ …» отстоит от марки своего окна
ROOM_PAD_MM = 1.2            # не размер: запас вокруг номера помещения под кружок
# не размер: доли ширины (глубины) помещения, на которых пробуется размерная линия внутри него, — по порядку
INNER_SHARES = (0.3, 0.7, 0.2, 0.8, 0.4, 0.6, 0.15, 0.85, 0.5)
COL_PAD_MM, CELL_PAD_MM = 2.5, 0.9     # не размер: отступы в правой колонке и в ячейках таблицы
TYPE_COLS_MM = (25.0, 36.0)  # не размер: ширина первых двух столбцов таблицы типов стен
BLOCK_MM = 22.0              # не размер: высота блока названия внизу правой колонки
QR_RESERVE_MM = 25.0         # не размер: нижнее поле правой колонки под QR-штамп пакета
SWATCH_MM = (7.0, 3.2)       # не размер: образец штриховки в пояснениях
NOTE_WRAP = 50               # не размер: знаков в строке пояснений
# не размер: кегли надписей, пункты
FONT_MARK, FONT_ROOM, FONT_NOTE, FONT_CELL, FONT_HEAD, FONT_TITLE, FONT_STATUS, FONT_SIDE = 6.5, 7.5, 6.2, 6.0, 8.0, 9.0, 16.0, 7.0
FONT_BLOCK = 7.0             # не размер: кегль строк масштаба и статуса в блоке названия
LW_CUT, LW_THIN, LW_HATCH, LW_LOCAL = 0.9, 0.25, 0.3, 0.5      # не размер: толщины линий, пункты
DASH = (0, (4, 2))           # не размер: штрих и пробел контура местного сечения, в толщинах линии
Z_WALL, Z_LINE, Z_FILL, Z_TEXT = 3, 4, 5, 8      # не размер: порядок слоёв рисунка — что поверх чего
UPRIGHT = 90                 # не размер: поворот надписи вдоль оси Y, градусы
PNG_DPI = 150                # не размер: точек на дюйм в картинке для просмотра
COLOR_MARK, COLOR_STATUS, COLOR_SIDE = "#003a7a", "#b00000", "#555555"
# Условные изображения материалов в сечении (имена материалов — как в IFC): штриховка matplotlib и заливка
HATCH = {"Кирпич": "//////", "Профиль с утеплителем": "xxxxxx"}
FILL = {"Рама окна": "#555555", "Стеклопакет": "#bfe3ff", "Полотно двери": "#c9a27a"}


class Hole:
    """Проём стены по IFC: имя, стена, заполнение (имя или None), низ и верх над чистым полом, мм.

    local — плоскость разреза проём не пересекла, он показан местным сечением; z — высота его сечения от нуля модели;
    shape — просвет проёма в плане на всю толщину стены; pieces — местное сечение стены и заполнения (у local).
    """

    def __init__(self, name, wall, fill, z0, z1):
        self.name, self.wall, self.fill, self.z0, self.z1 = name, wall, fill, z0, z1
        self.local, self.z, self.shape, self.pieces = False, None, None, []


class Model:
    """Всё, что взято из IFC для листа (поля заполняет read_model)."""


def ru(value):
    """Число для надписи на листе: как в таблице плана, но с десятичной запятой."""
    return T.fmt(value).replace(".", ",")


def floor_level():
    """Отметка чистого пола от нуля модели, мм: те же параметры, из которых её складывает build_eh.elevations()."""
    return P("eh.ground_z") + P("eh.foundation_height_above_ground") + P("eh.floor_above_foundation")


def cut_level(walls):
    """Высота секущей плоскости над чистым полом, мм: (высота, (низ промежутка, верх промежутка), базовый уровень).

    Числом высота нигде не задана. Границы — все низы и верхи проёмов таблицы плана; плоскость — в середине
    промежутка между соседними границами, в который попал базовый уровень (ровно на границе — промежуток выше).
    """
    base = P("eh.ceiling_height") / LEVEL_PARTS
    bounds = sorted({v for w in walls for o in w.openings for v in (o.z0, o.z1)})
    for lo, hi in zip(bounds, bounds[1:]):
        if lo - T.EPS <= base < hi - T.EPS:
            return (lo + hi) / 2.0, (lo, hi), base
    raise ValueError("базовый уровень разреза %s мм не попал ни в один промежуток между низами и верхами проёмов (%s)" % (
        T.fmt(base), ", ".join(T.fmt(b) for b in bounds) or "проёмов нет"))


def opening_rect(o):
    """Просвет проёма таблицы плана в плане на всю толщину стены: (x0, y0, x1, y1)."""
    w = o.wall
    h = w.t / 2.0
    return (o.a0, w.c - h, o.a1, w.c + h) if w.axis == "x" else (w.c - h, o.a0, w.c + h, o.a1)


def core_material(kind):
    """Материал несущего слоя стены по её типу — тот слой, у которого есть штриховка."""
    found = [m for m, _ in WT.wall_layers(kind) if m in HATCH]
    if len(found) != 1:
        raise ValueError("у типа стены «%s» несущих слоёв со штриховкой %d, а нужен один" % (kind, len(found)))
    return found[0]


def wall_types(walls):
    """Строки таблицы «Типы стен»: [(тип, [марки стен], [(материал, толщина)], полная толщина)] и статусы размеров слоёв."""
    rows, read = [], []
    for kind in dict.fromkeys(w.kind for w in walls):
        before = len(params.READ)
        layers = WT.wall_layers(kind)
        read += params.READ[before:]
        rows.append((kind, [T.mark(w.name) for w in walls if w.kind == kind], layers, WT.wall_thickness(kind)))
    return rows, sorted({params.PARAMS[name].status for name in read})


def expected_chain(w, walls):
    """Цепочка вдоль наружной стены от угла до угла дома по таблице плана: ([Segment], [нарушения]).

    plan_table.chain ведёт цепочку от начала стены до её конца; если стена начинается или кончается у поперечной
    стены, к цепочке добавляется толщина этой стены — она закрывает угол.
    """
    by_name = {q.name: q for q in walls}
    segs, bad = T.chain(w, walls)
    head, tail = by_name.get(w.rec.get("начало")), by_name.get(w.rec.get("конец"))
    if head:
        segs.insert(0, T.Segment("стена", head.c - head.t / 2.0, head.c + head.t / 2.0, head))
    if tail:
        segs.append(T.Segment("стена", tail.c - tail.t / 2.0, tail.c + tail.t / 2.0, tail))
    return segs, bad


def read_model(f, level, floor):
    """Сечение этажа из IFC: Model с элементами, проёмами, контурами стен и заполнений. level — высота разреза над полом."""
    import ifcopenshell.util.element as ue
    import shapely

    m = Model()
    storeys = [s for s in f.by_type("IfcBuildingStorey") if s.Name == STOREY]
    dhlib.check(len(storeys) == 1, "в IFC один этаж %s (найдено %d)" % (STOREY, len(storeys)))
    dhlib.check_close(storeys[0].Elevation * S.MM_PER_M, floor, TOL_MM, "отметка этажа %s в IFC = отметка чистого пола по params.py, мм" % STOREY)
    m.elements = {e.Name: e for c in CLASSES for e in f.by_type(c) if ue.get_container(e).Name == STOREY}
    m.info, opening_els = {}, []          # info: {имя: (класс IFC, имя стены-хозяина или None, наружная ли стена)}
    for e in m.elements.values():
        if e.is_a("IfcWall"):
            m.info[e.Name] = (e.is_a(), None, bool(ue.get_psets(e).get("Pset_WallCommon", {}).get("IsExternal")))
            opening_els += [(rel.RelatedOpeningElement, e.Name) for rel in e.HasOpenings]
        else:
            m.info[e.Name] = (e.is_a(), e.FillsVoids[0].RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement.Name, False)
    m.wall_names = [n for n, v in m.info.items() if v[0] == "IfcWall"]
    m.layers = {}                          # слои стены по IFC: {имя: [(материал, толщина в мм)]}
    for n in m.wall_names:
        mat = ue.get_material(m.elements[n], should_skip_usage=True)      # слои стены, а не их привязка к оси
        m.layers[n] = [(layer.Material.Name, layer.LayerThickness * S.MM_PER_M) for layer in mat.MaterialLayers] if mat and mat.is_a("IfcMaterialLayerSet") else []

    bodies = S.bodies(f, list(m.elements.values()))
    ext = S.extent(bodies)
    m.rect = {n: ext[n][:2] + ext[n][3:5] for n in m.wall_names}      # не размер: номера координат X, Y в габарите
    m.outline = shapely.union_all([shapely.box(*r) for r in m.rect.values()]).bounds
    void = S.extent(S.bodies(f, [op for op, _ in opening_els]))
    m.holes = []
    for op, wall in opening_els:
        fills = [rel.RelatedBuildingElement.Name for rel in op.HasFillings]
        v = void[op.Name]
        h = Hole(op.Name, wall, fills[0] if fills else None, v[2] - floor, v[5] - floor)      # не размер: номера координат Z в габарите
        h.local = not h.z0 < level < h.z1
        h.z = floor + ((h.z0 + h.z1) / 2.0 if h.local else level)
        h.clip = shapely.box(*m.rect[wall]).intersection(shapely.box(*(v[:2] + v[3:5])))      # не размер: номера координат X, Y в габарите
        m.holes.append(h)

    m.main = S.cut(bodies, floor + level)
    section = {n: S.merge([p.shape for p in m.main if p.element == n]) for n in m.wall_names}
    for h in m.holes:
        at = section[h.wall]
        if h.local:
            h.pieces = S.cut([b for b in bodies if b.element in (h.wall, h.fill)], h.z)
            at = S.merge([p.shape for p in h.pieces if p.element == h.wall])
        h.shape = S.subtract(h.clip, [at])
    # стена, как она нарисована: сечение основной плоскостью без просветов местных сечений
    m.drawn = {n: S.subtract(section[n], [h.shape for h in m.holes if h.local and h.wall == n]) for n in m.wall_names}
    local_fills = {h.fill for h in m.holes if h.local and h.fill}
    m.fills = [p for p in m.main if m.info[p.element][0] != "IfcWall" and p.element not in local_fills]
    m.fills += [p for h in m.holes if h.local for p in h.pieces if p.element == h.fill]
    m.core = {}                            # материал несущего слоя стены — по штриховке тел её сечения
    for n in m.wall_names:
        found = sorted({p.material for p in m.main if p.element == n and p.material in HATCH})
        m.core[n] = found[0] if len(found) == 1 else None
    m.groups = {mat: S.merge([m.drawn[n] for n in m.wall_names if m.core[n] == mat]) for mat in HATCH}
    m.rooms = plan_rooms.rooms_of(list(m.rect.values()), TOL_MM)
    return m


def check_model(f, m, walls, level, floor):
    """Сверка того, что взято из IFC, с таблицей плана и params.py — до рисования."""
    import shapely

    by_name = {w.name: w for w in walls}
    table = {o.name: o for w in walls for o in w.openings}
    in_ifc = {c: sorted(n for n, v in m.info.items() if v[0] == c) for c in CLASSES}
    fills = [o for o in table.values() if o.element]
    in_table = {"IfcWall": sorted(by_name), "IfcWindow": sorted(o.element for o in fills if o.fill == "окно"),
                "IfcDoor": sorted(o.element for o in fills if o.fill != "окно")}
    dhlib.check(in_ifc == in_table, "стены, окна и двери этажа %s в IFC — те же, что в таблице плана: %s" % (
        STOREY, ", ".join("%s %d (в таблице %d)" % (c, len(in_ifc[c]), len(in_table[c])) for c in CLASSES)))
    outer = sorted(n for n, v in m.info.items() if v[2])
    dhlib.check(outer == sorted(w.name for w in walls if w.outer), "наружные стены в IFC (Pset_WallCommon.IsExternal) — те же, что в таблице плана (%d)" % len(outer))

    # А. Проёмы: каждый либо пересечён основной плоскостью, либо показан местным сечением
    got = {h.name: h for h in m.holes}
    same = sorted(got) == sorted(table)
    dhlib.check(same and all(got[n].fill == table[n].element and got[n].wall == table[n].wall.name for n in table),
                "проёмы стен в IFC — те же, что в таблице плана, в тех же стенах и с теми же заполнениями: в IFC %d, в таблице %d" % (len(got), len(table)))
    if not same:
        raise ValueError("проёмы IFC и таблицы плана не совпали — лист не строится")
    worst = max(table, key=lambda n: max(abs(got[n].z0 - table[n].z0), abs(got[n].z1 - table[n].z1)))
    dhlib.check_close(max(abs(got[worst].z0 - table[worst].z0), abs(got[worst].z1 - table[worst].z1)), 0, TOL_MM,
                      "низ и верх каждого из %d проёмов над чистым полом в IFC — как в таблице плана; наибольшее отклонение (%s), мм" % (len(table), T.mark(worst)))
    want_main = sorted(n for n, o in table.items() if o.z0 < level < o.z1)
    want_local = sorted(n for n in table if n not in want_main)
    got_main, got_local = sorted(h.name for h in m.holes if not h.local), sorted(h.name for h in m.holes if h.local)
    dhlib.check(got_main == want_main and got_local == want_local,
                "каждый проём либо пересечён плоскостью разреза, либо показан местным сечением: плоскостью %d (по таблице %d), местным сечением %d (по таблице %d: %s)" % (
                    len(got_main), len(want_main), len(got_local), len(want_local), ", ".join(T.mark(table[n].element or n) for n in want_local) or "—"))
    off = {}
    for n, o in table.items():
        b, r = got[n].shape.bounds if not got[n].shape.is_empty else None, opening_rect(o)
        if b is None or len(S.parts(got[n].shape)) != 1 or max(abs(b[i] - r[i]) for i in range(len(r))) > TOL_MM:
            off[T.mark(n)] = b
    dhlib.check(not off, "просвет каждого из %d проёмов в сечении IFC — прямоугольник на всю толщину стены там же, где в таблице плана (не так: %s)" % (
        len(table), off or "—"))
    local_z = {T.mark(table[h.name].element or h.name): T.fmt(h.z - floor) for h in m.holes if h.local}
    bad_z = [h.name for h in m.holes if h.local and abs(h.z - floor - (table[h.name].z0 + table[h.name].z1) / 2.0) > TOL_MM]
    dhlib.check(not bad_z, "местное сечение — на середине высоты своего проёма по таблице плана, мм над полом: %s (не так: %s)" % (local_z or "местных сечений нет", bad_z or "—"))
    cut = {p.element for p in m.main} | {p.element for h in m.holes for p in h.pieces}
    missed = sorted(n for n in m.info if n not in cut or (m.info[n][0] == "IfcWall" and m.drawn[n].is_empty))
    dhlib.check(not missed and len({p.element for p in m.fills}) == len(fills),
                "у каждого элемента есть сечение: элементов %d, из них окон и дверей в сечении %d из %d, без сечения %d (%s)" % (
                    len(m.info), len({p.element for p in m.fills}), len(fills), len(missed), missed or "—"))
    if missed:
        raise ValueError("нет сечения у %s — лист не строится" % missed)
    nameless = [p.element for p in m.main + [q for h in m.holes for q in h.pieces] if not p.material]
    no_core = [n for n in m.wall_names if not m.core[n]]
    dhlib.check(not nameless and not no_core, "у каждого тела в сечении есть материал (без материала %d), у каждой стены один несущий слой со штриховкой (не так: %s)" % (
        len(nameless), no_core or "—"))

    # сверка сечения независимым средством: сериализатор SVG из ifcopenshell
    runs = [("плоскость разреза", floor + level, list(m.info), m.main)]
    runs += [("местное сечение %s" % T.mark(h.fill or h.name), h.z, [n for n in (h.wall, h.fill) if n], h.pieces) for h in m.holes if h.local]
    worst, compared = (0.0, "—"), 0
    for what, z, names, pieces in runs:
        other = S.svg_areas(f, [m.elements[n] for n in names], z)
        for n in names:
            diff = abs(sum(p.shape.area for p in pieces if p.element == n) - other.get(n, 0))
            compared += 1
            if diff > worst[0]:
                worst = (diff, "%s, %s" % (n, what))
    dhlib.check(worst[0] <= TOL_AREA_MM2, "сечение двумя способами (сетка + shapely и сериализатор SVG ifcopenshell) совпало по площади: сравнений %d "
                "(плоскость разреза и %d местных сечений), наибольшая разница %.6f мм² (%s), допуск %s" % (compared, len(runs) - 1, worst[0], worst[1], TOL_AREA_MM2))

    # Б. Стены одним контуром по материалу несущего слоя: ожидаемый контур — из таблицы плана
    for mat in HATCH:
        boxes = [S.subtract(shapely.box(*w.rect()), [shapely.box(*opening_rect(o)) for o in w.openings]) for w in walls if core_material(w.kind) == mat]
        want = S.merge(boxes)
        gap = m.groups[mat].symmetric_difference(want).buffer(-TOL_MM)
        dhlib.check(len(S.parts(m.groups[mat])) == len(S.parts(want)) and gap.is_empty,
                    "стены с несущим слоем «%s» слиты в контуры полной толщины: контуров %d (по таблице плана %d), стен %d; "
                    "отличий от контура по таблице шире допуска %s мм — %d" % (mat, len(S.parts(m.groups[mat])), len(S.parts(want)),
                                                                           sum(1 for n in m.wall_names if m.core[n] == mat), TOL_MM, len(S.parts(gap))))
    diff = {T.mark(n): m.layers[n] for n in m.wall_names if not m.layers[n] or len(m.layers[n]) != len(WT.wall_layers(by_name[n].kind)) or any(
        a[0] != b[0] or abs(a[1] - b[1]) > TOL_MM for a, b in zip(m.layers[n], WT.wall_layers(by_name[n].kind)))}
    dhlib.check(not diff, "слои каждой из %d стен в IFC (IfcMaterialLayerSet) — те же материалы и толщины, что у её типа в eh_wall_types (не так: %s)" % (
        len(m.wall_names), diff or "—"))


def draw_lines(sheet, geom, lw, **kw):
    """Линии shapely (границы контуров) → линии matplotlib."""
    import shapely

    for part in shapely.get_parts(geom):
        if not part.is_empty and part.geom_type in ("LineString", "LinearRing"):
            xs, ys = part.xy
            sheet.ax.plot(xs, ys, color="black", lw=lw, **kw)


def ring_path(poly):
    """Контур shapely (с отверстиями) → путь matplotlib."""
    import numpy as np
    from matplotlib.path import Path

    return Path.make_compound_path(*[Path(np.asarray(r.coords), closed=True) for r in [poly.exterior] + list(poly.interiors)])


def draw_column(sheet, m, types, statuses, notes):
    """Правая колонка: таблица «Типы стен», пояснения, блок названия. Возвращает (надписи колонки, название, левый край колонки)."""
    from matplotlib.patches import Rectangle

    x0, x1 = SHEET_MM[0] - FRAME_MM[2] - COLUMN_MM, SHEET_MM[0] - FRAME_MM[2]
    bottom, top = FRAME_MM[1], SHEET_MM[1] - FRAME_MM[3]
    sheet.line(sheet.paper(x0, bottom), sheet.paper(x0, top), SK.LW_FRAME)
    texts = []

    def put(x, y, string, **kw):
        style = {"ha": "left", "va": "top", "fontsize": FONT_NOTE, "linespacing": 1.3}      # не размер: межстрочный интервал
        style.update(kw)
        t = sheet.ax.text(*sheet.paper(x, y), string, **style)
        texts.append(t)
        return t

    def under(t):
        return sheet.mm(*sheet.box(t)[:2])[1]

    left = x0 + COL_PAD_MM
    y = under(put(left, top - COL_PAD_MM, "Типы стен (толщины — в мм)", fontsize=FONT_HEAD, fontweight="bold")) - CELL_PAD_MM
    cols = [left, left + TYPE_COLS_MM[0], left + sum(TYPE_COLS_MM), x1 - COL_PAD_MM]
    rows = [("Тип стены, марки", "Слои по порядку", "Всего")]
    for kind, marks, layers, total in types:
        rows.append(("%s\n%s" % (textwrap.fill(kind, 16), textwrap.fill(", ".join(marks), 16)),      # не размер: знаков в строке первого столбца
                     "\n".join("%s — %s" % (name, ru(t)) for name, t in layers), ru(total)))
    lines_y = [y]
    for row in rows:
        cells = [put(cols[i] + CELL_PAD_MM, y - CELL_PAD_MM, s, fontsize=FONT_CELL) for i, s in enumerate(row)]
        y = min(under(c) for c in cells) - CELL_PAD_MM
        lines_y.append(y)
    for ly in lines_y:
        sheet.line(sheet.paper(cols[0], ly), sheet.paper(cols[-1], ly))
    for cx in cols:
        sheet.line(sheet.paper(cx, lines_y[0]), sheet.paper(cx, lines_y[-1]))
    y = under(put(left, y - CELL_PAD_MM, textwrap.fill("Толщины слоёв — по params.py; статусы этих размеров: %s." % ", ".join(statuses), NOTE_WRAP))) - 2 * COL_PAD_MM

    y = under(put(left, y, "Пояснения", fontsize=FONT_HEAD, fontweight="bold")) - CELL_PAD_MM
    for mat, hatch in HATCH.items():
        sw = Rectangle(sheet.paper(left, y - SWATCH_MM[1]), SWATCH_MM[0] * sheet.k, SWATCH_MM[1] * sheet.k, fc="white", ec="black", lw=LW_THIN, hatch=hatch)
        sw.set_hatch_linewidth(LW_HATCH)
        sheet.ax.add_patch(sw)
        put(left + SWATCH_MM[0] + CELL_PAD_MM, y - SWATCH_MM[1] / 2.0, "несущий слой стены: %s" % mat, va="center")
        y -= SWATCH_MM[1] + CELL_PAD_MM
    for note in notes:
        y = under(put(left, y - CELL_PAD_MM, textwrap.fill(note, NOTE_WRAP))) - CELL_PAD_MM

    qr_top = bottom + QR_RESERVE_MM
    yb = qr_top + BLOCK_MM
    sheet.line(sheet.paper(x0, qr_top), sheet.paper(x1, qr_top), SK.LW_FRAME)
    sheet.line(sheet.paper(x0, yb), sheet.paper(x1, yb), SK.LW_FRAME)
    title = put(left, yb - COL_PAD_MM, TITLE, fontsize=FONT_TITLE, fontweight="bold")
    scale = put(left, under(title) - COL_PAD_MM, "Масштаб 1:%d" % SCALE, fontsize=FONT_BLOCK)
    put(left, under(scale) - CELL_PAD_MM, "Статус: предварительно, не для строительства", fontsize=FONT_BLOCK)
    return texts, title, sheet.paper(x0, yb)


def draw_sheet(m, types, statuses, notes):
    """Лист плана по сечению из IFC. Возвращает запись (Model) со всем нарисованным: лист, размеры, надписи."""
    import shapely
    from matplotlib.patches import PathPatch

    k = float(SCALE)
    gx0, gy0, gx1, gy1 = m.outline
    cx, cy = (gx0 + gx1) / 2.0, (gy0 + gy1) / 2.0
    left, bottom, right, top = FRAME_MM
    zone = (left, bottom, SHEET_MM[0] - right - COLUMN_MM, SHEET_MM[1] - top - BAND_MM)        # место плана на листе, мм бумаги
    room = (zone[2] - zone[0] - FIELD_MM["-X"] - FIELD_MM["+X"], zone[3] - zone[1] - FIELD_MM["-Y"] - FIELD_MM["+Y"])
    if (gx1 - gx0) / k > room[0] or (gy1 - gy0) / k > room[1]:
        raise ValueError("план %s × %s мм в масштабе 1:%d не помещается в место %s × %s мм бумаги" % (T.fmt(gx1 - gx0), T.fmt(gy1 - gy0), SCALE, room[0], room[1]))
    # центр плана — в центр места, которое осталось без полей под размеры
    sheet = SK.Sheet(SHEET_MM, FRAME_MM, k, (cx, cy), (zone[0] + FIELD_MM["-X"] + room[0] / 2.0, zone[1] + FIELD_MM["-Y"] + room[1] / 2.0))
    ax = sheet.ax
    d = Model()
    d.sheet = sheet

    # отметка статуса над планом
    sx, sy = sheet.paper((zone[0] + zone[2]) / 2.0, SHEET_MM[1] - top - BAND_MM / 2.0)
    d.status = ax.text(sx, sy, STATUS, ha="center", va="bottom", fontsize=FONT_STATUS, fontweight="bold", color=COLOR_STATUS)
    d.status_note = ax.text(sx, sy - k, STATUS_NOTE, ha="center", va="top", fontsize=FONT_HEAD, color=COLOR_STATUS)

    # стены: контур полной толщины по материалу несущего слоя — заливка со штриховкой без линии, линии контура отдельно
    local = S.merge([h.shape for h in m.holes if h.local])
    for mat, shape in m.groups.items():
        for i, poly in enumerate(S.parts(shape)):
            patch = PathPatch(ring_path(poly), fc="white", ec="black", lw=0, hatch=HATCH[mat], zorder=Z_WALL, gid="wall|%s|%d" % (mat, i))
            patch.set_hatch_linewidth(LW_HATCH)
            ax.add_patch(patch)
        solid = shape.boundary if local.is_empty else shape.boundary.difference(local.boundary)
        draw_lines(sheet, shapely.line_merge(solid), LW_CUT, zorder=Z_LINE, solid_capstyle="projecting", gid="outline")

    # проёмы: у окна по граням стены тонкие линии, у двери и арки просвет открыт; местное сечение — штриховым контуром
    for h in m.holes:
        if h.local:
            draw_lines(sheet, h.shape.boundary, LW_LOCAL, zorder=Z_LINE, ls=DASH, gid="local|%s" % h.name)
        elif h.fill and m.info[h.fill][0] == "IfcWindow":
            draw_lines(sheet, h.shape.boundary, LW_THIN, zorder=Z_LINE, gid="sill|%s" % h.name)
    for p in m.fills:
        for poly in S.parts(p.shape):
            ax.add_patch(PathPatch(ring_path(poly), fc=FILL.get(p.material, "white"), ec="black", lw=LW_THIN, zorder=Z_FILL,
                                   gid="%s|%s|%s" % (m.info[p.element][0], p.element, p.material)))

    # марки: стены — в теле стены, окна и двери — со стороны середины дома; у местного сечения рядом высота низа проёма
    d.marks, d.lows = [], {}
    for name in m.wall_names:
        bx0, by0, bx1, by1 = max(S.parts(m.drawn[name]), key=lambda q: q.area).bounds
        d.marks.append(ax.text((bx0 + bx1) / 2.0, (by0 + by1) / 2.0, T.mark(name), fontsize=FONT_MARK, fontweight="bold", ha="center", va="center", zorder=Z_TEXT,
                               rotation=0 if bx1 - bx0 > by1 - by0 else UPRIGHT, bbox={"fc": "white", "ec": "none", "pad": 0.4}))      # не размер: поле подложки марки, пункты
    for h in m.holes:
        if not h.fill:
            continue
        bx0, by0, bx1, by1 = h.shape.bounds
        hx0, hy0, hx1, hy1 = m.rect[h.wall]
        off, low = MARK_OFF_MM * k, LOW_OFF_MM * k
        if any(q.wall == h.wall and q.fill and q.z0 < h.z0 and q.shape.intersection(h.shape).area > 0 for q in m.holes):
            off += MARK_OVER_MM * k      # форточка над дверью: её марка — дальше от стены, за маркой двери
        if hx1 - hx0 > hy1 - hy0:        # стена вдоль X
            inward = 1 if cy > hy1 else -1
            pos = ((bx0 + bx1) / 2.0, (hy1 if inward > 0 else hy0) + inward * off)
            low_at, low_style = (pos[0], pos[1] + inward * low), {"ha": "center"}
        else:
            inward = 1 if cx > hx1 else -1
            pos = ((hx1 if inward > 0 else hx0) + inward * off, (by0 + by1) / 2.0)
            low_at, low_style = (pos[0] - inward * off / 2.0, pos[1] - low), {"ha": "left" if inward > 0 else "right"}
        d.marks.append(ax.text(pos[0], pos[1], T.mark(h.fill), fontsize=FONT_MARK, ha="center", va="center", zorder=Z_TEXT, color=COLOR_MARK))
        if h.local:
            d.lows[h.name] = ax.text(low_at[0], low_at[1], "низ %d" % SK.round_mm(h.z0), fontsize=FONT_MARK, va="center", zorder=Z_TEXT, color=COLOR_MARK, **low_style)
    d.room_texts = {}
    for r in m.rooms:
        d.room_texts[r.number] = ax.text(*r.center(), str(r.number), fontsize=FONT_ROOM, ha="center", va="center", zorder=Z_TEXT,
                                         bbox={"boxstyle": "circle,pad=0.25", "fc": "white", "ec": "black", "lw": LW_THIN})      # не размер: поле кружка в долях кегля

    # размеры снаружи: цепочка вдоль каждой наружной стены от угла до угла; габариты — следующей линией со сторон −Y и −X
    d.chains, shelf_side = {}, set()
    for name in m.wall_names:
        if not m.info[name][2]:
            continue
        b = m.rect[name]
        axis = "x" if b[2] - b[0] > b[3] - b[1] else "y"
        if axis == "x":
            side = 1 if (b[1] + b[3]) / 2.0 > cy else -1
            lo, hi, face, edge = gx0, gx1, (b[3] if side > 0 else b[1]), (gy1 if side > 0 else gy0)
        else:
            side = 1 if (b[0] + b[2]) / 2.0 > cx else -1
            lo, hi, face, edge = gy0, gy1, (b[2] if side > 0 else b[0]), (gx1 if side > 0 else gx0)
        links = S.links(m.drawn[name], {n: m.drawn[n] for n in m.wall_names if n != name}, axis, lo, hi, T.EPS)
        dim = SK.dimension(sheet, axis, [links[0][1]] + [e for _, _, e, _ in links], edge + side * DIM_OFF_MM * k, side, lo, face=face)
        d.chains[name] = (dim, links)
        if any(link.shelf for link in dim.links):
            shelf_side.add(("+" if side > 0 else "-") + ("Y" if axis == "x" else "X"))
    far = (DIM_OFF_MM + DIM_STEP_MM) * k
    d.gab = {"X": SK.dimension(sheet, "x", [gx0, gx1], gy0 - far, -1, gx0, face=gy0), "Y": SK.dimension(sheet, "y", [gy0, gy1], gx0 - far, -1, gy0, face=gx0)}

    # стороны (сторон света в проекте нет) и направления осей
    d.sides = []
    for label, last in (("-Y", far), ("+Y", DIM_OFF_MM * k), ("-X", far), ("+X", DIM_OFF_MM * k)):
        out = last + (SIDE_SHELF_MM if label in shelf_side and last < far else SIDE_OFF_MM) * k
        x, y = (cx, gy0 - out if label[0] == "-" else gy1 + out) if label[1] == "Y" else (gx0 - out if label[0] == "-" else gx1 + out, cy)
        d.sides.append(ax.text(x, y, "сторона %s" % label.replace("-", "−"), ha="center", va="center", fontsize=FONT_SIDE, rotation=0 if label[1] == "Y" else UPRIGHT, color=COLOR_SIDE))
    ox, oy = sheet.paper(left + COL_PAD_MM * 2, bottom + COL_PAD_MM * 2)
    for label, dx, dy in (("+X", 1, 0), ("+Y", 0, 1)):
        tip = (ox + dx * AXIS_MM * k, oy + dy * AXIS_MM * k)
        ax.annotate("", xy=tip, xytext=(ox, oy), arrowprops={"arrowstyle": "->", "lw": 0.6, "shrinkA": 0, "shrinkB": 0})      # не размер: толщина стрелки, пункты
        d.sides.append(ax.text(tip[0] + dx * 2 * k, tip[1] + dy * 2 * k, label, fontsize=FONT_MARK, ha="center", va="center"))

    # размеры внутри: место размерной линии выбирается так, чтобы она и её число не легли на уже стоящие надписи
    pad = ROOM_PAD_MM * k
    busy = [sheet.box(t) for t in d.marks + list(d.lows.values())]
    busy += [(b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad) for b in (sheet.box(t) for t in d.room_texts.values())]
    d.strips, d.cores = [], []

    def inner(axis, a0, a1, lo, hi, side, origin, aside=False):
        """Размер между a0 и a1 вдоль оси axis; линия — на одной из долей промежутка lo…hi поперёк."""
        tries = [lo + (hi - lo) * share for share in INNER_SHARES]
        for line in tries:
            strip, boxes = SK.dimension_boxes(sheet, axis, [a0, a1], line, side, origin, aside=aside)
            if not any(SK.hit(strip, t) for t in busy) and not any(SK.hit(b, t) for b in boxes for t in busy + d.strips):
                break
        else:
            line = tries[0]
        dim = SK.dimension(sheet, axis, [a0, a1], line, side, origin, aside=aside)
        busy.extend(dim.boxes)
        d.strips.append(dim.strip)
        d.cores.append(dim.core)
        return dim

    d.rooms = {r.number: (inner("x", r.x0, r.x1, r.y0, r.y1, 1, gx0), inner("y", r.y0, r.y1, r.x0, r.x1, -1, gy0)) for r in m.rooms}
    # толщина стены — звено «стена» наружной цепочки; у стены, которая в цепочки не попала, — свой размер поперёк неё
    in_chains = {ref for _, links in d.chains.values() for kind, _, _, ref in links if kind == "стена"}
    d.thick = {}
    for name in m.wall_names:
        if name in in_chains:
            continue
        x0, y0, x1, y1 = m.rect[name]
        d.thick[name] = inner("y", y0, y1, x0, x1, -1, gy0, True) if x1 - x0 > y1 - y0 else inner("x", x0, x1, y0, y1, 1, gx0, True)

    d.column, d.title, d.block = draw_column(sheet, m, types, statuses, notes)
    sheet.fig.canvas.draw()
    return d


def all_links(d):
    """Все звенья всех размеров листа с началом отсчёта округления: [(звено, начало)]."""
    gx0, gy0 = d.origin
    dims = [dim for dim, _ in d.chains.values()] + list(d.gab.values()) + [dim for pair in d.rooms.values() for dim in pair] + list(d.thick.values())
    return [(link, gx0 if dim.axis == "x" else gy0) for dim in dims for link in dim.links]


def check_sheet(m, d, walls, rooms, level):
    """Сверка листа: каждое число каждого размера — с таблицей плана, содержимое листа — с задуманным."""
    import shapely

    sheet, ax = d.sheet, d.sheet.ax
    by_name = {w.name: w for w in walls}
    ox0, oy0, ox1, oy1 = T.outline(walls)
    d.origin = m.outline[:2]

    # В. Размеры снаружи: габариты и цепочки. Ожидаемые числа — из таблицы плана тем же правилом округления
    written = {}
    for key, lo, hi in (("X", ox0, ox1), ("Y", oy0, oy1)):
        link, = d.gab[key].links
        written[key] = link.text.get_text()
        dhlib.check_close(link.value, hi - lo, TOL_MM, "габарит по наружным граням стен вдоль %s (на листе «%s»), мм" % (key, written[key]))
        dhlib.check(written[key] == str(SK.numbers([lo, hi], lo)[0]), "число габарита вдоль %s на листе «%s» — как по таблице плана «%d»" % (
            key, written[key], SK.numbers([lo, hi], lo)[0]))
    for name, (dim, links) in d.chains.items():
        w = by_name[name]
        key, lo = ("X", ox0) if w.axis == "x" else ("Y", oy0)
        expected, bad = expected_chain(w, walls)
        got_kinds = [(kind, ref) for kind, _, _, ref in links]
        same = not bad and got_kinds == [(s.kind, s.ref.name if s.kind == "стена" else None) for s in expected]
        if not same:        # расхождение показывается целиком: обе цепочки по звеньям
            dhlib.log("ЦЕПОЧКА %s из сечения IFC:" % name, ", ".join("%s %s" % (kind, T.fmt(b - a)) for kind, a, b, _ in links))
            dhlib.log("ЦЕПОЧКА %s по таблице плана:" % name, ", ".join("%s %s" % (s.kind, T.fmt(s.a1 - s.a0)) for s in expected), bad or "")
        dhlib.check(same, "цепочка стены %s из сечения IFC — те же звенья по порядку (и те же примыкающие стены), что в таблице плана: на листе %d, в таблице %d" % (
            T.mark(name), len(links), len(expected)))
        if not same:
            continue
        for n, (link, s) in enumerate(zip(dim.links, expected), 1):
            dhlib.check_close(link.value, s.a1 - s.a0, TOL_MM, "цепочка стены %s, звено %d (%s; на листе «%s»), мм" % (T.mark(name), n, s.kind, link.text.get_text()))
        texts = [link.text.get_text() for link in dim.links]
        want = SK.numbers([expected[0].a0] + [s.a1 for s in expected], lo)
        total = sum(int(t) for t in texts) if all(t.isdigit() for t in texts) else None
        dhlib.check(texts == [str(v) for v in want] and str(total) == written[key],
                    "цепочка стены %s: числа на листе — как по таблице плана с округлением координат (%s); их сумма %s = габарит на листе «%s»; на полках-выносках %d из %d" % (
                        T.mark(name), " + ".join(texts), total, written[key], sum(1 for link in dim.links if link.shelf), len(texts)))

    # Г. Размеры внутри: помещения в чистоте и толщины стен
    dhlib.check(len(m.rooms) == len(rooms) and all(r.is_rect for r in m.rooms),
                "помещения по стенам IFC: %d, все прямоугольные (по таблице плана %d)" % (len(m.rooms), len(rooms)))
    for r, t in zip(m.rooms, rooms) if len(m.rooms) == len(rooms) else ():
        for key, dim, size, a0, a1, lo in (("X", d.rooms[r.number][0], t.width, t.x0, t.x1, ox0), ("Y", d.rooms[r.number][1], t.depth, t.y0, t.y1, oy0)):
            link, = dim.links
            dhlib.check_close(link.value, size, TOL_MM, "помещение %d, размер в чистоте вдоль %s (на листе «%s», по таблице «%d»), мм" % (
                r.number, key, link.text.get_text(), SK.numbers([a0, a1], lo)[0]))
            dhlib.check(link.text.get_text() == str(SK.numbers([a0, a1], lo)[0]) and abs(link.a - a0) <= TOL_MM,
                        "помещение %d вдоль %s: число на листе «%s» и положение граней — как по таблице плана" % (r.number, key, link.text.get_text()))
    for w in walls:
        found = [link for dim, links in d.chains.values() for link, (kind, _, _, ref) in zip(dim.links, links) if kind == "стена" and ref == w.name]
        own = d.thick.get(w.name)
        if own:
            found += own.links
            lo = oy0 if w.axis == "x" else ox0
            want = SK.numbers([w.c - w.t / 2.0, w.c + w.t / 2.0], lo)[0]
            dhlib.check(own.links[0].text.get_text() == str(want), "толщина стены %s отдельным размером: на листе «%s», по таблице плана «%d»" % (
                T.mark(w.name), own.links[0].text.get_text(), want))
        worst = max((abs(link.value - w.t) for link in found), default=None)
        dhlib.check(found and worst <= TOL_MM, "толщина стены %s на листе: размеров %d (%s), по таблице плана %s мм, наибольшее отклонение %s" % (
            T.mark(w.name), len(found), ", ".join("«%s»" % link.text.get_text() for link in found) or "нет", T.fmt(w.t), worst))

    links = all_links(d)
    wrong = [link.text.get_text() for link, origin in links if link.text.get_text() != str(link.number) or link.number != SK.numbers([link.a, link.b], origin)[0]
             or link.text not in ax.texts or not link.text.get_visible()]
    dhlib.check(not wrong and links, "надпись каждого из %d размеров стоит на листе и равна проверенному значению с округлением координат до мм (не так: %s)" % (
        len(links), wrong or "—"))

    # А. Местные сечения на листе
    table = {o.name: o for w in walls for o in w.openings}
    want_low = {n: "низ %d" % SK.round_mm(o.z0) for n, o in table.items() if not o.z0 < level < o.z1}
    got_low = {n: t.get_text() for n, t in d.lows.items() if t in ax.texts}
    dashed = sorted({line.get_gid().split("|")[1] for line in ax.lines if (line.get_gid() or "").startswith("local|") and line.get_linestyle() != "-"})
    dhlib.check(got_low == {n: s for n, s in want_low.items() if table[n].element} and dashed == sorted(want_low),
                "местные сечения на листе: штриховым контуром %d (по таблице %d), подписи высоты низа — %s" % (
                    len(dashed), len(want_low), ", ".join("%s «%s»" % (T.mark(table[n].element), s) for n, s in sorted(got_low.items())) or "нет"))

    # Б. Что нарисовано: контуры стен без линий внутри, окна и двери, марки
    gids = [p.get_gid().split("|") for p in ax.patches if p.get_gid()]
    n_walls = {mat: sum(1 for g in gids if g[0] == "wall" and g[1] == mat) for mat in HATCH}
    hatched = sum(1 for p in ax.patches if (p.get_gid() or "").startswith("wall|") and p.get_hatch() and p.get_linewidth() == 0)
    dhlib.check(all(n_walls[mat] == len(S.parts(m.groups[mat])) for mat in HATCH) and hatched == sum(n_walls.values()) > 0,
                "на листе стены — контуры со штриховкой без своей линии: %s; слоёв отделки отдельными контурами нет" % ", ".join("«%s» %d" % kv for kv in n_walls.items()))
    outline = [shapely.LineString(line.get_xydata()) for line in ax.lines if line.get_gid() == "outline"]
    solid = shapely.union_all([g.buffer(-TOL_MM) for g in m.groups.values()])
    inside = sum(line.intersection(solid).length for line in outline)
    drawn_len, want_len = sum(line.length for line in outline), sum(g.length for g in m.groups.values()) - sum(
        h.shape.boundary.intersection(m.groups[m.core[h.wall]].boundary).length for h in m.holes if h.local)
    dhlib.check(outline and inside == 0 and abs(drawn_len - want_len) <= TOL_MM,
                "линии контура стен идут только по границе слитых контуров — в узлах стен линий нет: линий %d, длина внутри контуров %s мм, "
                "общая длина %s мм (граница контуров без откосов местных сечений %s мм)" % (len(outline), T.fmt(inside), T.fmt(drawn_len), T.fmt(want_len)))
    in_ifc = {c: sorted(n for n, v in m.info.items() if v[0] == c) for c in CLASSES}
    drawn = {c: sorted({g[1] for g in gids if g[0] == c}) for c in ("IfcWindow", "IfcDoor")}
    dhlib.check(drawn["IfcWindow"] == in_ifc["IfcWindow"] and drawn["IfcDoor"] == in_ifc["IfcDoor"],
                "на листе нарисованы все окна и двери из IFC: окон %d из %d, дверей %d из %d" % (
                    len(drawn["IfcWindow"]), len(in_ifc["IfcWindow"]), len(drawn["IfcDoor"]), len(in_ifc["IfcDoor"])))
    want = sorted(T.mark(n) for n in m.info)
    dhlib.check(sorted(t.get_text() for t in d.marks) == want and len(set(want)) == len(want), "марки стен, окон и дверей на листе — по именам IFC, без повторов (%d)" % len(want))
    dhlib.check(sorted(t.get_text() for t in d.room_texts.values()) == sorted(str(r.number) for r in rooms) and all(t in ax.texts for t in d.room_texts.values()),
                "номера помещений на листе — как в plan_rooms по таблице плана: %s" % ", ".join(sorted(t.get_text() for t in d.room_texts.values())))

    # Е. Лист: масштаб, название, статус, запреты
    for key, on_paper, expected in zip("XY", sheet.paper_mm((ox0, oy0), (ox1, oy1)), (ox1 - ox0, oy1 - oy0)):
        dhlib.check_close(on_paper * SCALE, expected, TOL_MM, "масштаб 1:%d выдержан вдоль %s: габарит на бумаге × %d, мм" % (SCALE, key, SCALE))
    dhlib.check(sheet.size == SK.A3_LANDSCAPE_MM and [round(v * SK.MM_PER_INCH, 3) for v in sheet.fig.get_size_inches()] == list(SK.A3_LANDSCAPE_MM),      # не размер: знаков при сравнении размера листа
                "лист A3 альбомный: %s × %s мм" % tuple(ru(v * SK.MM_PER_INCH) for v in sheet.fig.get_size_inches()))
    texts = [t.get_text() for t in ax.texts]
    flat = [" ".join(s.split()) for s in texts]
    biggest = max(t.get_fontsize() for t in ax.texts)
    dhlib.check(d.title in ax.texts and d.title.get_text() == TITLE and "Масштаб 1:%d" % SCALE in texts, "на листе название «%s» и масштаб 1:%d" % (TITLE, SCALE))
    dhlib.check(d.status in ax.texts and d.status.get_text() == STATUS and "ПРЕДВАРИТЕЛЬНО" in STATUS and d.status.get_fontsize() == biggest and STATUS_NOTE in texts,
                "отметка статуса «%s» — самая крупная надпись листа (кегль %s), под ней «%s»" % (d.status.get_text(), ru(d.status.get_fontsize()), STATUS_NOTE))
    dhlib.check(any(WINDOWS_NOTE in s for s in flat) and any("открывани" in s and "не показан" in s for s in flat) and any("местным сечением" in s for s in flat) == bool(want_low),
                "в пояснениях есть строки об окнах «на глаз», о дверях без дуги открывания и о местных сечениях")
    cardinal = [s for s in texts if re.search(r"север|юг|запад|восто", s.lower())]
    dhlib.check(not cardinal, "на листе нет сторон света (надписей %d, со сторонами света %d)" % (len(texts), len(cardinal)))
    clash = SK.overlaps(sheet, ax.texts)
    dhlib.check(not clash, "надписи на листе не накладываются друг на друга (надписей %d, наложений %d: %s)" % (len(ax.texts), len(clash), clash[:3] or "—"))      # не размер: сколько наложений показать
    out = SK.outside(sheet, ax.texts)
    over = [t.get_text()[:20] for t in d.column if sheet.box(t)[0] < d.block[0]]      # не размер: сколько знаков надписи показать
    dhlib.check(not out and not over, "все надписи внутри рамки листа, надписи правой колонки — внутри колонки (за рамкой %d, за колонкой %d: %s)" % (len(out), len(over), (out + over)[:3] or "—"))      # не размер: сколько надписей показать
    labels = [sheet.box(t) for t in d.marks + list(d.lows.values()) + list(d.room_texts.values())] + [sheet.box(link.text) for link, _ in links]
    through = SK.crossed(d.cores, labels)
    dhlib.check(not through, "размерные линии внутри дома не проходят через марки, номера помещений и числа размеров (линий %d, надписей %d, пересечений %d)" % (
        len(d.cores), len(labels), len(through)))


def main():
    import ifcopenshell

    started = time.time()
    for module in (S, SK, plan_rooms):
        failed, count = module.self_test()
        for line in failed:
            dhlib.log("ПРИМЕР НЕ ПРОШЁЛ:", module.__name__, "—", line)
        dhlib.check(not failed, "функции модуля %s на маленьких примерах: примеров %d, не прошло %d" % (module.__name__, count, len(failed)))
        if failed:
            raise ValueError("модуль %s не прошёл самопроверку — лист не строится" % module.__name__)

    walls = T.walls_of(BUILDING, WT.wall_thickness)
    rooms = plan_rooms.rooms(walls, TOL_MM)
    floor = floor_level()
    level, (lo, hi), base = cut_level(walls)
    dhlib.log("плоскость разреза: %s мм над чистым полом (промежуток %s…%s мм, базовый уровень %s мм — 1/%d высоты этажа), %s мм от нуля модели" % (
        T.fmt(level), T.fmt(lo), T.fmt(hi), T.fmt(base), LEVEL_PARTS, T.fmt(floor + level)))
    edges = sorted({v for w in walls for o in w.openings for v in (o.z0, o.z1)})
    dhlib.check(lo - T.EPS <= base < hi - T.EPS and not any(lo + T.EPS < e < hi - T.EPS for e in edges) and abs(level - (lo + hi) / 2.0) <= T.EPS,
                "плоскость разреза %s мм над полом — в середине промежутка %s…%s мм между соседними низами и верхами проёмов таблицы, в который попал базовый уровень %s мм" % (
                    T.fmt(level), T.fmt(lo), T.fmt(hi), T.fmt(base)))

    f = ifcopenshell.open(IFC_PATH)
    m = read_model(f, level, floor)
    check_model(f, m, walls, level, floor)
    cut_done = time.time()

    types, statuses = wall_types(walls)
    local = [T.mark(h.fill or h.name) for h in m.holes if h.local]
    notes = [
        "Плоскость разреза — %s мм над чистым полом: середина промежутка высот %s…%s мм между низами и верхами проёмов, в который попадает треть высоты этажа." % (
            ru(level), ru(lo), ru(hi)),
        "Стена показана одним контуром полной толщины вместе с отделкой; размеры — по этим граням. Состав стен — в таблице «Типы стен».",
        "С — несущая стена, П — перегородка, О — окно, Д — дверь; число в кружке — номер помещения (названий помещений пока нет).",
        "Двери: направление открывания в модели не записано, дуга открывания не показана.",
        WINDOWS_NOTE + ".",
        "Размеры — в мм, взяты из сечения модели IFC. До целого мм округлены расстояния от угла дома (−X, −Y); число размера — разность соседних, поэтому сумма цепочки равна габариту.",
        "Толщина стены — звено наружной цепочки там, где стена подходит к наружной стене; у остальных стен — отдельный размер.",
        "Стороны дома названы по осям модели.",
    ]
    if local:
        notes.insert(1, "Проёмы, которые плоскость разреза не пересекла (%s), показаны местным сечением на середине своей высоты: контур проёма — штриховой, "
                        "рядом — высота низа проёма над чистым полом («низ …»)." % ", ".join(local))
    d = draw_sheet(m, types, statuses, notes)
    check_sheet(m, d, walls, rooms, level)

    out = dhlib.out_dir("sheets")
    pdf, png = os.path.join(out, "plan_e1.pdf"), os.path.join(out, "plan_e1.png")
    d.sheet.save(pdf, png, PNG_DPI)
    pages = SK.pdf_pages(pdf)
    dhlib.check(pages == 1, "записан %s: страниц в файле %d" % (os.path.relpath(pdf, dhlib.ROOT), pages))
    spread = SK.png_spread(png)
    dhlib.check(spread > dhlib.FLAT_SPREAD, "записан %s: картинка не однотонная (разброс яркости %.2f)" % (os.path.relpath(png, dhlib.ROOT), spread))
    dhlib.log("время, с: сечение и сверки модели %.1f, лист и проверки %.1f, всего %.1f" % (cut_done - started, time.time() - cut_done, time.time() - started))


if __name__ == "__main__":
    dhlib.run(main)
