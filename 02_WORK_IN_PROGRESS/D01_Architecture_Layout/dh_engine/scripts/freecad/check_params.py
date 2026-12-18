"""Проверка params.py и таблиц плана: у каждого размера есть статус и источник; сверка со справочным документом.

Запуск:  scripts/run.sh python scripts/freecad/check_params.py
Печатает сводку по статусам и список неизвестных параметров (их надо выяснить у владельца).
Таблицы плана (`<постройка>_table.csv`, формат — в plan_table.py) проверяются все, какие есть;
сама проверка таблицы испытывается на образце с нарочно внесёнными ошибками.
"""
import collections
import copy
import glob
import os
import re
import sys

sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts"))
sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts", "freecad"))
import dhlib
import eh_wall_types
import params
import plan_table

# Образцовая таблица для испытания проверки. Числа выдуманы: это не размеры дома.
SAMPLE = {
    "TEST_E1_Wall_01": {"тип": "несущая", "вдоль": "x", "линия": "-Y", "координата": "0", "начало": "0", "конец": "5000", "наружу": "-Y"},
    "TEST_E1_Wall_02": {"тип": "несущая", "вдоль": "y", "линия": "-X", "координата": "0", "начало": "TEST_E1_Wall_01", "конец": "4000",
                        "наружу": "-X"},
    "TEST_E1_Partition_01": {"тип": "перегородка", "вдоль": "y", "линия": "ось", "координата": "3000", "начало": "TEST_E1_Wall_01",
                             "конец": "4000", "наружу": "нет"},
    "TEST_E1_Wall_01_Opening_01": {"привязка": "1000", "ширина": "1200", "высота": "1400", "низ": "900", "заполнение": "окно",
                                   "элемент": "TEST_E1_Window_01"},
    "TEST_E1_Wall_01_Opening_02": {"привязка": "3000", "ширина": "900", "высота": "2100", "низ": "0", "заполнение": "дверь наружная",
                                   "элемент": "TEST_E1_Door_01"},
    "TEST_E1_Partition_01_Opening_01": {"привязка": "500", "ширина": "900", "высота": "2100", "низ": "0", "заполнение": "нет"},
}
W1, W2, P1 = "TEST_E1_Wall_01", "TEST_E1_Wall_02", "TEST_E1_Partition_01"
O1, O2, O3 = W1 + "_Opening_01", W1 + "_Opening_02", P1 + "_Opening_01"
VALUE, STATUS, SOURCE = 2, 3, 4     # номера столбцов строки таблицы


def sample_rows():
    return [[name, f, v, "предварительно", "проверочный пример", ""] for name, fields in SAMPLE.items() for f, v in fields.items()]


def put(col, name, field, value):
    def edit(rows):
        next(r for r in rows if r[0] == name and r[1] == field)[col] = value
    return edit


def drop(name, field):
    def edit(rows):
        rows.remove(next(r for r in rows if r[0] == name and r[1] == field))
    return edit


def add(*row):
    def edit(rows):
        rows.append(list(row))
    return edit


def rename(old, new):
    def edit(rows):
        for r in rows:
            if r[0] == old:
                r[0] = new
    return edit


# Порча образца: (что испорчено, правка строк, слова, которые обязано содержать сообщение проверки)
DEFECTS = [
    ("у значения нет статуса", put(STATUS, W1, "координата", ""), "недопустимый статус"),
    ("у значения нет источника", put(SOURCE, O1, "ширина", ""), "нет источника"),
    ("статус «неизвестно», а значение задано", put(STATUS, W1, "координата", "неизвестно"), "значение задано"),
    ("у стены нет поля", drop(W1, "конец"), "нет поля «конец»"),
    ("у стены лишнее поле", add(W1, "высота", "3000", "предварительно", "проверочный пример", ""), "лишнее поле «высота»"),
    ("имя записи не по стандарту", rename(P1, "Перегородка 1"), "имя не по стандарту"),
    ("несущая стена названа перегородкой", put(VALUE, P1, "тип", "несущая"), "в имени должно быть Wall"),
    ("сторона не от той оси", put(VALUE, W1, "наружу", "+X"), "недопустимое значение '+X'"),
    ("минус набран длинным знаком", put(VALUE, W1, "линия", "−Y"), "недопустимое значение"),
    ("конец стены опирается на параллельную стену", put(VALUE, W2, "начало", P1), "не поперечная"),
    ("конец стены опирается на стену, которой нет", put(VALUE, W2, "начало", "TEST_E1_Wall_09"), "не имя стены"),
    ("начало стены больше конца", put(VALUE, W1, "начало", "6000"), "не меньше конца"),
    ("проём в стене, которой нет", rename(O3, "TEST_E1_Partition_07_Opening_01"), "нет стены"),
    ("размер записан с запятой и единицей", put(VALUE, O1, "ширина", "1,2 м"), "не число"),
    ("ширина проёма — ноль", put(VALUE, O1, "ширина", "0"), "больше нуля"),
    ("окно без имени элемента", drop(O1, "элемент"), "нет поля «элемент»"),
    ("у арки записан элемент", add(O3, "элемент", "TEST_E1_Door_02", "предварительно", "проверочный пример", ""), "лишнее поле «элемент»"),
    ("окно названо дверью", put(VALUE, O1, "элемент", "TEST_E1_Door_05"), "имя должно быть вида"),
    ("у двух проёмов один элемент", put(VALUE, O2, "элемент", "TEST_E1_Window_01"), "повторяется"),
    ("проёмы одной стены перекрываются", put(VALUE, O2, "привязка", "2000"), "перекрываются"),
    ("одно поле записано дважды", add(W1, "тип", "несущая", "предварительно", "проверочный пример", ""), "записано дважды"),
    ("в строке не шесть столбцов", add(W1, "тип"), "столбцов 2"),
]


def table_problems(text, building):
    records, bad = plan_table.parse(text)
    return records, bad + plan_table.problems(records, building)


def check_table_checker():
    """Испытание проверки таблицы: образец чист, каждая порча образца найдена."""
    text = plan_table.rows_to_text(sample_rows())
    records, bad = table_problems(text, "TEST")
    for b in bad:
        dhlib.log("ОБРАЗЕЦ:", b)
    again, _ = plan_table.parse(plan_table.dump(records))
    same = [(n, f, c.value, c.status, c.source, c.note) for n, r in records.items() for f, c in r.cells.items()] == \
           [(n, f, c.value, c.status, c.source, c.note) for n, r in again.items() for f, c in r.cells.items()]
    dhlib.check(not bad and len(records) == len(SAMPLE) and same,
                "образцовая таблица плана: записей %d, нарушений %d, запись и чтение дают то же самое" % (len(records), len(bad)))
    dhlib.check(records[O1].get("ширина") == float(SAMPLE[O1]["ширина"]) and records[W2].get("начало") == W1
                and records[W1].get("начало") == float(SAMPLE[W1]["начало"]),
                "значения читаются из таблицы: размер — числом, опора на стену — её именем")
    missed = []
    for what, edit, words in DEFECTS:
        rows = copy.deepcopy(sample_rows())
        edit(rows)
        _, bad = table_problems(plan_table.rows_to_text(rows), "TEST")
        if not any(words in b for b in bad):
            missed.append(what)
            dhlib.log("НЕ ПОЙМАНО:", what, "— проверка сказала:", bad)
    dhlib.check(not missed, "проверка таблицы плана ловит каждую из %d порч образца (не поймано %d: %s)" % (
        len(DEFECTS), len(missed), missed or "—"))


def check_tables():
    """Проверяет все таблицы плана, какие есть в scripts/freecad/. Возвращает их число."""
    paths = sorted(glob.glob(plan_table.table_path("*")))
    for path in paths:
        building = os.path.basename(path)[:-len("_table.csv")].upper()
        records, bad = plan_table.load(building)
        bad += plan_table.problems(records, building)
        for b in bad:
            dhlib.log("ТАБЛИЦА %s:" % building, b)
        walls, openings, _ = plan_table.split(records, building)
        counts = collections.Counter(c.status for r in records.values() for c in r.cells.values())
        dhlib.check(not bad and records, "таблица плана %s: стен %d, проёмов %d, значений %d %s, нарушений %d" % (
            building, len(walls), len(openings), sum(counts.values()), dict(counts), len(bad)))
    return len(paths)


def check_derived():
    """Производные размеры: формула толщины кладки (на выдуманном кирпиче — это не размеры дома) и слои пола."""
    length, width, joint = 200, 90, 8
    cases = [(0.5, width), (1, length), (1.5, length + joint + width), (2, 2 * length + joint), (2.5, 2 * length + width + 2 * joint)]
    wrong = ["%s кирпича: %s, а должно быть %s" % (n, eh_wall_types.masonry(n, length, width, joint), want)
             for n, want in cases if abs(eh_wall_types.masonry(n, length, width, joint) - want) > 1e-9]
    refused = 0
    for n in (0, -1, 0.7, 1.25):
        try:
            eh_wall_types.masonry(n, length, width, joint)
        except ValueError:
            refused += 1
    dhlib.check(not wrong and refused == 4, "формула толщины кладки: верных примеров %d из %d, отказов на негодном числе кирпичей %d из 4 (%s)" % (
        len(cases) - len(wrong), len(cases), refused, wrong or "—"))
    bad = []
    for item in params.get("eh.floor_layers"):
        thickness = params.PARAMS.get(item[1]) if len(item) == 2 else None
        if thickness is None or not isinstance(thickness.value, (int, float)):
            bad.append(str(item))
    dhlib.check(not bad and params.get("eh.floor_layers"), "слои пола (eh.floor_layers): у каждого из %d слоёв назван материал и параметр толщины с числом (нарушений %d: %s)" % (
        len(params.get("eh.floor_layers")), len(bad), bad or "—"))


def inventory_layers():
    """Читает таблицу слоёв из docs/facts/reference_inventory.md: имя слоя -> 6 чисел."""
    rows = {}
    with open(dhlib.path("docs", "facts", "reference_inventory.md"), encoding="utf-8") as fh:
        for line in fh:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 9 and re.fullmatch(r"-?\d+", cells[2] or ""):
                rows[cells[0].strip("*")] = [int(c) for c in cells[2:8]]  # X от, X до, Y от, Y до, Z от, Z до; «*» — выделение строки «Вся модель»
    return rows


def main():
    bad = params.problems()
    for b in bad:
        dhlib.log("НАРУШЕНИЕ:", b)
    dhlib.check(not bad, "у всех параметров корректные статус и источник")

    # Параметры со статусом sketchup должны совпадать с таблицей слоёв (защита от опечаток)
    layers = inventory_layers()
    dhlib.check(len(layers) > 0, "таблица слоёв прочитана (%d строк); нужные слои ищутся по именам ниже" % len(layers))
    column = {"X от": 0, "X до": 1, "Y от": 2, "Y до": 3, "Z от": 4, "Z до": 5}
    compared = 0
    for name, p in params.PARAMS.items():
        if p.status != "sketchup":
            continue
        m = re.search(r"слой «([^»]+)», ([XYZ] (?:от|до))", p.source)
        if not m:
            dhlib.check(False, "%s: источник не указывает слой и столбец" % name)
            continue
        matches = [k for k in layers if k.startswith(m.group(1))]
        if len(matches) != 1:
            dhlib.check(False, "%s: слой «%s» найден %d раз" % (name, m.group(1), len(matches)))
            continue
        expected = layers[matches[0]][column[m.group(2)]]
        compared += 1
        if p.value != expected:
            dhlib.check(False, "%s = %s, а в справочном документе %s" % (name, p.value, expected))
    dhlib.check(compared > 0, "сверено с документом параметров: %d" % compared)

    check_derived()
    check_table_checker()
    tables = check_tables()
    dhlib.check(os.path.isfile(plan_table.table_path("EH")), "таблица плана старого дома есть (всего таблиц плана: %d)" % tables)

    counts = collections.Counter(p.status for p in params.PARAMS.values())
    dhlib.log("Всего параметров:", len(params.PARAMS), dict(counts))
    for name, p in params.PARAMS.items():
        if p.status == "неизвестно":
            dhlib.log("  НЕИЗВЕСТНО:", name, "—", p.note)


if __name__ == "__main__":
    dhlib.run(main)
