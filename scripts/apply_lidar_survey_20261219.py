"""Apply the verified iPhone LiDAR RoomPlan survey (2026-12-19) to dh_engine eh_table.csv.

Source: 02_WORK_IN_PROGRESS/D01_Architecture_Layout/lidar_scans/Lidar_scan.zip (5 rooms).
Writes eh_table.csv and patches eh.ceiling_gkl_drop in params.py. Previous versions are
archived by the caller into 99_ARCHIVE/dh_engine_tables/.
"""

from __future__ import annotations

import csv
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FC = REPO / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts/freecad"
SRC = "iPhone LiDAR RoomPlan (Lidar_scan.zip, 2026-12-19)"
BRICK = "docs/brief.md, «Старый дом»: наружные стены — кладка в 1,5 кирпича"
BEARING = "docs/brief.md, «Старый дом»: несущие стены в 1,5 кирпича"
GKL_SRC = "проектная привязка из SketchUp (каркас ГКЛ не возведён на 2026-12-19)"
GKL_NOTE = "на дату LiDAR 2026-12-19 каркас ГКЛ ещё не возведён"


def wall(
    name,
    kind,
    axis,
    line,
    coord,
    start,
    end,
    out,
    status="замер",
    src=SRC,
    note="",
    kind_status="решение",
    kind_src=BRICK,
    kind_note="",
):
    return [
        [name, "тип", kind, kind_status, kind_src, kind_note],
        [name, "вдоль", axis, status, src, note],
        [name, "линия", line, status, src, ""],
        [name, "координата", coord, status, src, ""],
        [name, "начало", start, status, src, ""],
        [name, "конец", end, status, src, ""],
        [name, "наружу", out, status, src, ""],
    ]


def opening(
    wall_name,
    n,
    offset,
    width,
    height,
    sill,
    fill,
    element,
    note="",
    status="замер",
    src=SRC,
    fill_status=None,
    fill_src=None,
):
    rec = f"{wall_name}_Opening_{n:02d}"
    rows = [
        [rec, "привязка", offset, status, src, note],
        [rec, "ширина", width, status, src, ""],
        [rec, "высота", height, status, src, ""],
        [rec, "низ", sill, status, src, ""],
        [rec, "заполнение", fill, fill_status or status, fill_src or src, ""],
    ]
    if element:
        rows.append(
            [rec, "элемент", element, "решение", "docs/standard.md, раздел 4: имя по порядку", ""]
        )
    return rows


def build() -> list[list[str]]:
    p = "EH_E1_"
    rows: list[list[str]] = []
    thick = "толщина в модели 420 мм"
    rows += wall(
        p + "Wall_01",
        "несущая",
        "x",
        "-Y",
        "0",
        "13314",
        "26175",
        "-Y",
        note="южный фасад",
        kind_note=thick,
    )
    rows += wall(
        p + "Wall_02",
        "несущая",
        "x",
        "+Y",
        "10368",
        "13314",
        "26175",
        "+Y",
        note="северный фасад к веранде; 420+9528+420",
        kind_note=thick,
    )
    rows += wall(
        p + "Wall_03",
        "несущая",
        "y",
        "-X",
        "13314",
        p + "Wall_01",
        p + "Wall_02",
        "-X",
        note="глухая: окна О6 на объекте нет",
        kind_note=thick,
    )
    rows += wall(
        p + "Wall_04",
        "несущая",
        "y",
        "+X",
        "26175",
        p + "Wall_01",
        p + "Wall_02",
        "+X",
        note="восточный фасад: кухня, душевая, котельная",
        kind_note=thick,
    )
    rows += wall(
        p + "Partition_01",
        "перегородка котельной",
        "x",
        "ось",
        "2305",
        p + "Wall_06",
        p + "Wall_04",
        "нет",
        kind_src="docs/brief.md, «Старый дом»: перегородка котельная — санузел в пол-кирпича",
        kind_note="толщина в модели 160 мм",
    )
    rows += wall(
        p + "Partition_02",
        "перегородка",
        "x",
        "ось",
        "4489",
        p + "Wall_06",
        p + "Wall_04",
        "нет",
        kind_status="предварительно",
        kind_src="допущение: перегородка кухня — душевая в пол-кирпича",
        kind_note="толщина в модели 160 мм",
    )
    for i, (coord, a, b, ax) in {
        3: ("4629", "Wall_03", "Wall_05", "x"),
        4: ("6577", "Wall_03", "Wall_05", "x"),
        5: ("16620", "Partition_03", "Partition_04", "y"),
    }.items():
        rows += wall(
            p + f"Partition_{i:02d}",
            "перегородка ГКЛ",
            ax,
            "ось",
            coord,
            p + a,
            p + b,
            "нет",
            status="предварительно",
            src=GKL_SRC,
            kind_status="предварительно",
            kind_src="docs/brief.md, «Старый дом»: перегородка санузла мастер-спальни из ГКЛ",
            kind_note=GKL_NOTE,
        )
    rows += wall(
        p + "Wall_05",
        "несущая",
        "y",
        "ось",
        "18256",
        p + "Wall_01",
        p + "Wall_02",
        "нет",
        kind_src=BEARING,
        kind_note=thick,
    )
    rows += wall(
        p + "Wall_06",
        "несущая",
        "y",
        "ось",
        "23068",
        p + "Wall_01",
        p + "Wall_02",
        "нет",
        kind_src=BEARING,
        kind_note=thick,
    )

    w1, w2, w4 = p + "Wall_01", p + "Wall_02", p + "Wall_04"
    rows += opening(
        w1,
        1,
        "1113",
        "1145",
        "1475",
        "999",
        "окно",
        p + "Window_01",
        "пом. 1, левое окно (было 2400 мм)",
    )
    rows += opening(
        w1, 2, "2826", "1165", "1455", "999", "окно", p + "Window_10", "пом. 1, правое окно"
    )
    rows += opening(
        w1,
        3,
        "5907",
        "1196",
        "1467",
        "999",
        "окно",
        p + "Window_02",
        "пом. 5, левое окно (было 2400 мм)",
    )
    rows += opening(
        w1, 4, "7720", "1108", "1486", "970", "окно", p + "Window_11", "пом. 5, правое окно"
    )
    rows += opening(
        w1,
        5,
        "10794",
        "887",
        "531",
        "1940",
        "окно",
        p + "Window_03",
        "пом. 6; 2425 мм от пола котельной (пол ниже на ~485 мм)",
    )
    rows += opening(
        w2,
        1,
        "1142",
        "1155",
        "1527",
        "971",
        "окно",
        p + "Window_04",
        "пом. 3, левое окно (было 2400 мм)",
    )
    rows += opening(
        w2, 2, "2797", "1213", "1497", "971", "окно", p + "Window_12", "пом. 3, правое окно"
    )
    rows += opening(
        w2,
        3,
        "5858",
        "1225",
        "2506",
        "0",
        "входная группа",
        p + "Door_01",
        "главный вход из зала, с фрамугой",
        fill_status="решение",
        fill_src="docs/brief.md: входная дверь из термо-стеклопакетов",
    )
    rows += opening(
        w2, 4, "7564", "951", "1511", "937", "окно", p + "Window_05", "пом. 5, на веранду"
    )
    rows += opening(
        w2,
        5,
        "10769",
        "859",
        "2434",
        "0",
        "входная группа",
        p + "Door_02",
        "вход из кухни, с фрамугой (medium)",
        fill_status="решение",
        fill_src="docs/brief.md: входная дверь со стороны кухни",
    )
    rows += opening(
        w4,
        1,
        "727",
        "846",
        "2435",
        "0",
        "дверь наружная",
        p + "Door_03",
        "RED ZONE: вход в котельную; полный проём 2920 мм от пола котельной; нужна решётка >=250 см²",
    )
    rows += opening(
        w4, 2, "2241", "580", "678", "1852", "окно", p + "Window_07", "пом. 7, высокое окно"
    )
    rows += opening(
        w4,
        3,
        "4401",
        "1333",
        "1509",
        "988",
        "окно",
        p + "Window_08",
        "пом. 8; низ 988 мм > столешницы 900 мм",
    )
    rows += opening(w4, 4, "7727", "840", "1545", "952", "окно", p + "Window_09", "пом. 8 (medium)")
    rows += opening(
        p + "Partition_02",
        1,
        "287",
        "864",
        "2230",
        "0",
        "дверь межкомнатная",
        p + "Door_04",
        "кухня—душевая, среднее двух сканов",
        fill_status="решение",
        fill_src="проектная дверь в существующем проёме",
    )
    for pn, n, off, wd, element, note in (
        (3, 1, "3350", "900", "Door_05", "отступ от С5 62 мм"),
        (4, 1, "1110", "800", "Door_06", ""),
        (4, 2, "3350", "900", "Door_07", "отступ от С5 62 мм"),
    ):
        rows += opening(
            p + f"Partition_{pn:02d}",
            n,
            off,
            wd,
            "2100",
            "0",
            "дверь межкомнатная",
            p + element,
            note,
            status="предварительно",
            src=GKL_SRC,
        )
    rows += opening(
        p + "Wall_05",
        1,
        "4536",
        "1152",
        "2220",
        "0",
        "нет",
        None,
        "зал—холл; среднее Зал 1124 / Спальни 1180",
    )
    rows += opening(
        p + "Wall_06",
        1,
        "4565",
        "1068",
        "2230",
        "0",
        "нет",
        None,
        "зал—кухня: открытый проём без остекления (ответ на Q13b)",
    )

    out: list[list[str]] = [["запись", "поле", "значение", "статус", "источник", "примечание"]]
    last = None
    for row in rows:
        if last is not None and row[0] != last:
            out.append([])
        out.append(row)
        last = row[0]
    return out


def main() -> None:
    with open(FC / "eh_table.csv", "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter=";", lineterminator="\n")
        for row in build():
            if row:
                writer.writerow(row)
            else:
                fh.write("\n")
    params = FC / "params.py"
    text = params.read_text(encoding="utf-8")
    old = (
        '"eh.ceiling_gkl_drop": P(50, "предварительно", "типовое значение; владелец не называл, '
        'заменить замером",'
    )
    new = (
        '"eh.ceiling_gkl_drop": P(330, "замер", "iPhone LiDAR RoomPlan (Lidar_scan.zip, 2026-12-19): '
        'пол—плита 3030 мм минус чистый потолок ГКЛ 2700 мм",'
    )
    if old in text:
        params.write_text(text.replace(old, new), encoding="utf-8")
    print("eh_table.csv written")


if __name__ == "__main__":
    main()
