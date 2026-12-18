"""Прямоугольники в плане и ящики в пространстве: площадь объединения, остаток после вычитания,
подрезка полос в узлах, объём пересечения тел. Модуль, сам не запускается.

Прямоугольник — (x0, y0, x1, y1), ящик — (x0, y0, z0, x1, y1, z1); стороны параллельны осям.
Единицы — любые, одинаковые у всех аргументов. Функции испытываются на маленьких примерах:
self_test() вызывает сборка дома перед работой.
"""

EPS = 1e-6      # не размер: совпадающими считаются координаты ближе этого (в тех же единицах, что аргументы)


def _cuts(values):
    """Отсортированные координаты без повторов (ближе EPS — одна координата)."""
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > EPS:
            out.append(v)
    return out


def _inside(x, y, r):
    return r[0] < x < r[2] and r[1] < y < r[3]


def area(r):
    return max(r[2] - r[0], 0) * max(r[3] - r[1], 0)


def clip(r, bounds):
    """Часть прямоугольника r внутри bounds; None, если её нет."""
    c = (max(r[0], bounds[0]), max(r[1], bounds[1]), min(r[2], bounds[2]), min(r[3], bounds[3]))
    return c if c[2] - c[0] > EPS and c[3] - c[1] > EPS else None


def union_area(rects):
    """Площадь объединения прямоугольников: место, накрытое дважды, считается один раз."""
    xs, ys = _cuts([v for r in rects for v in (r[0], r[2])]), _cuts([v for r in rects for v in (r[1], r[3])])
    total = 0
    for xa, xb in zip(xs, xs[1:]):
        for ya, yb in zip(ys, ys[1:]):
            if any(_inside((xa + xb) / 2, (ya + yb) / 2, r) for r in rects):
                total += (xb - xa) * (yb - ya)
    return total


def free_rects(bounds, blocked):
    """bounds минус все blocked: список непересекающихся прямоугольников, вместе покрывающих остаток."""
    blocked = [c for c in (clip(r, bounds) for r in blocked) if c]
    xs = _cuts([bounds[0], bounds[2]] + [v for r in blocked for v in (r[0], r[2])])
    ys = _cuts([bounds[1], bounds[3]] + [v for r in blocked for v in (r[1], r[3])])
    done, growing = [], {}          # growing: (x0, x1) → [x0, y0, x1, y1] — прямоугольник, который ещё растёт по Y
    for ya, yb in zip(ys, ys[1:]):
        runs, start = [], None
        for xa, xb in zip(xs, xs[1:]):
            free = not any(_inside((xa + xb) / 2, (ya + yb) / 2, r) for r in blocked)
            if free and start is None:
                start = xa
            if not free and start is not None:
                runs.append((start, xa))
                start = None
        if start is not None:
            runs.append((start, xs[-1]))
        for key in [k for k in growing if k not in runs]:
            done.append(tuple(growing.pop(key)))
        for run in runs:
            if run in growing:
                growing[run][3] = yb
            else:
                growing[run] = [run[0], ya, run[1], yb]
    done += [tuple(r) for r in growing.values()]
    return sorted(done)


def trim_strip(rect, axis, placed):
    """Полоса rect вдоль оси axis («x» или «y»), подрезанная об уже уложенные полосы placed.

    Уложенная полоса обязана перекрывать конец новой на всю её ширину — тогда остаток снова
    прямоугольник. Иначе ValueError: узел такого вида функция не разбирает, а угадывать нельзя.
    """
    swap = axis == "y"

    def along(r):       # (вдоль от, вдоль до, поперёк от, поперёк до)
        return (r[1], r[3], r[0], r[2]) if swap else (r[0], r[2], r[1], r[3])

    a0, a1, c0, c1 = along(rect)
    for q in placed:
        qa0, qa1, qc0, qc1 = along(q)
        if min(a1, qa1) - max(a0, qa0) <= EPS or min(c1, qc1) - max(c0, qc0) <= EPS:
            continue
        if qc0 > c0 + EPS or qc1 < c1 - EPS:
            raise ValueError("полоса %s перекрыта полосой %s не на всю ширину" % (rect, q))
        if qa0 <= a0 + EPS and qa1 < a1 - EPS:
            a0 = qa1
        elif qa1 >= a1 - EPS and qa0 > a0 + EPS:
            a1 = qa0
        else:
            raise ValueError("полоса %s перекрыта полосой %s посередине или целиком" % (rect, q))
    return (c0, a0, c1, a1) if swap else (a0, c0, a1, c1)


def _in_box(p, b):
    return b[0] < p[0] < b[3] and b[1] < p[1] < b[4] and b[2] < p[2] < b[5]


def common_volume(plus_a, minus_a, plus_b, minus_b):
    """Объём общей части двух тел. Тело — объединение ящиков plus без ящиков minus (вырезы)."""
    if not plus_a or not plus_b:
        return 0
    lo = [max(min(b[i] for b in plus_a), min(b[i] for b in plus_b)) for i in range(3)]      # не размер: три оси
    hi = [min(max(b[i + 3] for b in plus_a), max(b[i + 3] for b in plus_b)) for i in range(3)]      # не размер: три оси
    if any(hi[i] - lo[i] <= EPS for i in range(3)):      # не размер: три оси
        return 0
    boxes = plus_a + minus_a + plus_b + minus_b
    cuts = [_cuts([lo[i], hi[i]] + [v for b in boxes for v in (b[i], b[i + 3]) if lo[i] < v < hi[i]]) for i in range(3)]      # не размер: три оси
    total = 0
    for xa, xb in zip(cuts[0], cuts[0][1:]):
        for ya, yb in zip(cuts[1], cuts[1][1:]):
            for za, zb in zip(cuts[2], cuts[2][1:]):
                p = ((xa + xb) / 2, (ya + yb) / 2, (za + zb) / 2)
                in_a = any(_in_box(p, b) for b in plus_a) and not any(_in_box(p, b) for b in minus_a)
                if in_a and any(_in_box(p, b) for b in plus_b) and not any(_in_box(p, b) for b in minus_b):
                    total += (xb - xa) * (yb - ya) * (zb - za)
    return total


def _samples():
    """Маленькие выдуманные примеры для испытания функций: (что проверяем, получено, ожидалось)."""
    # не размер: выдуманные примеры, к дому отношения не имеют
    return [
        ("площадь объединения двух перекрывающихся", union_area([(0, 0, 4, 2), (3, 0, 6, 2)]), 12),
        ("площадь объединения с вложенным", union_area([(0, 0, 10, 10), (2, 2, 3, 3)]), 100),
        ("площадь объединения раздельных", union_area([(0, 0, 1, 1), (5, 5, 7, 6)]), 3),
        ("остаток: комната с полосой посередине", free_rects((0, 0, 10, 4), [(4, -1, 6, 5)]), [(0, 0, 4, 4), (6, 0, 10, 4)]),
        ("остаток: полоса до середины", free_rects((0, 0, 10, 4), [(4, 2, 6, 9)]), [(0, 0, 10, 2), (0, 2, 4, 4), (6, 2, 10, 4)]),
        ("остаток: нечего вычитать", free_rects((0, 0, 3, 2), []), [(0, 0, 3, 2)]),
        ("остаток: закрыто всё", free_rects((0, 0, 3, 2), [(-1, -1, 5, 5)]), []),
        ("площадь остатка = площадь минус объединение",
         sum(area(r) for r in free_rects((0, 0, 10, 8), [(2, 0, 3, 8), (0, 4, 10, 5), (7, 4, 8, 8)])),
         80 - union_area([(2, 0, 3, 8), (0, 4, 10, 5), (7, 4, 8, 8)])),
        ("подрезка: примыкание началом и концом", trim_strip((0, 4, 10, 6), "x", [(-1, 0, 1, 9), (9, 0, 12, 9)]), (1, 4, 9, 6)),
        ("подрезка: полоса вдоль Y", trim_strip((4, 0, 6, 10), "y", [(0, -1, 9, 2)]), (4, 2, 6, 10)),
        ("подрезка: соседка не мешает", trim_strip((0, 4, 10, 6), "x", [(0, 7, 10, 9)]), (0, 4, 10, 6)),
        ("общий объём двух ящиков", common_volume([(0, 0, 0, 4, 4, 4)], [], [(3, 3, 3, 9, 9, 9)], []), 1),
        ("общий объём: касание гранью", common_volume([(0, 0, 0, 4, 4, 4)], [], [(4, 0, 0, 9, 4, 4)], []), 0),
        ("общий объём: тело в вырезе другого", common_volume([(0, 0, 0, 10, 1, 5)], [(2, -1, 0, 4, 2, 3)], [(2, 0, 0, 4, 1, 3)], []), 0),
        ("общий объём: тело шире выреза", common_volume([(0, 0, 0, 10, 1, 5)], [(2, -1, 0, 4, 2, 3)], [(1, 0, 0, 5, 1, 3)], []), 6),
    ]


def self_test():
    """Испытание функций модуля на маленьких примерах: список непрошедших (пустой — всё верно) и число примеров."""
    failed = []
    samples = _samples()
    for what, got, want in samples:
        same = abs(got - want) < EPS if isinstance(want, (int, float)) else got == want
        if not same:
            failed.append("%s: получено %s, ожидалось %s" % (what, got, want))
    refused = 0
    for bad in ([(4, 5, 6, 9)], [(4, 0, 6, 9)], [(-1, 0, 12, 9)]):      # не размер: выдуманные примеры узлов, которые подрезать нельзя
        try:
            trim_strip((0, 4, 10, 6), "x", bad)      # не размер: выдуманный пример
        except ValueError:
            refused += 1
    if refused != 3:      # не размер: число примеров строкой выше
        failed.append("подрезка обязана отказаться от трёх негодных узлов, отказалась от %d" % refused)
    return failed, len(samples) + 3      # не размер: число примеров отказа
