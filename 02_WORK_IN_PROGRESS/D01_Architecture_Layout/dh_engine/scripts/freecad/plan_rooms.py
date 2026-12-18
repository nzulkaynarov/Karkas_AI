"""Помещения по плану: области внутри дома, не занятые стенами. Модуль, сам не запускается.

Откуда: прямоугольники стен из таблицы плана (plan_table.Wall.rect()). Проёмы считаются закрытыми —
помещение ограничено стенами целиком. Названий помещений здесь нет (их даёт владелец, шаг R4.13 плана):
помещение узнаётся по номеру — слева направо (по X), в одном столбце снизу вверх (по Y).

Нужен листу плана (размеры помещений в чистоте) и листу обмера (диагонали: по ним видно, прямые ли углы).

Подключение в скрипте:
    import plan_rooms
    for room in plan_rooms.rooms(walls, dhlib.TOL_MM): ...
"""
import math

import shapely

GRID = 0.001        # не размер: сетка округления координат перед сложением фигур, мм (без неё соседние стены не сливаются)


class Room:
    """Помещение: номер, контур, габарит в чистоте, мм. У прямоугольного есть ширина, глубина и диагональ."""

    def __init__(self, number, shape, tol):
        self.number, self.shape = number, shape
        self.x0, self.y0, self.x1, self.y1 = shape.bounds
        box = shapely.box(self.x0, self.y0, self.x1, self.y1)
        # Прямоугольное — если контур отличается от своего габарита не больше, чем полоской шириной в допуск
        self.is_rect = box.symmetric_difference(shape).area <= tol * box.length
        self.width, self.depth = self.x1 - self.x0, self.y1 - self.y0      # вдоль X и вдоль Y
        self.diagonal = math.hypot(self.width, self.depth) if self.is_rect else None
        self.area = shape.area

    def center(self):
        """Точка внутри помещения для подписи (у непрямоугольного — не обязательно середина габарита)."""
        p = self.shape.representative_point()
        return p.x, p.y


def rooms_of(rects, tol):
    """Помещения между прямоугольниками стен [(x0, y0, x1, y1), …]: части габарита стен, не занятые стенами.

    Возвращает [Room] по порядку номеров. Нет стен — ValueError.
    """
    rects = list(rects)
    if not rects:
        raise ValueError("помещения без стен не определены")
    solid = shapely.union_all([shapely.set_precision(shapely.box(*r), GRID) for r in rects])
    x0, y0, x1, y1 = solid.bounds
    free = shapely.set_precision(shapely.box(x0, y0, x1, y1), GRID).difference(solid)
    parts = [p for p in shapely.get_parts(free) if p.geom_type == "Polygon" and not p.is_empty]
    parts.sort(key=lambda p: (round(p.bounds[0] / tol), round(p.bounds[1] / tol)))
    return [Room(i, p, tol) for i, p in enumerate(parts, 1)]


def rooms(walls, tol):
    """Помещения постройки по её стенам из таблицы плана (список plan_table.Wall)."""
    return rooms_of([w.rect() for w in walls], tol)


def self_test():
    """Испытание на выдуманном домике 10 × 6 со стенами толщиной 1 и одной перегородкой: (непрошедшие, число примеров)."""
    tol = 0.01      # не размер: допуск выдуманного примера
    # не размер: выдуманный пример — четыре наружные стены и перегородка поперёк на X от 4 до 5
    house = [(0, 0, 10, 1), (0, 5, 10, 6), (0, 1, 1, 5), (9, 1, 10, 5), (4, 1, 5, 5)]
    two = rooms_of(house, tol)
    # не размер: тот же домик, но перегородка не доходит до верхней стены — помещение одно и оно не прямоугольное
    one = rooms_of(house[:4] + [(4, 1, 5, 3)], tol)
    samples = [
        ("помещений в домике с перегородкой", len(two), 2),
        ("номера идут слева направо", [(r.number, r.x0) for r in two], [(1, 1.0), (2, 5.0)]),
        ("габарит первого помещения", (two[0].x0, two[0].y0, two[0].x1, two[0].y1), (1.0, 1.0, 4.0, 5.0)),
        ("ширина и глубина первого", (two[0].width, two[0].depth), (3.0, 4.0)),
        ("диагональ помещения 3 × 4", two[0].diagonal, 5.0),      # не размер: египетский треугольник
        ("площадь второго помещения", two[1].area, 16.0),      # не размер: 4 × 4 в выдуманном примере
        ("оба помещения прямоугольные", [r.is_rect for r in two], [True, True]),
        ("перегородка не до конца — помещение одно", len(one), 1),
        ("и оно не прямоугольное", one[0].is_rect, False),
        ("у непрямоугольного диагонали нет", one[0].diagonal, None),
        ("площадь: всё внутри минус перегородка", one[0].area, 8 * 4 - 1 * 2),      # не размер: выдуманный пример
        ("точка подписи лежит внутри помещения", one[0].shape.contains(shapely.Point(*one[0].center())), True),
    ]
    failed = []
    for what, got, want in samples:
        same = abs(got - want) < tol if isinstance(want, float) else got == want
        if not same:
            failed.append("%s: получено %s, ожидалось %s" % (what, got, want))
    try:
        rooms_of([], tol)
        failed.append("помещения без стен обязаны быть отказом")
    except ValueError:
        pass
    return failed, len(samples) + 1
