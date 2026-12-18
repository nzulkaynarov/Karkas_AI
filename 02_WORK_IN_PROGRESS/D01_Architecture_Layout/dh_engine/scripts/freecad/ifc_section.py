"""Сечение тел IFC горизонтальной плоскостью и слияние контуров сечения. Модуль, сам не запускается.

Откуда: опыт шага 6.1 плана (способ 1 в docs/api-notes.md, «План этажа из IFC»). Нужен листам-планам.

Как устроено: тело элемента (слой стены, рама, стекло, полотно, проём) берётся из IFC сеткой треугольников
(bodies), треугольники пересекаются с плоскостью Z = z (slice_mesh), отрезки собираются в замкнутые контуры
(contours). Контуры соседних тел сливаются в один (merge): координаты перед слиянием округляются до сетки
GRID_MM — иначе общая грань двух тел, посчитанная с разницей в последнем знаке, оставляет их раздельными.
Тем же сечением вторым, независимым средством даёт сериализатор SVG из ifcopenshell (svg_areas) — для сверки.

Единицы: миллиметры (IFC хранит метры — bodies переводит). Числа в этом модуле — технические величины
и выдуманные примеры самопроверки, размеров дома здесь нет.

Подключение в скрипте:
    import ifc_section as S
    pieces = S.cut(S.bodies(f, elements), z)
"""
import xml.etree.ElementTree as ET

import numpy as np
import shapely

MM_PER_M = 1000.0            # не размер: метры IFC → миллиметры
GRID_MM = 0.001              # не размер: сетка, до которой округляются координаты контуров сечения, мм
SVG_NS, IFC_NS = "http://www.w3.org/2000/svg", "http://www.ifcopenshell.org/ns"


class Body:
    """Одно тело элемента IFC: имя элемента, материал (имя стиля тела или None), треугольники n × 3 × 3, мм."""

    def __init__(self, element, material, tri):
        self.element, self.material, self.tri = element, material, tri


class Piece:
    """Сечение одного тела: имя элемента, материал, контуры shapely, мм."""

    def __init__(self, element, material, shape):
        self.element, self.material, self.shape = element, material, shape


def slice_mesh(tri, z):
    """Отрезки пересечения треугольников (массив n × 3 × 3) с плоскостью Z = z: [[(x, y), (x, y)]].

    Вершина ровно на плоскости считается лежащей ниже неё: тогда треугольник даёт не больше одного отрезка, а отрезки
    замкнутого тела смыкаются в контуры. Точка на ребре считается всегда от нижней вершины к верхней — у двух
    соседних треугольников она получается одинаковой до последнего знака.
    """
    segs = []
    for t, up in zip(tri, tri[:, :, 2] > z):
        pts = []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            if up[i] != up[j]:
                lo, hi = (t[i], t[j]) if up[j] else (t[j], t[i])
                k = (z - lo[2]) / (hi[2] - lo[2])
                pts.append((float(lo[0] + k * (hi[0] - lo[0])), float(lo[1] + k * (hi[1] - lo[1]))))
        if pts and pts[0] != pts[1]:
            segs.append(pts)
    return segs


def contours(segs):
    """Отрезки сечения → замкнутые контуры (Polygon или MultiPolygon; пустой Polygon, если контуров нет).

    Координаты округляются до сетки GRID_MM, лишние точки на прямых убираются.
    """
    if not segs:
        return shapely.Polygon()
    shape = shapely.set_precision(shapely.build_area(shapely.MultiLineString(segs)), GRID_MM).simplify(0)
    return shapely.Polygon() if shape.is_empty else shape


def merge(shapes):
    """Слияние контуров в один: соседние (с общей гранью) и перекрывающиеся становятся одной фигурой без линий внутри."""
    shapes = [shapely.set_precision(s, GRID_MM) for s in shapes if not s.is_empty]
    if not shapes:
        return shapely.Polygon()
    return shapely.set_precision(shapely.union_all(shapes), GRID_MM).simplify(0)


def subtract(shape, holes):
    """Фигура без вырезов (список фигур) — на той же сетке, что merge."""
    if shape.is_empty:
        return shapely.Polygon()
    rest = shapely.set_precision(shape.difference(merge(holes)), GRID_MM).simplify(0)
    return shapely.Polygon() if rest.is_empty else rest


def parts(shape):
    """Отдельные контуры фигуры: список Polygon (у пустой фигуры — пустой)."""
    return [p for p in shapely.get_parts(shape) if p.geom_type == "Polygon" and not p.is_empty]


def bodies(f, elements):
    """Тела элементов IFC в мировых координатах: [Body] — по записи на каждое тело (слой стены, раму, стекло…).

    Какому телу принадлежит треугольник, говорит номер тела IFC; материал тела — имя его стиля (в модели проекта
    стиль назван как материал), у тела без стиля (проём) — None.
    """
    import ifcopenshell.geom
    import ifcopenshell.util.shape as us

    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    out = []
    for el in elements:
        geo = ifcopenshell.geom.create_shape(st, el).geometry
        verts = us.get_vertices(geo) * MM_PER_M
        faces = us.get_faces(geo)
        items = us.get_faces_representation_item_ids(geo)       # номер тела IFC у каждого треугольника
        for item in dict.fromkeys(items.tolist()):
            styles = [s.Name for styled in f.by_id(item).StyledByItem for s in styled.Styles]
            out.append(Body(el.Name, styles[0] if styles else None, verts[faces[items == item]]))
    return out


def cut(bodies_, z):
    """Сечение тел плоскостью Z = z: [Piece] — по записи на каждое тело, которое плоскость пересекла."""
    pieces = []
    for b in bodies_:
        shape = contours(slice_mesh(b.tri, z))
        if not shape.is_empty:
            pieces.append(Piece(b.element, b.material, shape))
    return pieces


def extent(bodies_):
    """Габарит каждого элемента по всем его телам: {имя: (x0, y0, z0, x1, y1, z1)}."""
    lo, hi = {}, {}
    for b in bodies_:
        pts = b.tri.reshape(-1, 3)      # не размер: три координаты вершины
        a, c = pts.min(axis=0), pts.max(axis=0)
        lo[b.element] = np.minimum(lo.get(b.element, a), a)
        hi[b.element] = np.maximum(hi.get(b.element, c), c)
    return {name: tuple(float(v) for v in lo[name]) + tuple(float(v) for v in hi[name]) for name in lo}


def svg_areas(f, elements, z):
    """Площадь сечения каждого элемента, мм², вторым способом: сериализатор SVG из ifcopenshell. {имя: площадь}.

    Элемента, который плоскость не пересекла, в ответе нет. Пути сериализатора не несут материала, поэтому рисовать
    по ним штриховку нельзя — это только сверка сечения, полученного по сетке.
    """
    import ifcopenshell.geom

    wrap = ifcopenshell.ifcopenshell_wrapper
    st = ifcopenshell.geom.settings()
    st.set("dimensionality", wrap.SURFACES_AND_SOLIDS)
    st.set("iterator-output", wrap.NATIVE)
    st.set("element-hierarchy", True)
    st.set("section-height", z / MM_PER_M)
    st.set("svg-project", False)          # только сечение, без вида на то, что ниже плоскости
    st.set("svg-xmlns", True)
    buf = ifcopenshell.geom.serializers.buffer()
    writer = ifcopenshell.geom.serializers.svg(buf, st)
    writer.setFile(f)
    for elem in ifcopenshell.geom.iterator(st, f, include=elements):
        writer.write(elem)
    writer.finalize()
    areas = {}
    for group in ET.fromstring(buf.get_value()).iter("{%s}g" % SVG_NS):
        name = group.get("{%s}name" % IFC_NS)
        for path in group.findall("{%s}path" % SVG_NS):      # путь — одно тело: «M x,y L x,y … M …», метры, Y с обратным знаком
            shape = shapely.Polygon()
            for ring in path.get("d").split("M")[1:]:
                shape = shape.symmetric_difference(shapely.Polygon([tuple(float(c) for c in p.split(",")) for p in ring.split("L")]))
            areas[name] = areas.get(name, 0) + shape.area * MM_PER_M ** 2
    return areas


def links(shape, others, axis, lo, hi, eps):
    """Размерная цепочка вдоль стены по контурам сечения: [(вид звена, от, до, имя примыкающей стены или None)].

    shape — сечение самой стены (её куски между проёмами); others — {имя: сечение другой стены}; axis — «x» или «y»,
    вдоль какой оси идёт стена; lo…hi — откуда и докуда вести цепочку (стена может быть короче: тогда в цепочку
    попадают и стены, закрывающие углы). Простенок — кусок сечения самой стены; проём — разрыв; стена — место,
    где к полосе стены примыкает сечение другой стены (её толщина). eps — допуск сравнения координат.
    """
    i = 0 if axis == "x" else 1
    x0, y0, x1, y1 = shape.bounds
    strip = shapely.box(lo, y0, hi, y1) if axis == "x" else shapely.box(x0, lo, x1, hi)      # полоса стены на всю длину цепочки

    def span(p):
        return max(p.bounds[i], lo), min(p.bounds[i + 2], hi)

    solid = [span(p) for p in parts(shape)]
    abut = []
    for name, other in others.items():
        for p in parts(other):
            a, b = span(p)
            if p.distance(strip) <= eps and b - a > eps:
                abut.append((a, b, name))
    marks = []
    for m in sorted([lo, hi] + [v for s in solid + abut for v in s[:2]]):
        if not marks or m - marks[-1] > eps:
            marks.append(m)
    out = []
    for a, b in zip(marks, marks[1:]):
        mid = (a + b) / 2
        ref = next((name for s, e, name in abut if s < mid < e), None)
        kind = "стена" if ref else "простенок" if any(s < mid < e for s, e in solid) else "проём"
        out.append((kind, a, b, ref))
    return out


def _box(x0, y0, z0, x1, y1, z1):
    """Сетка ящика: 12 треугольников (выдуманные тела для самопроверки)."""
    v = np.array([(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)], dtype=float)
    # не размер: номера вершин ящика — по два треугольника на грань
    faces = [(0, 1, 3), (0, 3, 2), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 3, 7), (1, 7, 5)]
    return v[np.array(faces)]


def _tube(outer, inner, z0, z1):
    """Сетка ящика со сквозным вертикальным отверстием: боковые стенки снаружи и внутри (крышки плоскость сечения не задевают)."""
    tri = []
    for x0, y0, x1, y1 in (outer, inner):
        ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
            tri += [[(ax, ay, z0), (bx, by, z0), (bx, by, z1)], [(ax, ay, z0), (bx, by, z1), (ax, ay, z1)]]
    return np.array(tri, dtype=float)


def _octahedron():
    """Сетка октаэдра: четыре вершины по экватору на Z = 0, две — на Z = ±1."""
    eq = [(1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0)]
    tri = [[a, b, top] for a, b in zip(eq, eq[1:] + eq[:1]) for top in ((0, 0, 1), (0, 0, -1))]
    return np.array(tri, dtype=float)


def _samples():
    """Маленькие выдуманные примеры: (что проверяем, получено, ожидалось). Ответы посчитаны руками."""
    # не размер: выдуманные примеры, к дому отношения не имеют
    cube = _box(0, 0, 0, 2, 2, 2)
    mid = contours(slice_mesh(cube, 1))
    tube = contours(slice_mesh(_tube((0, 0, 6, 6), (2, 2, 4, 4), 0, 3), 1))
    octa = _octahedron()
    layers = [Body("W", "штукатурка", _box(0, 0, 0, 1, 5, 3)), Body("W", "кирпич", _box(1, 0, 0, 3, 5, 3)), Body("V", None, _box(7, 7, 4, 8, 8, 9))]
    pieces = cut(layers, 2)
    joined = merge([p.shape for p in pieces])
    near = merge([shapely.box(0, 0, 4, 1), shapely.box(4 + 1e-9, 0, 6, 1)])       # общая грань отличается в последнем знаке
    tee = merge([shapely.box(0, 0, 9, 1), shapely.box(4, 1, 5, 6)])
    apart = merge([shapely.box(0, 0, 1, 1), shapely.box(3, 0, 4, 1)])
    wall = merge([shapely.box(0, 0, 4, 1), shapely.box(6, 0, 10, 1)])             # стена вдоль X с проёмом от 4 до 6
    others = {"B": shapely.box(8, 1, 9, 5), "C": shapely.box(-1, 0, 0, 5), "D": shapely.box(2, 3, 3, 5)}
    return [
        ("куб 2 × 2 × 2 посередине: площадь сечения", mid.area, 4.0),
        ("куб посередине: габарит сечения", mid.bounds, (0.0, 0.0, 2.0, 2.0)),
        ("куб посередине: один контур из четырёх углов", (len(parts(mid)), len(mid.exterior.coords) - 1), (1, 4)),
        ("куб: число отрезков сечения (по одному на треугольник боковых граней)", len(slice_mesh(cube, 1)), 8),
        ("куб с отверстием: площадь 6 × 6 без 2 × 2", tube.area, 32.0),
        ("куб с отверстием: один контур с одним отверстием", (len(parts(tube)), len(tube.interiors)), (1, 1)),
        ("плоскость выше тела: отрезков нет", slice_mesh(cube, 5), []),
        ("плоскость выше тела: контур пустой", contours(slice_mesh(cube, 5)).is_empty, True),
        ("плоскость ровно по верхней грани: вершины на плоскости считаются ниже, сечения нет", contours(slice_mesh(cube, 2)).is_empty, True),
        ("плоскость ровно по нижней грани: сечение — весь квадрат", contours(slice_mesh(cube, 0)).area, 4.0),
        ("октаэдр, вершины экватора ровно на плоскости: квадрат с диагональю 2", contours(slice_mesh(octa, 0)).area, 2.0),
        ("октаэдр на половине высоты: квадрат вдвое меньше по стороне", contours(slice_mesh(octa, 0.5)).area, 0.5),
        ("сечение двух слоёв и тела мимо плоскости: кусков два, со своими материалами", [(p.element, p.material) for p in pieces], [("W", "штукатурка"), ("W", "кирпич")]),
        ("площади слоёв 1 × 5 и 2 × 5", [p.shape.area for p in pieces], [5.0, 10.0]),
        ("слияние двух слоёв: один контур из четырёх углов", (len(parts(joined)), len(joined.exterior.coords) - 1, joined.area), (1, 4, 15.0)),
        ("слияние при разнице в последнем знаке: один контур", (len(parts(near)), round(near.area, 6)), (1, 6.0)),
        ("слияние стены и примыкающей к ней: один контур из восьми углов", (len(parts(tee)), len(tee.exterior.coords) - 1, tee.area), (1, 8, 14.0)),
        ("слияние раздельных: два контура", len(parts(apart)), 2),
        ("слияние пустого списка: пусто", merge([]).is_empty, True),
        ("вырез посередине делит полосу надвое", sorted(p.bounds for p in parts(subtract(shapely.box(0, 0, 10, 1), [shapely.box(4, -1, 6, 2)]))),
         [(0.0, 0.0, 4.0, 1.0), (6.0, 0.0, 10.0, 1.0)]),
        ("вырез всей фигуры: пусто", subtract(shapely.box(0, 0, 1, 1), [shapely.box(-1, -1, 2, 2)]).is_empty, True),
        ("габарит элемента по всем его телам", extent(layers)["W"], (0.0, 0.0, 0.0, 3.0, 5.0, 3.0)),
        ("цепочка: простенок, проём, простенок, примыкающая стена, простенок (стена поодаль не в счёт)", links(wall, others, "x", 0, 10, 0.01),
         [("простенок", 0.0, 4.0, None), ("проём", 4.0, 6.0, None), ("простенок", 6.0, 8.0, None), ("стена", 8.0, 9.0, "B"), ("простенок", 9.0, 10.0, None)]),
        ("цепочка до угла: первой идёт стена, закрывающая угол", links(wall, others, "x", -1, 10, 0.01)[:2],
         [("стена", -1.0, 0.0, "C"), ("простенок", 0.0, 4.0, None)]),
        ("цепочка стены вдоль Y", links(shapely.box(8, 1, 9, 5), {"A": wall}, "y", 0, 5, 0.01), [("стена", 0.0, 1.0, "A"), ("простенок", 1.0, 5.0, None)]),
    ]


def self_test():
    """Испытание функций модуля на маленьких примерах: список непрошедших (пустой — всё верно) и число примеров."""
    tol = 1e-9      # не размер: допуск сравнения чисел в выдуманных примерах
    failed = []
    samples = _samples()
    for what, got, want in samples:
        same = abs(got - want) < tol if isinstance(want, float) else got == want
        if not same:
            failed.append("%s: получено %s, ожидалось %s" % (what, got, want))
    return failed, len(samples)
