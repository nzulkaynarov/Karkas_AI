"""Лист обмера старого дома — из таблицы плана: что измерить на месте, чтобы заменить замысел фактом.

Запуск:  scripts/run.sh python scripts/freecad/survey_sheet.py
Выход:   out/survey/survey_eh.pdf (A3: план и таблицы), out/survey/survey_eh.png (план для просмотра),
         out/survey/survey_eh.csv (те же строки — сюда вписываются замеры)

Лист строится из scripts/freecad/eh_table.csv, как и модель: марки на листе выводятся из имён в
таблице и в IFC (plan_table.mark). Вдоль каждой стены идёт размерная цепочка от начала стены к концу:
простенок, проём, примыкающая стена (её толщина) и так далее. Мерить её надо нарастающим итогом:
рулетка зацеплена за нулевой угол стены, читаются отметки всех границ звеньев — так ошибки не
накапливаются. Отметки стоят у засечек цепочки и в таблице замеров; звенья даны для справки.
У каждого помещения (plan_rooms) — две диагонали и размеры в чистоте: по диагоналям видно, прямые ли углы.
Статус каждого числа («замер», «предварительно», «решение») стоит в графе «Статус» таблицы замеров.

Числа в этом скрипте — оформление листа (отступы, кегль), а не размеры дома.
"""
import csv
import math
import os
import re
import sys
import textwrap

sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts"))
sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts", "freecad"))
import dhlib

import eh_wall_types as WT
import plan_rooms
import plan_table as T

BUILDING = "EH"
MARGIN = 1200.0        # мм: поле вокруг дома под размерные цепочки
MARK_PAD = 40.0        # мм: зазор отметки от грани стены и от размерной линии
TXT_OFF = 85.0         # мм: надпись отстоит от размерной линии
TICK = 60.0            # мм: половина засечки
FONT = 6.0             # кегль размеров
PLAN_RIGHT = 0.745     # доля ширины листа под план; правее — памятка и обозначения
PANEL_CHARS = 52       # знаков в строке памятки
KIND_COLOR = {"несущая": "#9a9a9a", "перегородка": "#c9a27a", "перегородка котельной": "#c9a27a", "перегородка ГКЛ": "#a9cbe8"}
FILL_COLOR = {"окно": "#bfe3ff", "дверь межкомнатная": "#ffe0a3", "дверь наружная": "#ffc9a3", "входная группа": "#e3c8f5", "нет": "#ffffff"}
ZERO_COLOR = "#7a1010"      # нулевой угол стены и толщина примыкающей стены в цепочке
LINK_COLOR = "#606060"      # звенья цепочки — справочные числа
ROOM_COLOR = "#1f7a3d"      # диагонали и номера помещений
NOTE_COLOR = "#b00000"      # пометка про окна
EYE_COLOR = "#ffecec"       # строки окон в таблице замеров
WHITE = {"fc": "white", "ec": "none", "pad": 0.6}       # подложка надписи: линии под ней не мешают читать
# где ставить номер помещения, если середина занята: сдвиг от середины в долях ширины и глубины помещения
ROOM_SPOTS = ((0, 0), (0, 0.25), (0, -0.25), (0.25, 0), (-0.25, 0), (0.25, 0.25), (-0.25, -0.25), (-0.25, 0.25), (0.25, -0.25))
OPENING_FIELDS = (("ширина", "ширина проёма"), ("высота", "высота проёма"), ("низ", "от чистого пола до низа проёма"))
THICK_STATUS = "предварительно"
CALC_STATUS = "расчёт по таблице"
EYE = "на глаз"
WINDOW_NOTE = "Окна: числа со статусом «замер» сняты LiDAR (±20 мм) — перед заказом перепроверить рулеткой"
HOWTO = (
    "Рулетку зацепите за нулевой угол стены (красная точка и «0» на плане) и, не переставляя её, читайте подряд отметки "
    "всех границ: краёв проёмов, граней примыкающих стен, конца стены.",
    "Где рулетку не протянуть (мешает примыкающая стена), зацепите её за дальнюю грань этой стены, мерьте дальше и в "
    "«Заметках» напишите, от чего мерили.",
    "Диагонали помещения (зелёные штриховые линии) мерьте от угла до угла по полу или на одной высоте, обе: равны — значит, углы прямые.",
    "Проём — отверстие в стене от края до края, а не рама окна и не полотно двери. Низ проёма — от чистого пола. "
    "Если края закрыты отделкой или откосами, напишите это в «Заметках».",
    "Пишите в миллиметрах в графу «ЗАМЕР» таблицы. Чего измерить не удалось — оставьте пустым.",
)
SIGNS = (
    "● 0 — нулевой угол стены. Жирные числа у засечек — отметки от него нарастающим итогом: их и мерить.",
    "Серые числа за размерной линией — звенья (отрезки между соседними отметками), для справки; красные — толщина примыкающей стены.",
    "Зелёные штриховые линии — диагонали помещения; «пом. 3» — номер помещения.",
    "Стороны в таблице: −X — слева на плане, +X — справа, −Y — снизу, +Y — сверху.",
    "На плане числа округлены до миллиметра, точные — в таблице.",
)


def whole(value):
    """Число для плана: целые миллиметры, половинка — вверх (round() в Python округляет половинки к чётному: 928,5 → 928)."""
    return int(math.floor(value + 0.5))      # оформление: правило округления


def load_plan():
    records, bad = T.load(BUILDING)
    bad += T.problems(records, BUILDING)
    walls, geo = T.resolve(records, BUILDING, WT.wall_thickness) if not bad else ([], [])
    dhlib.check(not bad and not geo and walls, "таблица плана без нарушений: стен %d, нарушений %d" % (len(walls), len(bad) + len(geo)))
    if bad or geo:
        raise ValueError("таблица плана с нарушениями — лист по ней не строится")
    return walls


def opening_mark(o):
    return T.mark(o.element or o.name)


def marks_of(segs):
    """Отметки границ звеньев от нулевого угла стены нарастающим итогом: сумма звеньев цепочки до каждой границы."""
    out, at = [], 0.0
    for s in segs:
        at += s.a1 - s.a0
        out.append(at)
    return out


def boundaries(w, walls):
    """Сколько границ звеньев у стены по таблице плана, не считая нулевого угла. Считается без plan_table.chain:
    границы — края проёмов, грани примыкающих стен и конец стены; совпавшие считаются один раз."""
    pts = [w.a1] + [a for o in w.openings for a in (o.a0, o.a1)]
    for q in walls:
        if w.name in (q.rec.get("начало"), q.rec.get("конец")):
            pts += [min(max(q.c + k * q.t / 2.0, w.a0), w.a1) for k in (-1, 1)]
    return len({round((a - w.a0) / T.EPS) for a in pts} - {0})


def statuses(*names):
    """Статус числа, которое складывается из нескольких значений таблицы: все их статусы через косую черту."""
    return "/".join(sorted(set(names)))


def make_rows(walls, rooms):
    """Строки таблицы замеров и цепочки стен: ([строка], {имя стены: [Segment]}, [нарушения цепочек]).

    Строка — словарь: стена, марка, № отметки, что измерить, запись и поле таблицы плана, размер по таблице, его статус;
    у отметки ещё и звено — отрезок от предыдущей отметки (справочно). По порядку: стена за стеной (отметки от
    нулевого угла, размеры каждого проёма, толщина стены), потом помещения (размеры в чистоте и диагонали).
    """
    rows, chains, bad = [], {}, []

    def add(wall, mark, n, what, rec, field, value, status, **more):
        rows.append(dict({"wall": wall, "mark": mark, "n": n, "what": what, "rec": rec, "field": field, "value": value,
                          "status": status, "link": None, "eye": False, "approx": False}, **more))

    for w in walls:
        segs, b = T.chain(w, walls)
        chains[w.name] = segs
        bad += b
        if abs(sum(s.a1 - s.a0 for s in segs) - (w.a1 - w.a0)) > 0.01:
            bad.append("%s: сумма цепочки не равна длине стены" % w.name)
        mark = T.mark(w.name)
        for n, (s, total) in enumerate(zip(segs, marks_of(segs)), 1):
            nxt = segs[n] if n < len(segs) else None
            far, ref = (True, s.ref) if s.kind != "простенок" else (False, nxt.ref if nxt else None)
            edge = s.kind if far else (nxt.kind if nxt else None)
            if edge == "проём":
                where = "%s края проёма %s" % ("дальнего" if far else "ближнего", opening_mark(ref))
                rec, field = ref.name, "привязка + ширина" if far else "привязка"
                status = statuses(*(ref.rec.cells[f].status for f in (("привязка", "ширина") if far else ("привязка",))))
            elif edge == "стена":
                where = "%s грани стены %s" % ("дальней" if far else "ближней", T.mark(ref.name))
                rec, field = ref.name, "дальняя грань" if far else "ближняя грань"
                status = statuses(ref.rec.cells["координата"].status, THICK_STATUS)
            if nxt is None:                 # последняя отметка — вся длина стены
                where = "конца стены %s: вся длина%s" % (mark, ", до " + where if edge else "")
                rec, field = w.name, "длина"
                status = statuses(*(w.rec.cells[f].status for f in T.ENDS))
            add(w.name, mark, n, "отметка от угла ● 0 до " + where, rec, field, total, status, link=s.a1 - s.a0)
        for o in w.openings:
            eye = o.fill == "окно"
            title = "%s — %s%s" % (opening_mark(o), o.fill.replace("нет", "проём без двери"), " (%s)" % EYE if eye else "")
            for (field, what), value in zip(OPENING_FIELDS, (o.a1 - o.a0, o.z1 - o.z0, o.z0)):
                add(w.name, mark, 0, "%s: %s" % (title, what), o.name, field, value, o.rec.cells[field].status, eye=eye)
        how = "видна в проёме" if w.openings else "проёма нет: мерить, где виден торец, или оставить пустым"
        add(w.name, mark, 0, "толщина стены %s (%s)" % (mark, how), w.name, "толщина", w.t, THICK_STATUS)
    for r in rooms:
        if not r.is_rect:
            continue
        mark, rec = "пом. %d" % r.number, "помещение %d" % r.number
        add("", mark, 0, "размер в чистоте вдоль X (слева направо на плане), от стены до стены", rec, "вдоль X", r.width, CALC_STATUS)
        add("", mark, 0, "размер в чистоте вдоль Y (снизу вверх на плане), от стены до стены", rec, "вдоль Y", r.depth, CALC_STATUS)
        for a, b, hint in (("-X-Y", "+X+Y", "слева внизу → справа вверху"), ("-X+Y", "+X-Y", "слева вверху → справа внизу")):
            what = "диагональ из угла %s в угол %s (%s)" % (a.replace("-", "−"), b.replace("-", "−"), hint)
            add("", mark, 0, what, rec, "диагональ %s → %s" % (a, b), r.diagonal, CALC_STATUS, approx=True)
    return rows, chains, bad


def at_floor(w):
    """Проёмы стены без тех, что стоят над другим: на плане у них одно место и одна надпись («Д3 + О13»)."""
    return [o for o in w.openings if not T.over_another(o, w)]


def spread(points, step):
    """Места надписей вдоль стены: каждая у своей засечки, а где засечки ближе шага step — раздвинуты поровну в обе стороны."""
    pos = list(points)
    for _ in range(len(pos) * 20):      # оформление: число проходов раздвижки
        moved = False
        for i in range(len(pos) - 1):
            lack = step - (pos[i + 1] - pos[i])
            if lack > 0.01:
                pos[i] -= lack / 2
                pos[i + 1] += lack / 2
                moved = True
        if not moved:
            break
    return pos


def draw_plan(walls, chains, rooms):
    """План с марками, размерными цепочками, отметками от нулевых углов и диагоналями помещений.

    Возвращает (рисунок, сведения для проверок): наложившихся надписей, нарисовано отметок, нулей, диагоналей
    (их длины), номеров помещений, надписей листа за краем листа или поверх плана, есть ли пометка про окна.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    x0, y0, x1, y1 = T.outline(walls)
    fig, ax = plt.subplots(figsize=(16.5, 11.7))        # A3 альбомная, дюймы
    ax.set_xlim(x0 - MARGIN, x1 + MARGIN)
    ax.set_ylim(y0 - MARGIN, y1 + MARGIN)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.subplots_adjust(left=0.005, right=PLAN_RIGHT, bottom=0.03, top=0.94)
    labels = []                                          # надписи, которые не должны накладываться
    info = {"marks": 0, "zeros": 0, "diagonals": [], "rooms": 0}

    def text(x, y, s, **kw):
        t = ax.text(x, y, s, ha="center", va="center", **kw)
        labels.append(t)
        return t

    for r in rooms:                                      # диагонали — под стенами и надписями
        if r.is_rect:
            for ya, yb in ((r.y0, r.y1), (r.y1, r.y0)):
                ax.plot([r.x0, r.x1], [ya, yb], color=ROOM_COLOR, lw=0.45, ls=(0, (7, 5)), zorder=1)
                info["diagonals"].append(math.hypot(r.x1 - r.x0, yb - ya))
    for w in walls:
        rx0, ry0, rx1, ry1 = w.rect()
        ax.add_patch(Rectangle((rx0, ry0), rx1 - rx0, ry1 - ry0, fc=KIND_COLOR[w.kind], ec="black", lw=0.5, zorder=2))
        for o in at_floor(w):
            h = w.t / 2.0
            r = (o.a0, w.c - h, o.a1 - o.a0, w.t) if w.axis == "x" else (w.c - h, o.a0, w.t, o.a1 - o.a0)
            ax.add_patch(Rectangle(r[:2], r[2], r[3], fc=FILL_COLOR[o.fill], ec="black", lw=0.5, zorder=3))
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    inv = ax.transData.inverted()

    def boxes(items):
        return [t.get_window_extent(renderer).expanded(1.02, 1.05) for t in items]

    def clashes(new, placed):
        return sum(1 for a in boxes(new) for b in placed if a.overlaps(b))

    def size(t, axis):
        """Размер надписи в миллиметрах плана: (вдоль стены, поперёк стены)."""
        ext = t.get_window_extent(renderer)
        (ex0, ey0), (ex1, ey1) = inv.transform((ext.x0, ext.y0)), inv.transform((ext.x1, ext.y1))
        return (ex1 - ex0, ey1 - ey0) if axis == "x" else (ey1 - ey0, ex1 - ex0)

    def mark_text(value, axis, color="#000000"):
        return ax.text(0, 0, "%d" % whole(value), ha="center", va="center", fontsize=FONT, fontweight="bold", color=color,
                       zorder=6, rotation=90 if axis == "x" else 0, bbox=WHITE)

    # отметка пишется поперёк стены между её гранью и размерной линией: линия отстоит на самую длинную отметку и два зазора
    probe = mark_text(max(w.a1 - w.a0 for w in walls), "y")
    dim_off = size(probe, "y")[1] + 2 * MARK_PAD
    probe.remove()

    placed = []
    # марки стен и проёмов: у стены — в самом длинном простенке, у проёма — в нём самом
    for w in walls:
        solid = max((s for s in chains[w.name] if s.kind == "простенок"), key=lambda s: s.a1 - s.a0)
        mid = (solid.a0 + solid.a1) / 2
        p = (mid, w.c) if w.axis == "x" else (w.c, mid)
        text(p[0], p[1], T.mark(w.name), fontsize=7.5, fontweight="bold", color="#7a1010", zorder=5, rotation=0 if w.axis == "x" else 90)
        for o in at_floor(w):
            mid = (o.a0 + o.a1) / 2
            over = [q for q in w.openings if T.over_another(q, w) and q.a0 < o.a1 and o.a0 < q.a1]
            p = (mid, w.c) if w.axis == "x" else (w.c, mid)
            text(p[0], p[1], " + ".join(opening_mark(q) for q in [o] + over), fontsize=6.5, fontweight="bold", color="#003a7a", zorder=5, rotation=0 if w.axis == "x" else 90)
    # стрелки сторон в углу поля: по ним читаются «−X−Y», «+X+Y» в таблице
    corner, arm = (x0 - 0.8 * MARGIN, y0 - 0.8 * MARGIN), 0.3 * MARGIN
    for name, (dx, dy) in (("+X", (1, 0)), ("+Y", (0, 1))):
        tip = (corner[0] + dx * arm, corner[1] + dy * arm)
        ax.annotate("", xy=tip, xytext=corner, arrowprops={"arrowstyle": "->", "lw": 0.7, "color": "#000000"})
        text(tip[0] + dx * arm / 3, tip[1] + dy * arm / 3, name, fontsize=7.5, fontweight="bold")
    placed += boxes(labels)

    def draw_chain(w, side, keep):
        """Цепочка вдоль стены со стороны side (+1 или −1). Возвращает число наложений (проба) или 0 (начисто)."""
        made, lines = [], []
        face = w.c + side * w.t / 2.0
        line = face + side * dim_off

        def pt(a, c):
            return (a, c) if w.axis == "x" else (c, a)

        segs = chains[w.name]
        ticks = [w.a0] + [w.a0 + m for m in marks_of(segs)]
        (xa, ya), (xb, yb) = pt(w.a0, line), pt(w.a1, line)
        lines += ax.plot([xa, xb], [ya, yb], color="#444444", lw=0.4, zorder=4)
        for a in ticks:
            (xa, ya), (xb, yb) = pt(a, face), pt(a, line - TICK)      # выносная линия от стены до засечки
            lines += ax.plot([xa, xb], [ya, yb], color="#999999", lw=0.25, zorder=4)
            (xa, ya), (xb, yb) = pt(a, line - TICK), pt(a, line + TICK)
            lines += ax.plot([xa, xb], [ya, yb], color="#444444", lw=0.5, zorder=4)
        (xs, ys) = pt(w.a0, line)
        lines += ax.plot([xs], [ys], marker="o", ms=2.6, color=ZERO_COLOR, zorder=5)      # точка — нулевой угол стены
        # отметки нарастающим итогом — у засечек, между стеной и размерной линией
        marks = [mark_text(a - w.a0, w.axis, "#000000" if n else ZERO_COLOR) for n, a in enumerate(ticks)]
        step = size(marks[0], w.axis)[0] * 1.2          # оформление: шаг строк отметок — высота надписи с запасом
        for t, a in zip(marks, spread(ticks, step)):
            t.set_position(pt(a, face + side * dim_off / 2))
        made += marks
        level = 0
        for s in segs:
            # звено на плане — разность написанных отметок: тогда числа на плане сходятся между собой
            t = ax.text(0, 0, "%d" % (whole(s.a1 - w.a0) - whole(s.a0 - w.a0)), ha="center", va="center", fontsize=FONT, zorder=6, bbox=WHITE,
                        rotation=0 if w.axis == "x" else 90, color=LINK_COLOR if s.kind != "стена" else ZERO_COLOR)
            along, across = size(t, w.axis)
            # короткому отрезку надпись не помещается: такие надписи уходят на второй и третий ряд по очереди
            level = (level % 2) + 1 if along > (s.a1 - s.a0) - 20 else 0
            c = line + side * (TXT_OFF + across / 2 + level * (across + 25))
            t.set_position(pt((s.a0 + s.a1) / 2, c))
            made.append(t)
        if not keep:
            n = clashes(made, placed)
            for item in made + lines:
                item.remove()
            return n
        labels.extend(made)
        placed.extend(boxes(made))
        info["marks"] += len(marks) - 1
        info["zeros"] += 1
        return 0

    for w in sorted(walls, key=lambda w: 0 if w.outer else 1):
        if w.outer:
            sides = [1 if w.outer == "+" else -1]            # наружная стена — цепочка снаружи дома
        else:
            # внутренняя — с той стороны, где видны примыкающие к ней стены: их толщина стоит в цепочке
            near = {1 if (s.ref.a0 + s.ref.a1) / 2 > w.c else -1 for s in chains[w.name] if s.kind == "стена"}
            sides = [near.pop(), 0] if len(near) == 1 else [1, -1]
            sides[1] = sides[1] or -sides[0]
        clash = [draw_chain(w, side, False) for side in sides]
        draw_chain(w, sides[clash.index(min(clash))], True)     # при равенстве — первая, то есть предпочтительная

    # номера помещений: в середине, а если там занято — в первом свободном месте из ROOM_SPOTS
    for r in rooms:
        cx, cy = r.center()
        t = text(cx, cy, "пом. %d" % r.number, fontsize=8, fontweight="bold", color=ROOM_COLOR, zorder=6, bbox=WHITE)
        spots = [(cx + fx * r.width, cy + fy * r.depth) for fx, fy in ROOM_SPOTS]
        found = []
        for p in spots:
            t.set_position(p)
            found.append(clashes([t], placed))
        t.set_position(spots[found.index(min(found))])
        placed += boxes([t])
        info["rooms"] += 1

    ax.set_title("Старый дом: схема для обмера. Размеры в мм — по таблице плана; статус каждого числа — в графе «Статус» таблицы замеров.\n"
                 "Вдоль каждой стены — отметки от её нулевого угла (● 0) нарастающим итогом.", fontsize=10)
    legend = "С — несущая стена   П — перегородка   О — окно   Д — дверь   С5.1 — проём без двери в стене С5      красным в цепочке — толщина примыкающей стены"
    notes = [ax.title, fig.text((0.005 + PLAN_RIGHT) / 2, 0.012, legend, ha="center", fontsize=8)]

    def panel(y, head, items, chars, **kw):
        """Блок текста в правом поле листа, сверху вниз от y (доля высоты листа). Возвращает y под блоком."""
        body = [textwrap.fill(s, chars, subsequent_indent="    ", break_on_hyphens=False) for s in items]
        t = fig.text(PLAN_RIGHT + 0.012, y, "\n".join(([head] if head else []) + body), ha="left", va="top", linespacing=1.4, **kw)
        notes.append(t)
        return t.get_window_extent(renderer).y0 / fig.bbox.height - 0.035      # оформление: просвет между блоками

    y = panel(0.94, "КАК МЕРИТЬ", ["%d. %s" % (n, s) for n, s in enumerate(HOWTO, 1)], PANEL_CHARS, fontsize=8.5)
    y = panel(y, "", [WINDOW_NOTE], 40, fontsize=10.5, fontweight="bold", color=NOTE_COLOR,
              bbox={"fc": EYE_COLOR, "ec": NOTE_COLOR, "boxstyle": "round,pad=0.5"})
    panel(y, "ОБОЗНАЧЕНИЯ", ["— " + s for s in SIGNS], PANEL_CHARS, fontsize=8.5)

    fig.canvas.draw()
    final = boxes(labels)
    info["overlaps"] = sum(1 for i, a in enumerate(final) for b in final[i + 1:] if a.overlaps(b))
    plan_box, page = ax.get_window_extent(renderer), fig.bbox
    info["misplaced"] = 0
    for t in notes:
        e = (t.get_bbox_patch() or t).get_window_extent(renderer)
        inside = e.x0 >= page.x0 and e.y0 >= page.y0 and e.x1 <= page.x1 and e.y1 <= page.y1
        info["misplaced"] += 0 if inside and (t is ax.title or not e.overlaps(plan_box)) else 1
    info["window_note"] = sum(1 for t in notes if " ".join(t.get_text().split()) == WINDOW_NOTE)
    return fig, info


def draw_tables(rows, pdf):
    """Страницы таблицы замеров. Возвращает (число страниц, на скольких стоит пометка про окна, сколько граф и надписей не поместилось)."""
    import matplotlib.pyplot as plt

    cols = ["Стена / пом.", "№ отметки", "Что измерить", "По таблице, мм", "Звено, мм (справочно)", "Статус", "ЗАМЕР, мм", "Заметки"]
    widths = [0.055, 0.05, 0.37, 0.08, 0.115, 0.135, 0.08, 0.115]      # доли ширины таблицы
    per_page = 32       # строк на листе: строка высотой под запись от руки, больше на A3 не входит (проверяется ниже)
    pages = noted = misfit = 0
    total = -(-len(rows) // per_page)
    for start in range(0, len(rows), per_page):
        part = rows[start:start + per_page]
        cells = [[r["mark"], str(r["n"]) if r["n"] else "—", r["what"], "≈ %d" % round(r["value"]) if r["approx"] else T.fmt(r["value"]),
                  "" if r["link"] is None else T.fmt(r["link"]), r["status"], "", ""] for r in part]
        fig, ax = plt.subplots(figsize=(16.5, 11.7))
        ax.axis("off")
        fig.subplots_adjust(left=0.03, right=0.97, top=0.90, bottom=0.03)
        tab = ax.table(cellText=cells, colLabels=cols, loc="upper center", cellLoc="left", colWidths=widths)
        tab.auto_set_font_size(False)
        tab.set_fontsize(9)
        tab.scale(1, 1.8)
        for i, r in enumerate(part, 1):
            tab[i, 2].PAD = 0.015       # оформление: отступ текста в широкой графе (по умолчанию — десятая часть её ширины)
            if r["eye"]:
                for j in range(len(cols)):
                    tab[i, j].set_facecolor(EYE_COLOR)
        ax.set_title("Старый дом: таблица замеров, лист %d из %d. Статус «замер» — факт с объекта; «предварительно» — проверить на месте.\n"
                     "Отметка — расстояние от нулевого угла стены (● 0 на плане) до названной границы; рулетку не переставлять. "
                     "Звено — отрезок от предыдущей отметки, для справки. «—» в номере: отдельный размер." % (
                         start // per_page + 1, total), fontsize=10)
        note = fig.text(0.5, 0.96, WINDOW_NOTE + " (строки окон выделены цветом).", ha="center", fontsize=11, fontweight="bold", color=NOTE_COLOR)
        noted += 1 if WINDOW_NOTE in note.get_text() else 0
        # всё ли поместилось: каждая графа — на листе, каждая надпись — в своей графе, заголовок и пометка — на листе и не друг на друге
        fig.canvas.draw()
        renderer, page = fig.canvas.get_renderer(), fig.bbox
        for cell in tab.get_celld().values():
            box, txt = cell.get_window_extent(renderer), cell.get_text().get_window_extent(renderer)
            on_page = box.x0 >= page.x0 and box.y0 >= page.y0 and box.x1 <= page.x1 and box.y1 <= page.y1
            if not on_page or (cell.get_text().get_text() and (txt.x0 < box.x0 or txt.x1 > box.x1)):
                misfit += 1
                dhlib.log("НЕ ПОМЕСТИЛОСЬ: лист %d таблицы, «%s»" % (pages + 1, cell.get_text().get_text()))
        heads = [t.get_window_extent(renderer) for t in (ax.title, note)]
        misfit += sum(1 for b in heads if b.x0 < page.x0 or b.x1 > page.x1 or b.y1 > page.y1) + (1 if heads[0].overlaps(heads[1]) else 0)
        pdf.savefig(fig)
        plt.close(fig)
        pages += 1
    return pages, noted, misfit


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["стена", "марка", "№ отметки", "что измерить", "запись", "поле", "по таблице, мм", "звено, мм (справочно)", "статус",
                    "ЗАМЕР, мм", "заметки"])
        for r in rows:
            w.writerow([r["wall"], r["mark"], r["n"] or "", r["what"], r["rec"], r["field"], T.fmt(r["value"]),
                        "" if r["link"] is None else T.fmt(r["link"]), r["status"], "", ""])


def main():
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    out = dhlib.out_dir("survey")
    walls = load_plan()
    rooms = plan_rooms.rooms(walls, dhlib.TOL_MM)
    dhlib.check(rooms and all(r.is_rect for r in rooms),
                "помещения по таблице плана: %d, все прямоугольные (у непрямоугольного нет диагонали — лист пришлось бы дополнять)" % len(rooms))
    rows, chains, bad = make_rows(walls, rooms)
    for b in bad:
        dhlib.log("ЦЕПОЧКА:", b)
    dhlib.check(not bad, "размерные цепочки: у каждой из %d стен сумма отрезков равна длине стены, наложений нет (нарушений %d)" % (
        len(walls), len(bad)))
    openings = [o for w in walls for o in w.openings]
    marks = [T.mark(w.name) for w in walls] + [opening_mark(o) for o in openings]
    dhlib.check(len(set(marks)) == len(marks), "марки стен и проёмов не повторяются (%d)" % len(marks))
    widths = [r for r in rows if r["field"] == "ширина"]
    heights = [r for r in rows if r["field"] in ("низ", "высота")]
    dhlib.check(len(widths) == len(openings) and len(heights) == 2 * len(openings),
                "каждый проём таблицы плана есть в таблице замеров: ширина, низ и высота (проёмов %d)" % len(openings))
    thick = {r["rec"] for r in rows if r["field"] == "толщина"}
    dhlib.check(thick == {w.name for w in walls}, "толщина каждой стены есть в таблице замеров (стен %d)" % len(thick))
    keys = [(r["wall"], r["rec"], r["field"]) for r in rows]
    dhlib.check(len(set(keys)) == len(keys), "строки таблицы замеров не повторяются (%d)" % len(keys))

    # Отметки нарастающим итогом: ожидаемое — из таблицы плана
    by_wall = {w.name: [r for r in rows if r["wall"] == w.name and r["n"]] for w in walls}
    want = {w.name: boundaries(w, walls) for w in walls}
    wrong = [T.mark(n) for n in want if len(by_wall[n]) != want[n]]
    dhlib.check(not wrong, "отметок от нулевого угла в таблице замеров %d = границ звеньев по таблице плана %d (не сошлось у стен: %s)" % (
        sum(len(v) for v in by_wall.values()), sum(want.values()), ", ".join(wrong) or "нет"))
    dhlib.check_close(max(abs(by_wall[w.name][-1]["value"] - (w.a1 - w.a0)) for w in walls), 0, T.EPS,
                      "последняя отметка каждой из %d стен равна длине стены: наибольшее расхождение, мм" % len(walls))
    rising = all(a["value"] < b["value"] for v in by_wall.values() for a, b in zip(v, v[1:]))
    anchors = {o.name: o.rec.get("привязка") for o in openings}
    off = [r["rec"] for r in rows if r["field"] == "привязка" and abs(r["value"] - anchors[r["rec"]]) > T.EPS]
    dhlib.check(rising and not off, "отметки вдоль стены растут; отметка ближнего края проёма равна его привязке в таблице плана "
                "(сверено %d, не сошлось %d)" % (sum(1 for r in rows if r["field"] == "привязка"), len(off)))

    # Помещения: размеры в чистоте и диагонали — из plan_rooms
    by_room = {r.number: [x for x in rows if x["rec"] == "помещение %d" % r.number] for r in rooms}
    diag = {n: [x["value"] for x in v if x["field"].startswith("диагональ")] for n, v in by_room.items()}
    clear = {n: sorted(x["value"] for x in v if x["field"].startswith("вдоль")) for n, v in by_room.items()}
    dhlib.check(sum(len(v) for v in diag.values()) == 2 * len(rooms) and all(len(v) == 2 for v in diag.values()),
                "диагоналей в таблице замеров %d = по две на каждое из %d помещений" % (sum(len(v) for v in diag.values()), len(rooms)))
    dhlib.check_close(max([abs(d - math.hypot(r.width, r.depth)) for r in rooms for d in diag[r.number]] or [math.inf]), 0, dhlib.TOL_MM,
                      "каждая диагональ равна гипотенузе размеров своего помещения: наибольшее расхождение, мм")
    dhlib.check(all(clear[r.number] == sorted((r.width, r.depth)) for r in rooms),
                "размеры каждого помещения в чистоте вдоль X и вдоль Y есть в таблице замеров (помещений %d)" % len(rooms))

    # Окна: нарисованы на глаз — у каждого три размера и пометка
    windows = [o for o in openings if o.fill == "окно"]
    need = {"ширина", "высота", "низ"}
    full = [o for o in windows if {r["field"] for r in rows if r["rec"] == o.name and not r["n"]} >= need]
    eye = [r for r in rows if r["eye"]]
    dhlib.check(len(full) == len(windows) and len(eye) == len(need) * len(windows) and all(EYE in r["what"] for r in eye),
                "у каждого окна три строки размеров — ширина, высота, низ — с пометкой «%s» (окон %d, полных %d, строк %d)" % (
                    EYE, len(windows), len(full), len(eye)))

    png, pdf_path, csv_path = (os.path.join(out, "survey_eh." + e) for e in ("png", "pdf", "csv"))
    fig, info = draw_plan(walls, chains, rooms)
    dhlib.check(info["overlaps"] == 0, "надписи на плане не накладываются друг на друга (наложений %d)" % info["overlaps"])
    dhlib.check(info["marks"] == sum(want.values()) and info["zeros"] == len(walls),
                "на плане отметок %d = границ звеньев по таблице плана %d, нулевых углов %d = стен %d" % (
                    info["marks"], sum(want.values()), info["zeros"], len(walls)))
    drawn = sorted(info["diagonals"])
    expect = sorted(r.diagonal for r in rooms for _ in range(2))
    dhlib.check(len(drawn) == len(expect) and all(abs(a - b) <= dhlib.TOL_MM for a, b in zip(drawn, expect)) and info["rooms"] == len(rooms),
                "на плане диагоналей %d = по две на помещение, длина каждой — как в plan_rooms; номеров помещений %d из %d" % (
                    len(drawn), info["rooms"], len(rooms)))
    dhlib.check(info["misplaced"] == 0, "заголовок, памятка и обозначения — в пределах листа и не поверх плана (нарушений %d)" % info["misplaced"])
    fig.savefig(png, dpi=110)
    with PdfPages(pdf_path) as pdf:
        pdf.savefig(fig)
        plt.close(fig)
        pages, noted, misfit = draw_tables(rows, pdf)
    dhlib.check(misfit == 0, "таблица замеров: все графы на листе, надписи в своих графах, заголовок на листе (нарушений %d)" % misfit)
    dhlib.check(info["window_note"] == 1 and noted == pages,
                "пометка про окна («%s…») есть на листе плана и на каждом листе таблицы (на плане %d, листов таблицы с ней %d из %d)" % (
                    WINDOW_NOTE.split(" (")[0], info["window_note"], noted, pages))
    write_csv(rows, csv_path)
    dhlib.log("строк замеров:", len(rows), "листов таблицы:", pages)
    # Файлы проверяются по содержимому, прочитанному обратно, а не по размеру
    with open(csv_path, encoding="utf-8-sig", newline="") as fh:
        in_csv = len(list(csv.reader(fh, delimiter=";"))) - 1       # без строки заголовка
    dhlib.check(in_csv == len(rows), "записан %s: строк замеров в файле %d, в таблице замеров %d" % (
        os.path.relpath(csv_path, dhlib.ROOT), in_csv, len(rows)))
    with open(pdf_path, "rb") as fh:
        in_pdf = len(re.findall(rb"/Type\s*/Page\b", fh.read()))
    dhlib.check(in_pdf == 1 + pages, "записан %s: страниц в файле %d = план и листов таблицы %d" % (
        os.path.relpath(pdf_path, dhlib.ROOT), in_pdf, pages))
    spread_png = float(plt.imread(png)[:, :, :3].std())
    dhlib.check(spread_png > dhlib.FLAT_SPREAD, "записан %s: картинка не однотонная (разброс яркости %.2f)" % (
        os.path.relpath(png, dhlib.ROOT), spread_png))


if __name__ == "__main__":
    dhlib.run(main)
