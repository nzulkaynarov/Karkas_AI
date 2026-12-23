"""Таблица плана постройки: стены и проёмы записями со статусом и источником (как в params.py).

Зачем: положение стен и проёмов — такие же размеры, как толщины в params.py. Они хранятся в
таблице, а не вычисляются при каждой сборке из модели SketchUp (аудит 2026-12-08, Б1).

Файл таблицы: scripts/freecad/<код постройки>_table.csv (старый дом — eh_table.csv).
Текст UTF-8, разделитель «;», первая строка — заголовок. Одна строка — одно свойство одной записи:

    запись;поле;значение;статус;источник;примечание

Статусы и правила — те же, что в params.py: у каждого значения есть статус и источник; у значения
со статусом «неизвестно» значение пустое, а в примечании сказано, что это. Пустые строки между
записями разрешены. Единицы — миллиметры, система координат — как в params.py.

Запись-стена. Имя — как в IFC: EH_E1_Wall_01 (несущая) или EH_E1_Partition_01 (перегородка). Поля:
    тип         несущая | перегородка | перегородка котельной | перегородка ГКЛ
                (толщину и слои по типу даёт params.py)
    вдоль       x | y — вдоль какой оси идёт стена
    линия       что задаёт «координата»: ось — середину толщины; -Y или +Y (у стены вдоль x),
                -X или +X (у стены вдоль y) — грань стены с этой стороны
    координата  положение этой линии поперёк стены: Y у стены вдоль x, X у стены вдоль y
    начало      где стена начинается (меньшая координата вдоль стены): число или имя поперечной
                стены — тогда стена начинается от ближней грани той стены
    конец       где стена кончается (большая координата вдоль стены): так же
    наружу      нет | сторона, которой стена обращена на улицу (-Y, +Y, -X, +X)

Запись-проём. Имя — имя стены и _Opening_NN: EH_E1_Wall_01_Opening_02. Поля:
    привязка    расстояние вдоль стены от её начала до ближнего края проёма
    ширина      ширина проёма вдоль стены
    высота      высота проёма
    низ         высота низа проёма над чистым полом дома (у двери 0; у двери в помещение с полом ниже — меньше нуля)
    заполнение  окно | дверь межкомнатная | дверь наружная | входная группа | нет (арка без двери)
    элемент     имя окна или двери в IFC: EH_E1_Window_03, EH_E1_Door_02; у арки этого поля нет

Запись-помещение нужна, только если пол в нём не на уровне чистого пола дома. Имя — как у помещения в IFC:
EH_E1_Space_06 (номер — из plan_rooms.py). Поле одно:
    уровень пола  отметка чистого пола помещения относительно чистого пола дома: -400 — на 400 мм ниже

Знаки сторон пишутся обычным дефисом и плюсом: -Y, +X.

Проверка таблицы:  scripts/run.sh python scripts/freecad/check_params.py
"""
import csv
import io
import os
import re

import params

HEADER = ["запись", "поле", "значение", "статус", "источник", "примечание"]
WALL_KINDS = {"несущая": "Wall", "перегородка": "Partition", "перегородка котельной": "Partition",
              "перегородка ГКЛ": "Partition"}                       # тип стены → слово в имени
FILLS = {"окно": "Window", "дверь межкомнатная": "Door", "дверь наружная": "Door", "входная группа": "Door",
         "нет": None}                                                  # заполнение → слово в имени элемента
SIDES = {"x": ("-Y", "+Y"), "y": ("-X", "+X")}                         # стороны стены по её направлению
WALL_FIELDS = ("тип", "вдоль", "линия", "координата", "начало", "конец", "наружу")
OPENING_FIELDS = ("привязка", "ширина", "высота", "низ", "заполнение")  # и «элемент», если заполнение не «нет»
FLOOR_FIELD = "уровень пола"                                           # единственное поле записи-помещения
NOT_NEGATIVE = ("привязка",)
POSITIVE = ("ширина", "высота")
NUMBERS = ("координата", "низ") + NOT_NEGATIVE + POSITIVE
ENDS = ("начало", "конец")
EPS = 0.01     # не размер: допуск сравнения положений вдоль стены, мм


def number(text):
    """Число из текста таблицы или None, если это не число (запятая и единицы не допускаются)."""
    return float(text) if re.fullmatch(r"-?\d+(\.\d+)?", text) else None


def fmt(value):
    """Число для записи в таблицу: без лишних нулей, точность 0,001 мм."""
    return ("%.3f" % value).rstrip("0").rstrip(".") if abs(value - round(value)) > 1e-6 else str(int(round(value)))      # не размер: порог «число целое»


class Cell:
    def __init__(self, value, status, source, note=""):
        self.value, self.status, self.source, self.note = value, status, source, note


class Record:
    def __init__(self, name):
        self.name = name
        self.cells = {}     # поле → Cell, в порядке файла

    def get(self, field):
        """Значение поля: число у размеров, число или имя стены у «начало» и «конец», иначе текст.

        Останавливает скрипт, если поля нет или оно неизвестно (как params.get).
        """
        if field not in self.cells:
            raise KeyError("В таблице плана у записи '%s' нет поля '%s'. Не подставляй значение в код — допиши таблицу." % (
                self.name, field))
        c = self.cells[field]
        if c.status == "неизвестно":
            raise ValueError("Поле '%s' записи '%s' неизвестно (%s). Спроси владельца или найди замер." % (
                field, self.name, c.note))
        if field in NUMBERS or field == FLOOR_FIELD:
            return number(c.value)
        if field in ENDS and number(c.value) is not None:
            return number(c.value)
        return c.value


def table_path(building):
    """Путь к файлу таблицы постройки: рядом с этим модулем."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "%s_table.csv" % building.lower())


def rows_to_text(rows):
    """Строки (списки из шести значений) → текст таблицы с заголовком."""
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\n")
    w.writerow(HEADER)
    for row in rows:
        if row:
            w.writerow(row)
        else:
            out.write("\n")
    return out.getvalue()


def dump(records):
    """Записи → текст таблицы; между записями пустая строка. Один и тот же вход даёт один и тот же текст."""
    rows = []
    for rec in records.values():
        if rows:
            rows.append([])
        rows += [[rec.name, f, c.value, c.status, c.source, c.note] for f, c in rec.cells.items()]
    return rows_to_text(rows)


def parse(text):
    """Текст таблицы → ({имя: Record} в порядке файла, [нарушения разбора])."""
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    if not rows or rows[0] != HEADER:
        return {}, ["первая строка должна быть заголовком: " + ";".join(HEADER)]
    bad, records = [], {}
    for i, row in enumerate(rows[1:], 2):
        if not row:
            continue
        if len(row) != len(HEADER):
            bad.append("строка %d: столбцов %d, а должно быть %d" % (i, len(row), len(HEADER)))
            continue
        name, field, value, status, source, note = [c.strip() for c in row]
        rec = records.setdefault(name, Record(name))
        if field in rec.cells:
            bad.append("строка %d: поле «%s» записи %s записано дважды" % (i, field, name))
            continue
        rec.cells[field] = Cell(value, status, source, note)
    return records, bad


def load(building):
    """Таблица постройки с диска: ({имя: Record}, [нарушения разбора])."""
    with open(table_path(building), encoding="utf-8", newline="") as fh:
        return parse(fh.read())


def split(records, building):
    """Делит записи по именам: ({стены}, {проёмы}, [имена не по стандарту]). Помещения — отдельно, spaces()."""
    wall_re = re.compile(r"%s_[A-Z]\d_(Wall|Partition)_\d\d" % re.escape(building))
    walls, openings, other = {}, {}, []
    for name, rec in records.items():
        m = re.fullmatch(r"(.+)_Opening_\d\d", name)
        if wall_re.fullmatch(name):
            walls[name] = rec
        elif m and wall_re.fullmatch(m.group(1)):
            openings[name] = rec
        elif name not in spaces(records, building):
            other.append(name)
    return walls, openings, other


def spaces(records, building):
    """Записи-помещения: {имя: Record}."""
    space_re = re.compile(r"%s_[A-Z]\d_Space_\d\d" % re.escape(building))
    return {name: rec for name, rec in records.items() if space_re.fullmatch(name)}


def floor_records(records, building):
    """Помещения с полом не на уровне пола дома: {номер помещения: Record}."""
    return {int(name[-2:]): rec for name, rec in spaces(records, building).items()}      # не размер: номер — две последние цифры имени


def floor_level(records, building, number):
    """Чистый пол помещения относительно чистого пола дома, мм (0 — записи о нём в таблице нет)."""
    rec = floor_records(records, building).get(number)
    return rec.get(FLOOR_FIELD) if rec else 0.0


def wall_of(opening_name):
    """Имя стены, в которой стоит проём (по имени проёма)."""
    return opening_name.rsplit("_Opening_", 1)[0]


def _known(rec, field):
    """Текст значения поля, если поле есть и известно; иначе None."""
    c = rec.cells.get(field)
    return c.value if c and c.status != "неизвестно" and c.value else None


def problems(records, building):
    """Нарушения правил таблицы (пустой список — всё в порядке). building — код постройки, например 'EH'."""
    bad = []
    walls, openings, other = split(records, building)
    for name in other:
        bad.append("%s: имя не по стандарту (стена %s_E1_Wall_01 или %s_E1_Partition_01, проём — имя стены и _Opening_01)" % (
            name, building, building))

    # 1. У каждого значения — статус и источник (правила те же, что в params.py)
    for name, rec in records.items():
        for field, c in rec.cells.items():
            where = "%s, «%s»" % (name, field)
            if c.status not in params.STATUSES:
                bad.append("%s: недопустимый статус '%s'" % (where, c.status))
            elif c.status == "неизвестно":
                if c.value:
                    bad.append("%s: статус 'неизвестно', но значение задано" % where)
                if not c.note:
                    bad.append("%s: у неизвестного значения нет примечания" % where)
            else:
                if not c.value:
                    bad.append("%s: статус '%s', но значения нет" % (where, c.status))
                if not c.source:
                    bad.append("%s: нет источника" % where)

    # 2. Состав полей и допустимые значения
    def fields(name, rec, need):
        for f in need:
            if f not in rec.cells:
                bad.append("%s: нет поля «%s»" % (name, f))
        for f in rec.cells:
            if f not in need:
                bad.append("%s: лишнее поле «%s»" % (name, f))

    def choice(name, rec, field, allowed):
        v = _known(rec, field)
        if v is not None and v not in allowed:
            bad.append("%s, «%s»: недопустимое значение '%s' (можно: %s)" % (name, field, v, ", ".join(allowed)))
            return None
        return v

    def num(name, rec, field):
        v = _known(rec, field)
        if v is None:
            return None
        if number(v) is None:
            bad.append("%s, «%s»: '%s' — не число (миллиметры, дробная часть через точку)" % (name, field, v))
            return None
        x = number(v)
        if field in POSITIVE and x <= 0:
            bad.append("%s, «%s»: %s — должно быть больше нуля" % (name, field, v))
        if field in NOT_NEGATIVE and x < 0:
            bad.append("%s, «%s»: %s — не может быть меньше нуля" % (name, field, v))
        return x

    for name, rec in walls.items():
        fields(name, rec, WALL_FIELDS)
        kind = choice(name, rec, "тип", tuple(WALL_KINDS))
        word = re.search(r"_(Wall|Partition)_", name).group(1)
        if kind and WALL_KINDS[kind] != word:
            bad.append("%s: тип «%s», значит в имени должно быть %s, а не %s" % (name, kind, WALL_KINDS[kind], word))
        along = choice(name, rec, "вдоль", ("x", "y"))
        if along:
            choice(name, rec, "линия", ("ось",) + SIDES[along])
            choice(name, rec, "наружу", ("нет",) + SIDES[along])
        num(name, rec, "координата")
        ends = []
        for f in ENDS:
            v = _known(rec, f)
            if v is None:
                continue
            if number(v) is not None:
                ends.append(number(v))
            elif v not in walls:
                bad.append("%s, «%s»: '%s' — не число и не имя стены из таблицы" % (name, f, v))
            elif v == name or (along and _known(walls[v], "вдоль") == along):
                bad.append("%s, «%s»: стена %s — не поперечная" % (name, f, v))
        if len(ends) == 2 and ends[0] >= ends[1]:
            bad.append("%s: начало %s не меньше конца %s" % (name, fmt(ends[0]), fmt(ends[1])))

    levels = [0.0]
    for name, rec in spaces(records, building).items():
        fields(name, rec, (FLOOR_FIELD,))
        v = _known(rec, FLOOR_FIELD)
        if v is not None and number(v) is None:
            bad.append("%s, «%s»: '%s' — не число (миллиметры)" % (name, FLOOR_FIELD, v))
        elif v is not None:
            levels.append(number(v))

    spans, elements = {}, {}
    for name, rec in openings.items():
        wall = wall_of(name)
        if wall not in walls:
            bad.append("%s: нет стены %s" % (name, wall))
        fill = choice(name, rec, "заполнение", tuple(FILLS))
        fields(name, rec, OPENING_FIELDS + (("элемент",) if FILLS.get(fill) else ()))
        vals = {f: num(name, rec, f) for f in NUMBERS if f != "координата"}
        low = vals["низ"]
        if low is not None and low < 0 and FILLS.get(fill) != "Door":
            bad.append("%s, «низ»: %s — ниже пола дома может быть только дверь" % (name, fmt(low)))
        elif low is not None and low < min(levels):
            bad.append("%s, «низ»: %s — ниже самого низкого пола в таблице (%s)" % (name, fmt(low), fmt(min(levels))))
        if None not in vals.values():
            spans.setdefault(wall, []).append((vals["привязка"], vals["привязка"] + vals["ширина"], low, low + vals["высота"], name))
        el = _known(rec, "элемент")
        if el and FILLS.get(fill):
            storey = re.match(r"%s_[A-Z]\d" % re.escape(building), name).group(0)
            if not re.fullmatch(r"%s_%s_\d\d" % (re.escape(storey), FILLS[fill]), el):
                bad.append("%s, «элемент»: '%s' — для заполнения «%s» имя должно быть вида %s_%s_01" % (
                    name, el, fill, storey, FILLS[fill]))
            if el in elements:
                bad.append("%s, «элемент»: имя %s повторяется (уже у %s)" % (name, el, elements[el]))
            elements.setdefault(el, name)

    # 3. Проёмы одной стены не перекрываются; один над другим (форточка над дверью) стоять может
    for wall, items in spans.items():
        items.sort()
        for i, (a0, a1, low, top, n0) in enumerate(items):
            for b0, _, low1, top1, n1 in items[i + 1:]:
                if b0 < a1 and low1 < top and low < top1:
                    bad.append("%s и %s: проёмы перекрываются (%s…%s и от %s)" % (n0, n1, fmt(a0), fmt(a1), fmt(b0)))
    return bad


class Opening:
    """Проём с посчитанным положением, мм: вдоль стены a0…a1, над чистым полом z0…z1."""

    def __init__(self, rec, wall):
        self.name, self.rec, self.wall = rec.name, rec, wall
        self.a0 = wall.a0 + rec.get("привязка")
        self.a1 = self.a0 + rec.get("ширина")
        self.z0 = rec.get("низ")
        self.z1 = self.z0 + rec.get("высота")
        self.fill = rec.get("заполнение")
        self.element = rec.get("элемент") if FILLS[self.fill] else None


class Wall:
    """Стена с посчитанными координатами, мм: середина толщины c (поперёк), толщина t, от a0 до a1 вдоль."""

    def __init__(self, rec, t):
        self.name, self.rec, self.t = rec.name, rec, t
        self.kind, self.axis = rec.get("тип"), rec.get("вдоль")
        line, coord, out = rec.get("линия"), rec.get("координата"), rec.get("наружу")
        self.c = coord if line == "ось" else coord + (t / 2.0 if line[0] == "-" else -t / 2.0)
        self.outer = None if out == "нет" else out[0]      # None | '-' | '+': с какой стороны улица
        self.a0 = self.a1 = None
        self.openings = []

    def rect(self):
        """Прямоугольник стены в плане (x0, y0, x1, y1)."""
        h = self.t / 2.0
        if self.axis == "x":
            return (self.a0, self.c - h, self.a1, self.c + h)
        return (self.c - h, self.a0, self.c + h, self.a1)


def resolve(records, building, thickness):
    """Таблица → стены с координатами и проёмами: ([Wall в порядке таблицы], [нарушения геометрии]).

    thickness(тип стены) — полная толщина стены по params.py. Вызывать после problems(): таблица с
    нарушениями формата здесь остановит скрипт.
    """
    wall_recs, opening_recs, _ = split(records, building)
    walls = {n: Wall(r, thickness(r.get("тип"))) for n, r in wall_recs.items()}
    bad = []
    for w in walls.values():
        for end, attr in zip(ENDS, ("a0", "a1")):
            v = w.rec.get(end)
            if isinstance(v, str):      # имя поперечной стены: до её ближней грани
                q = walls[v]
                v = q.c + q.t / 2.0 if end == "начало" else q.c - q.t / 2.0
            setattr(w, attr, v)
        if w.a0 >= w.a1:
            bad.append("%s: начало %s не меньше конца %s" % (w.name, fmt(w.a0), fmt(w.a1)))
    for w in walls.values():
        for end in ENDS:
            v = w.rec.get(end)
            if isinstance(v, str) and not (walls[v].a0 - walls[v].t <= w.c <= walls[v].a1 + walls[v].t):
                bad.append("%s, «%s»: стена %s не доходит до линии этой стены" % (w.name, end, v))
    for n, r in opening_recs.items():
        w = walls[wall_of(n)]
        o = Opening(r, w)
        w.openings.append(o)
        if o.a1 > w.a1 + EPS:
            bad.append("%s: проём кончается на %s, а стена — на %s" % (n, fmt(o.a1), fmt(w.a1)))
    for w in walls.values():
        w.openings.sort(key=lambda o: o.a0)
    return list(walls.values()), bad


def walls_of(building, thickness):
    """Стены постройки с координатами из её таблицы на диске — для скриптов, которые сверяют готовую модель с таблицей.

    Таблица с нарушениями — ValueError: её чинят по сообщениям check_params.py, а не здесь.
    """
    records, bad = load(building)
    bad = bad + problems(records, building)
    walls, geo = resolve(records, building, thickness) if not bad else ([], [])
    if bad or geo or not walls:
        raise ValueError("таблица плана %s с нарушениями (%d): %s" % (building, len(bad) + len(geo), "; ".join((bad + geo)[:2]) or "нет стен"))      # не размер: сколько нарушений показать
    return walls


def outline(walls):
    """Габарит постройки по наружным граням стен, мм: (x0, y0, x1, y1)."""
    rects = [w.rect() for w in walls]
    return min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)


MARK = {"Wall": "С", "Partition": "П", "Window": "О", "Door": "Д"}


def mark(name):
    """Короткая марка для листов по имени из IFC: EH_E1_Wall_05 → С5, EH_E1_Partition_03 → П3,
    EH_E1_Window_07 → О7, EH_E1_Door_02 → Д2; проём без заполнения EH_E1_Wall_05_Opening_01 → С5.1."""
    m = re.fullmatch(r".+?_(Wall|Partition)_(\d\d)_Opening_(\d\d)", name)
    if m:
        return "%s%d.%d" % (MARK[m.group(1)], int(m.group(2)), int(m.group(3)))      # не размер: номер группы в шаблоне имени
    m = re.fullmatch(r".+_(Wall|Partition|Window|Door)_(\d\d)", name)
    if not m:
        raise ValueError("Нет марки для имени '%s'" % name)
    return "%s%d" % (MARK[m.group(1)], int(m.group(2)))


def over_another(o, wall):
    """Проём стоит над другим проёмом той же стены (форточка над дверью): в плане они на одном месте."""
    return any(q is not o and q.a0 < o.a1 and o.a0 < q.a1 and q.z1 <= o.z0 + EPS for q in wall.openings)


class Segment:
    """Отрезок размерной цепочки вдоль стены: kind — 'простенок' | 'проём' | 'стена' (примыкает поперечная)."""

    def __init__(self, kind, a0, a1, ref=None):
        self.kind, self.a0, self.a1, self.ref = kind, a0, a1, ref      # ref — Opening или примыкающая Wall


def chain(w, walls):
    """Размерная цепочка вдоль стены w от её начала до конца: ([Segment], [нарушения]).

    В цепочку входят проёмы стены и поперечные стены, которые в неё упираются (их толщина); между
    ними — простенки. Сумма отрезков равна длине стены. Проём над другим проёмом в цепочку не входит:
    его место вдоль стены уже занято нижним.
    """
    events = [Segment("проём", o.a0, o.a1, o) for o in w.openings if not over_another(o, w)]
    for q in walls:
        if w.name in (q.rec.get("начало"), q.rec.get("конец")):
            events.append(Segment("стена", max(q.c - q.t / 2.0, w.a0), min(q.c + q.t / 2.0, w.a1), q))
    out, bad, at = [], [], w.a0
    for e in sorted(events, key=lambda e: e.a0):
        if e.a0 < at - EPS:
            bad.append("%s: на отметке %s накладываются проём и примыкающая стена (%s)" % (w.name, fmt(e.a0), e.ref.name))
        elif e.a0 > at + EPS:
            out.append(Segment("простенок", at, e.a0))
        out.append(e)
        at = max(at, e.a1)
    if w.a1 > at + EPS:
        out.append(Segment("простенок", at, w.a1))
    return out, bad
