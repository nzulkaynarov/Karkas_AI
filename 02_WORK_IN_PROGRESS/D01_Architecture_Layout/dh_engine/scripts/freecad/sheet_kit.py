"""Лист чертежа в matplotlib: настоящий масштаб, рамка, размерные линии и цепочки, проверки готового листа.
Модуль, сам не запускается.

Откуда: опыт шага 6.1 плана (docs/api-notes.md, «План этажа из IFC», способ 1). Нужен листам-планам.

Правила размеров на листе:
  * Округление (numbers): до целого миллиметра округляются не длины звеньев, а координаты их границ, отсчитанные от
    одного начала (половинка — вверх); число звена — разность округлённых координат. Тогда сумма чисел любой
    цепочки равна числу габарита, а числа разных цепочек одного листа согласованы между собой.
  * Число пишется с наружной стороны размерной линии посередине звена. Если оно длиннее звена (fits), оно
    выносится на полку-выноску: полка — во втором ряду дальше от размерной линии, к ней от середины звена идёт
    линия-выноска; полки соседних коротких звеньев раздвигаются вдоль линии, чтобы не наложиться (spread).

Координаты: «натура» — миллиметры модели (в них оси рисунка), «бумага» — миллиметры листа от левого нижнего
угла; 1 мм бумаги = scale мм натуры. Числа в этом модуле — оформление листа (миллиметры бумаги, кегль,
толщины линий) и выдуманные примеры самопроверки; размеров дома здесь нет.

Подключение в скрипте:
    import sheet_kit as SK
    sheet = SK.Sheet(SK.A3_LANDSCAPE_MM, поля, масштаб, точка_натуры, точка_бумаги)
    dim = SK.dimension(sheet, "x", [x0, x1, x2], линия, +1, начало, face=грань)
"""
import math
import re

MM_PER_INCH = 25.4               # не размер: дюймы matplotlib → миллиметры бумаги
A3_LANDSCAPE_MM = (420.0, 297.0)  # не размер: лист A3 альбомный
GRID_DIGITS = 3                  # не размер: знаков после запятой у координаты перед округлением (сетка 0,001 мм)
# Оформление размеров — миллиметры бумаги и пункты
EXT_MM = 1.5                     # не размер: выносная линия выступает за размерную; размерная — за крайние выносные
TICK_MM = 1.0                    # не размер: половина засечки
TXT_OFF_MM = 0.6                 # не размер: надпись отстоит от своей линии (размерной или полки)
PAD_MM = 0.5                     # не размер: запас с каждого конца надписи внутри звена и на полке
SHELF_GAP_MM = 0.9               # не размер: полка отстоит от ряда надписей, стоящих у размерной линии
LABEL_GAP_MM = 0.8               # не размер: просвет между соседними полками
FONT = 6.5                       # не размер: кегль размерных чисел
LW_THIN, LW_TICK, LW_FRAME = 0.25, 0.9, 0.9      # не размер: толщины линий, пункты
Z_LINE, Z_TEXT = 6, 7            # не размер: порядок слоёв рисунка — размерные линии и числа поверх чертежа
UPRIGHT = 90                     # не размер: поворот числа размера вдоль оси Y, градусы


def round_mm(value):
    """Округление до целого миллиметра, половинка — вверх (встроенный round округляет половинки к чётному).

    Сначала значение приводится к сетке 0,001 мм: 951,4999999 после вычислений — это 951,5.
    """
    return int(math.floor(round(value, GRID_DIGITS) + 0.5))      # не размер: половина единицы округления


def numbers(marks, origin):
    """Числа звеньев цепочки с границами marks: разности координат, округлённых от начала origin. Сумма = round_mm(всей длины)."""
    at = [round_mm(m - origin) for m in marks]
    return [b - a for a, b in zip(at, at[1:])]


def fits(text_len, link_len, pad):
    """Помещается ли надпись длиной text_len в звене длиной link_len с запасом pad с каждого конца."""
    return text_len + 2 * pad <= link_len


def spread(wants, lengths, gap):
    """Раскладка полок вдоль линии: середины отрезков длиной lengths как можно ближе к wants, с просветом не меньше gap.

    Отрезки, которым тесно, сдвигаются группой: группа ставится так, чтобы сумма квадратов сдвигов была наименьшей.
    Порядок вдоль линии сохраняется. Ответ — середины в порядке входа.
    """
    def run(group):
        """Начало группы и её длина."""
        offs, at = [], 0.0
        for i in group:
            offs.append(at + lengths[i] / 2.0)
            at += lengths[i] + gap
        return sum(wants[i] - o for i, o in zip(group, offs)) / len(group), at - gap

    groups = []
    for i in sorted(range(len(wants)), key=lambda i: wants[i]):
        groups.append([i])
        while len(groups) > 1:
            start, length = run(groups[-2])
            if run(groups[-1])[0] >= start + length + gap:
                break
            groups[-2:] = [groups[-2] + groups[-1]]
    centers = [0.0] * len(wants)
    for group in groups:
        at = run(group)[0]
        for i in group:
            centers[i] = at + lengths[i] / 2.0
            at += lengths[i] + gap
    return centers


class Note:
    """Место числа одного звена: звено a…b, середина надписи (along вдоль линии, across поперёк), полка и выноска.

    shelf — None (число стоит у размерной линии) или (от, до, поперёк): отрезок полки;
    leader — None или ((вдоль, поперёк), (вдоль, поперёк)): линия-выноска от размерной линии к полке.
    """

    def __init__(self, a, b, along, across):
        self.a, self.b, self.along, self.across = a, b, along, across
        self.shelf = self.leader = None


def layout(marks, lengths, height, line, side, unit, aside=False):
    """Раскладка чисел цепочки: [Note] по звеньям.

    marks — границы звеньев вдоль линии; lengths — длина надписи каждого звена; height — высота надписи; line —
    положение размерной линии поперёк; side — +1 или −1: в какую сторону от линии писать; unit — сколько единиц
    координат в миллиметре бумаги (отступы заданы в миллиметрах бумаги); aside — полки ставить не над своими
    звеньями, а сбоку, за концом размерной линии (для толщины стены: над звеном лежит штриховка самой стены).
    """
    row = line + side * (TXT_OFF_MM * unit + height / 2.0)
    notes = [Note(a, b, (a + b) / 2.0, row) for a, b in zip(marks, marks[1:])]
    out = [i for i, n in enumerate(notes) if not fits(lengths[i], n.b - n.a, PAD_MM * unit)]
    if out:
        shelf = line + side * (TXT_OFF_MM * unit + height + SHELF_GAP_MM * unit)
        sizes = [lengths[i] + 2 * PAD_MM * unit for i in out]
        end = marks[-1] + EXT_MM * unit
        centers = spread([max(notes[i].along, end + size / 2.0) if aside else notes[i].along for i, size in zip(out, sizes)], sizes, LABEL_GAP_MM * unit)
        for i, c, size in zip(out, centers, sizes):
            n = notes[i]
            lo, hi = c - size / 2.0, c + size / 2.0
            n.shelf = (lo, hi, shelf)
            n.leader = ((n.along, line), (min(max(n.along, lo), hi), shelf))
            n.along, n.across = c, shelf + side * (TXT_OFF_MM * unit + height / 2.0)
    return notes


def hit(a, b):
    """Перекрываются ли два прямоугольника (x0, y0, x1, y1); касание не считается."""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class Sheet:
    """Лист в настоящем масштабе: рисунок matplotlib с осями во весь лист и рамкой.

    size_mm — (ширина, высота) листа; frame_mm — поля рамки (слева, снизу, справа, сверху); scale — знаменатель
    масштаба; точка натуры world ложится в точку бумаги paper_mm.
    """

    def __init__(self, size_mm, frame_mm, scale, world, paper_mm):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle

        self.size, self.frame, self.k = size_mm, frame_mm, float(scale)
        self.fig = plt.figure(figsize=(size_mm[0] / MM_PER_INCH, size_mm[1] / MM_PER_INCH))
        self.ax = self.fig.add_axes((0, 0, 1, 1))       # оси во весь лист: 1 мм бумаги = scale мм натуры
        self.x0, self.y0 = world[0] - paper_mm[0] * self.k, world[1] - paper_mm[1] * self.k
        self.ax.set_xlim(self.x0, self.x0 + size_mm[0] * self.k)
        self.ax.set_ylim(self.y0, self.y0 + size_mm[1] * self.k)
        self.ax.set_aspect("equal")
        self.ax.axis("off")
        left, bottom, right, top = frame_mm
        self.inner = (left, bottom, size_mm[0] - right, size_mm[1] - top)      # рамка, мм бумаги
        self.ax.add_patch(Rectangle(self.paper(left, bottom), (self.inner[2] - left) * self.k, (self.inner[3] - bottom) * self.k,
                                    fill=False, ec="black", lw=LW_FRAME))
        self.fig.canvas.draw()                          # до первого draw() размеры надписей неверные
        self.renderer = self.fig.canvas.get_renderer()

    def paper(self, x_mm, y_mm):
        """Точка листа (мм бумаги от левого нижнего угла) → координаты натуры."""
        return self.x0 + x_mm * self.k, self.y0 + y_mm * self.k

    def box(self, text):
        """Рамка надписи в координатах натуры: (x0, y0, x1, y1)."""
        b = text.get_window_extent(self.renderer)
        (x0, y0), (x1, y1) = self.ax.transData.inverted().transform([(b.x0, b.y0), (b.x1, b.y1)])
        return float(x0), float(y0), float(x1), float(y1)

    def measure(self, string, font, **kw):
        """Длина и высота надписи (не повёрнутой) в координатах натуры; сама надпись на листе не остаётся."""
        t = self.ax.text(self.x0, self.y0, string, fontsize=font, **kw)
        x0, y0, x1, y1 = self.box(t)
        t.remove()
        return x1 - x0, y1 - y0

    def line(self, p, q, lw=LW_THIN, **kw):
        """Отрезок между точками натуры p и q."""
        style = {"color": "black", "zorder": Z_LINE, "solid_capstyle": "butt"}
        style.update(kw)
        return self.ax.plot([p[0], q[0]], [p[1], q[1]], lw=lw, **style)[0]

    def mm(self, x, y):
        """Точка натуры → миллиметры бумаги от левого нижнего угла листа."""
        return (x - self.x0) / self.k, (y - self.y0) / self.k

    def paper_mm(self, p, q):
        """Расстояния между точками натуры p и q на бумаге, мм: (по горизонтали, по вертикали) — для сверки масштаба."""
        (ax0, ay0), (ax1, ay1) = self.ax.transData.transform([p, q])
        return (ax1 - ax0) / self.fig.dpi * MM_PER_INCH, (ay1 - ay0) / self.fig.dpi * MM_PER_INCH

    def save(self, pdf, png, dpi):
        """Пишет лист в PDF (векторный, в настоящем размере) и PNG для просмотра; рисунок закрывает."""
        import matplotlib.pyplot as plt

        self.fig.savefig(pdf)
        self.fig.savefig(png, dpi=dpi)
        plt.close(self.fig)


class Link:
    """Звено нарисованного размера: надпись matplotlib, значение a…b из геометрии, число на листе, вынесено ли на полку."""

    def __init__(self, text, a, b, number, shelf):
        self.text, self.a, self.b, self.value, self.number, self.shelf = text, a, b, b - a, number, shelf


class Dimension:
    """Нарисованная размерная линия: звенья, ось, полоса линии с засечками (strip), сама линия (core) и рамки чисел в координатах натуры."""

    def __init__(self, axis, links, strip, boxes):
        self.axis, self.links, self.strip, self.boxes = axis, links, strip, boxes
        x0, y0, x1, y1 = strip
        self.core = (x0, (y0 + y1) / 2.0, x1, (y0 + y1) / 2.0) if axis == "x" else ((x0 + x1) / 2.0, y0, (x0 + x1) / 2.0, y1)      # сама линия, без засечек


def _rect(axis, along0, along1, across0, across1):
    """Прямоугольник (x0, y0, x1, y1) по размерам вдоль и поперёк оси."""
    lo, hi = min(across0, across1), max(across0, across1)
    return (along0, lo, along1, hi) if axis == "x" else (lo, along0, hi, along1)


def _plan(sheet, axis, marks, line, side, origin, font, aside):
    """Числа, их места и рамки для размера, который ещё не нарисован: (числа, [Note], полоса линии, [рамки чисел])."""
    values = numbers(marks, origin)
    sizes = [sheet.measure(str(v), font) for v in values]
    height = max(h for _, h in sizes)
    notes = layout(marks, [w for w, _ in sizes], height, line, side, sheet.k, aside)
    tick = TICK_MM * sheet.k
    strip = _rect(axis, marks[0] - EXT_MM * sheet.k, marks[-1] + EXT_MM * sheet.k, line - tick, line + tick)
    boxes = [_rect(axis, n.along - w / 2.0, n.along + w / 2.0, n.across - height / 2.0, n.across + height / 2.0) for n, (w, _) in zip(notes, sizes)]
    return values, notes, strip, boxes


def dimension_boxes(sheet, axis, marks, line, side, origin, font=FONT, aside=False):
    """Место, которое займёт размер, если его нарисовать: (полоса размерной линии, [рамки чисел]) — чтобы выбрать, где его ставить."""
    _, _, strip, boxes = _plan(sheet, axis, marks, line, side, origin, font, aside)
    return strip, boxes


def dimension(sheet, axis, marks, line, side, origin, face=None, font=FONT, aside=False):
    """Размерная линия или цепочка вдоль оси axis («x» или «y») с засечками в точках marks. Возвращает Dimension.

    line — положение размерной линии поперёк оси; side — +1 или −1: с какой стороны линии писать числа (и куда
    выступают выносные); origin — начало, от которого округляются координаты (см. numbers); face — откуда вести
    выносные линии (грань стены) или None — без выносных (размер между гранями внутри помещения); aside — см. layout.
    """
    k = sheet.k
    values, notes, strip, boxes = _plan(sheet, axis, marks, line, side, origin, font, aside)

    def pt(a, c):
        return (a, c) if axis == "x" else (c, a)

    sheet.line(pt(marks[0] - EXT_MM * k, line), pt(marks[-1] + EXT_MM * k, line))
    for m in marks:
        if face is not None:
            sheet.line(pt(m, face + side * EXT_MM * k), pt(m, line + side * EXT_MM * k))
        x, y = pt(m, line)
        sheet.line((x - TICK_MM * k, y - TICK_MM * k), (x + TICK_MM * k, y + TICK_MM * k), LW_TICK)
    links = []
    for value, n in zip(values, notes):
        if n.shelf:
            lo, hi, across = n.shelf
            sheet.line(pt(lo, across), pt(hi, across))
            sheet.line(pt(*n.leader[0]), pt(*n.leader[1]))
        x, y = pt(n.along, n.across)
        text = sheet.ax.text(x, y, str(value), fontsize=font, zorder=Z_TEXT, rotation=0 if axis == "x" else UPRIGHT, ha="center", va="center")
        links.append(Link(text, n.a, n.b, value, bool(n.shelf)))
    return Dimension(axis, links, strip, boxes)


def overlaps(sheet, texts):
    """Пары надписей, чьи рамки на листе накладываются: [(текст, текст)]. Пустые надписи (стрелки annotate) не в счёт."""
    boxes = [(t, t.get_window_extent(sheet.renderer)) for t in texts if t.get_text().strip()]
    return [(a.get_text(), b.get_text()) for i, (a, ba) in enumerate(boxes) for b, bb in boxes[i + 1:] if ba.overlaps(bb)]


def outside(sheet, texts):
    """Надписи, которые хотя бы частью вышли за рамку листа: [текст]."""
    (x0, y0), (x1, y1) = sheet.paper(*sheet.inner[:2]), sheet.paper(*sheet.inner[2:])
    out = []
    for t in texts:
        b = sheet.box(t)
        if b[0] < x0 or b[1] < y0 or b[2] > x1 or b[3] > y1:
            out.append(t.get_text())
    return out


def crossed(strips, boxes):
    """Где линия (или полоса) проходит через рамку надписи: пары (номер линии, номер рамки)."""
    return [(i, j) for i, s in enumerate(strips) for j, b in enumerate(boxes) if hit(s, b)]


def pdf_pages(path):
    """Число страниц в PDF, записанном matplotlib: каждая страница — объект /Type /Page."""
    with open(path, "rb") as fh:
        return len(re.findall(rb"/Type\s*/Page\b", fh.read()))


def png_spread(path):
    """Разброс яркости картинки (0..1): у однотонной (пустой, залитой одним цветом) он около нуля."""
    import matplotlib.pyplot as plt

    return float(plt.imread(path)[:, :, :3].std())


def _samples():
    """Маленькие выдуманные примеры для функций, которым не нужен рисунок: (что проверяем, получено, ожидалось)."""
    # не размер: выдуманные примеры, к дому отношения не имеют
    chain = [100, 110.5, 120.5, 131]            # звенья 10,5 + 10 + 10,5 = 31; округление каждого звена дало бы 11 + 10 + 11 = 32
    notes = layout([0, 100, 110, 200], [20, 20, 20], 10, 0, 1, 1)
    below = layout([0, 100, 110, 200], [20, 20, 20], 10, 0, -1, 1)
    pair = layout([0, 10, 20, 100], [20, 20, 20], 10, 50, 1, 2)
    three = layout([0, 4, 8, 12, 100], [6, 6, 6, 6], 2, 0, 1, 1)       # полки длиной 6 + 2 × 0,5 = 7 над звеньями длиной 4
    aside = layout([10, 12], [6], 2, 0, 1, 1, aside=True)[0]           # одно короткое звено: полка сбоку, за концом размерной линии
    shelf = TXT_OFF_MM + 10 + SHELF_GAP_MM      # полка: за рядом надписей высотой 10
    size = 20 + 2 * PAD_MM                      # длина полки под надпись длиной 20
    return [
        ("половинка округляется вверх", [round_mm(v) for v in (0.5, 1.5, 2.5, 951.5, 928.5)], [1, 2, 3, 952, 929]),
        ("меньше половины — вниз, больше — вверх", [round_mm(v) for v in (0.499, 0.501, 7, 7.4, 7.6)], [0, 1, 7, 7, 8]),
        ("погрешность вычислений до сетки не меняет ответ", [round_mm(951.4999999), round_mm(951.5000001), round_mm(0.1 + 0.2 + 0.2)], [952, 952, 1]),
        ("отрицательная половинка — тоже вверх", round_mm(-0.5), 0),
        ("числа звеньев — разности округлённых координат", numbers(chain, 100), [11, 10, 10]),
        ("сумма чисел звеньев равна числу всей длины", (sum(numbers(chain, 100)), numbers([chain[0], chain[-1]], 100)), (31, [31])),
        ("начало отсчёта вне цепочки: числа согласованы с соседней цепочкой", numbers([10.5, 20.5], 0), [10]),
        ("одно звено от своего начала", numbers([5, 15.5], 5), [11]),
        ("надпись помещается с запасом", fits(4, 5, 0.5), True),
        ("надпись впритык без запаса не помещается", fits(4, 4.9, 0.5), False),
        ("надпись длиннее звена не помещается", fits(4, 3, 0), False),
        ("раскладка: одна полка стоит на своём месте", spread([7], [4], 1), [7.0]),
        ("раскладка: далёкие полки не сдвигаются", spread([0, 10], [4, 4], 1), [0.0, 10.0]),
        ("раскладка: тесные раздвигаются поровну", spread([0, 2], [4, 4], 0), [-1.0, 3.0]),
        ("раскладка: с просветом", spread([0, 2], [4, 4], 1), [-1.5, 3.5]),
        ("раскладка: три подряд", spread([0, 1, 2], [2, 2, 2], 0), [-1.0, 1.0, 3.0]),
        ("раскладка: ответ в порядке входа", spread([2, 0], [4, 4], 0), [3.0, -1.0]),
        ("раскладка: группа не задевает далёкую полку", spread([0, 3, 10], [4, 4, 4], 0), [-0.5, 3.5, 10.0]),
        ("раскладка: полки разной длины", spread([0, 0], [2, 4], 0), [-1.5, 1.5]),
        ("раскладка: сдвинутая группа захватывает соседа", spread([0, 1, 4], [4, 4, 2], 0), [-2.0, 2.0, 5.0]),
        ("цепочка: числа длинных звеньев — у линии посередине звена", [(n.along, n.across, n.shelf) for n in notes[::2]],
         [(50.0, TXT_OFF_MM + 5, None), (155.0, TXT_OFF_MM + 5, None)]),
        ("цепочка: число короткого звена — на полке над своим звеном", (notes[1].along, notes[1].across, notes[1].shelf),
         (105.0, shelf + TXT_OFF_MM + 5, (105 - size / 2, 105 + size / 2, shelf))),
        ("цепочка: выноска — от середины звена на размерной линии к полке", notes[1].leader, ((105.0, 0), (105.0, shelf))),
        ("цепочка с другой стороны линии — зеркально", (below[0].across, below[1].across, below[1].shelf[2]), (-(TXT_OFF_MM + 5), -(shelf + TXT_OFF_MM + 5), -shelf)),
        ("два коротких звена подряд: полки раздвинуты, середина каждого звена осталась под своей полкой — выноска прямая",
         [(n.along, n.leader) for n in pair[:2]],
         [(10 - (20 + 2 * PAD_MM * 2 + LABEL_GAP_MM * 2) / 2, ((5.0, 50), (5.0, 50 + (TXT_OFF_MM + SHELF_GAP_MM) * 2 + 10))),
          (10 + (20 + 2 * PAD_MM * 2 + LABEL_GAP_MM * 2) / 2, ((15.0, 50), (15.0, 50 + (TXT_OFF_MM + SHELF_GAP_MM) * 2 + 10)))]),
        ("в масштабе отступы растут, высота надписи — нет", pair[2].across, 50 + TXT_OFF_MM * 2 + 5),
        ("три коротких звена подряд: выноски крайних идут к ближним концам своих полок", [n.leader[1][0] for n in three[:3]],
         [6 - (7 + LABEL_GAP_MM) + 7 / 2, 6.0, 6 + (7 + LABEL_GAP_MM) - 7 / 2]),
        ("три коротких звена подряд: средняя полка над своим звеном, крайние — на шаг полки по сторонам", [n.along for n in three[:3]],
         [6 - (7 + LABEL_GAP_MM), 6.0, 6 + (7 + LABEL_GAP_MM)]),
        ("полка сбоку: начинается за концом размерной линии, выноска идёт от середины звена к её началу", (aside.shelf[0], aside.leader[0], aside.leader[1][0]),
         (12 + EXT_MM, (11.0, 0), 12 + EXT_MM)),
        ("полка сбоку: число над полкой", aside.along, 12 + EXT_MM + 7 / 2),
        ("прямоугольники перекрываются", hit((0, 0, 2, 2), (1, 1, 3, 3)), True),
        ("линия без толщины через прямоугольник — перекрытие, по его краю — нет", (hit((0, 1, 9, 1), (2, 0, 3, 2)), hit((0, 2, 9, 2), (2, 0, 3, 2))), (True, False)),
        ("касание — не перекрытие", hit((0, 0, 2, 2), (2, 0, 3, 2)), False),
        ("полоса линии через рамку надписи", crossed([(0, 4, 10, 6)], [(3, 0, 5, 9), (11, 0, 12, 9)]), [(0, 0)]),
    ]


def self_test():
    """Испытание функций модуля на маленьких примерах: список непрошедших (пустой — всё верно) и число примеров."""
    tol = 1e-9      # не размер: допуск сравнения чисел в выдуманных примерах

    def same(got, want):
        if isinstance(want, (tuple, list)) and isinstance(got, (tuple, list)):
            return len(got) == len(want) and all(same(g, w) for g, w in zip(got, want))
        if isinstance(want, float) and isinstance(got, (int, float)):
            return abs(got - want) < tol
        return got == want

    failed = []
    samples = _samples()
    for what, got, want in samples:
        if not same(got, want):
            failed.append("%s: получено %s, ожидалось %s" % (what, got, want))
    return failed, len(samples)
