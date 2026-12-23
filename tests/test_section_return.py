"""The section comes back: the difference by the points' numbers, then the table and sheets."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ezdxf
import pytest
from openpyxl import Workbook, load_workbook

from karkas_ai.services import section_files, section_return
from karkas_ai.services.base_plan import PLAN
from karkas_ai.services.section_files import CEILING, Row, SectionFileError

ROOM, NEXT = "Кухня", "Гостиная-столовая"
HOUSE: dict[str, Any] = {
    "ceiling": 2700,
    "walls": [
        {"name": "south", "axis": "x", "thickness": 400, "rect": [0, 0, 8100, 400], "openings": [
            {"name": "window", "kind": "window", "rect": [1000, 0, 2200, 400], "width": 1200,
             "sill": 900, "height": 1400}]},
        {"name": "between", "axis": "y", "thickness": 100, "rect": [4000, 400, 4100, 3400],
         "openings": []},
    ],
    "wall_section": [],
    "rooms": [
        {"number": 1, "name": ROOM, "rect": [0, 400, 4000, 3400], "label": [2000, 2000],
         "area_m2": 12.0, "outline": [[0, 400], [4000, 400], [4000, 3400], [0, 3400]]},
        {"number": 2, "name": NEXT, "rect": [4100, 400, 8100, 3400], "label": [6000, 2000],
         "area_m2": 12.0, "outline": [[4100, 400], [8100, 400], [8100, 3400], [4100, 3400]]},
    ],
}  # fmt: skip
ROWS = [
    Row(1, ROOM, "socket_2", "юг", 500, 0, 300, "kitchen", x=500, y=400, note="стол; фартук"),
    Row(2, ROOM, "socket_1", "запад", 1000, 0, 300, "kitchen", x=0, y=2400),
    Row(4, ROOM, "spot", CEILING, 2000, 1500, 0, "light", "общий", x=2000, y=1900),
    Row(5, NEXT, "socket_1", "запад", 600, 0, 300, "living", x=4100, y=2800),
]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for path, text in (
        (PLAN, json.dumps(HOUSE)),
        (section_return.TABLE, section_files.rows_csv(ROWS)),
    ):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    section_return.issue(tmp_path)
    return tmp_path


def test_a_return_made_over_an_earlier_house_is_told_so(repo: Path) -> None:
    def edit(ws: Any) -> None:
        ws["G2"] = 1100

    back = _table(repo, edit)
    assert section_return.receive(repo, [back], "Электрик")["difference"]["look"] == []
    house = {**HOUSE, "sources": {"dream_home.ifc": "another"}}
    (repo / PLAN).write_text(json.dumps(house), encoding="utf-8")
    says = section_return.receive(repo, [back], "Электрик")["difference"]
    assert says["look"] == [
        "Дом изменился после того, как файл был взят: точки сверены с нынешними стенами"
    ]
    assert says["changed"] == ["№ 1 Розетка, мест 2, Кухня: высота 300 → 1100"]


def _table(repo: Path, edit: Callable[[Any], None]) -> Path:
    """The table given out, edited the way a person does it in a spreadsheet."""
    book: Workbook = load_workbook(repo / section_return.OUT / "ЭО_точки.xlsx")
    edit(book["Точки"])
    path = repo / "back.xlsx"
    book.save(path)
    return path


def _drawing(repo: Path, edit: Callable[[dict[int, Any], Any], None]) -> Path:
    doc = ezdxf.readfile(repo / section_return.OUT / "ЭО_план.dxf")
    msp = doc.modelspace()
    edit({int(r.dxf.name[3:6]): r for r in msp.query("INSERT")}, msp)
    path = repo / "back.dxf"
    doc.saveas(path)
    return path


def _now(repo: Path) -> dict[int, Row]:
    return {
        r.number: r
        for r in section_files.parse_csv((repo / section_return.TABLE).read_text("utf-8"))
    }


def _apply(repo: Path, number: int, **more: Any) -> dict[str, Any]:
    def rebuild(before: Callable[[], object]) -> dict[str, Any]:
        before()
        return {"packages_rebuilt": []}

    return section_return.apply(repo, number, "ГИП", rebuild, **more)


def test_files_nobody_edited_give_no_difference(repo: Path) -> None:
    out = repo / section_return.OUT
    for name in ("ЭО_точки.xlsx", "ЭО_точки.csv", "ЭО_план.dxf"):
        says = section_return.receive(repo, [out / name], "Электрик")["difference"]
        assert section_return.text(says) == "Разницы нет.", name
    with pytest.raises(SectionFileError, match="нечего вносить"):
        _apply(repo, 1)


def test_a_table_changes_adds_and_removes_points(repo: Path) -> None:
    def edit(ws: Any) -> None:
        ws["E2"], ws["G2"] = 700, 1100  # point 1: along the wall and higher
        ws["C3"] = "Розетка, мест 2"  # point 2: another device, by its name
        ws.delete_rows(4)  # point 4 is gone
        ws.append([None, NEXT, "Розетка, мест 1", "восток", 800, None, 300,
                   "Розетки: гостиная, холл"])  # fmt: skip
        ws.append([None, "Чердак", "Розетка, мест 1", "юг", 800])

    before = (repo / section_return.TABLE).read_text("utf-8")
    record = section_return.receive(repo, [_table(repo, edit)], "Электрик")
    says = record["difference"]
    assert says["changed"] == [
        "№ 1 Розетка, мест 2, Кухня: вдоль 500 → 700, высота 300 → 1100",
        "№ 2 Розетка, мест 1, Кухня: прибор Розетка, мест 1 → Розетка, мест 2",
    ]
    assert says["removed"] == ["№ 4 Светильник точечный встраиваемый, Кухня"]
    assert says["new"][0].startswith("№ 6 Розетка, мест 1, Гостиная-столовая: восток, вдоль 800")
    assert says["refused"] == ["Новая точка Розетка, мест 1, Чердак, юг: нет помещения «Чердак»"]
    assert "Розетка, мест 1: 2 → 2 шт" not in says["effect"]
    assert "Розетка, мест 2: 1 → 2 шт" in says["effect"]
    assert (repo / section_return.TABLE).read_text("utf-8") == before  # receiving changes nothing
    _apply(repo, record["number"])
    now = _now(repo)
    assert sorted(now) == [1, 2, 5, 6]
    assert (now[1].along, now[1].x, now[1].height, now[1].note) == (700, 700, 1100, "стол; фартук")
    assert (now[6].x, now[6].y, now[6].line) == (8100, 2600, "living")
    # the files given out follow the table; the same return is not written twice
    drawn = section_files.read_dxf(ezdxf.readfile(repo / section_return.OUT / "ЭО_план.dxf"))
    assert drawn.points[1] == (700, 400)
    with pytest.raises(SectionFileError, match="уже внесён"):
        _apply(repo, record["number"])


def test_a_drawing_moves_points_to_the_wall_they_stand_at(repo: Path) -> None:
    def edit(points: dict[int, Any], msp: Any) -> None:
        points[1].dxf.insert = (3000, 460)  # along the same wall, a little off it
        points[2].dxf.insert = (4090, 1400)  # to the other side of the partition: another room
        points[4].dxf.insert = (2500, 1900)
        msp.delete_entity(points[5])
        msp.add_blockref("ЭО_Розетка", (3500, 400))

    path = _drawing(repo, edit)
    says = section_return.receive(repo, [path], "Электрик")["difference"]
    assert says["changed"] == [
        "№ 1 Розетка, мест 2, Кухня: вдоль 500 → 3000",
        "№ 2 Розетка, мест 1, Кухня: помещение Кухня → Гостиная-столовая, вдоль 1000 → 2000",
        "№ 4 Светильник точечный встраиваемый, Кухня: вдоль 2000 → 2500",
    ]
    assert says["look"] == [
        "№ 5 Розетка, мест 1, Гостиная-столовая: нет на чертеже. Точка остаётся, пока её не "
        "уберут явно"
    ]
    assert "без номера" in says["refused"][0]
    _apply(repo, 1)
    now = _now(repo)
    assert (now[1].x, now[1].y) == (3000, 400) and 5 in now
    assert (now[2].room, now[2].x) == (NEXT, 4100)
    section_return.receive(repo, [path], "Электрик")
    _apply(repo, 2, remove=True)
    assert 5 not in _now(repo)


def test_what_cannot_stand_there_is_refused_and_the_row_stays(repo: Path) -> None:
    def edit(points: dict[int, Any], msp: Any) -> None:
        points[1].dxf.insert = (1500, 400)  # under the window: fine for a low socket
        points[2].dxf.insert = (2000, 1900)  # the middle of the room
        points[4].dxf.insert = (2000, 9000)

    says = section_return.receive(repo, [_drawing(repo, edit)], "Электрик")["difference"]
    assert len(says["changed"]) == 1
    assert [x.split(": ")[1] for x in says["refused"]] == [
        "на чертеже стоит не у стены", "на чертеже стоит вне помещений"
    ]  # fmt: skip

    def raise_it(ws: Any) -> None:
        ws["E2"], ws["G2"] = 1500, 1100

    says = section_return.receive(repo, [_table(repo, raise_it)], "Электрик")["difference"]
    assert says["refused"] == ["№ 1 Розетка, мест 2, Кухня: попадает в проём window"]


def test_work_done_meanwhile_is_kept(repo: Path) -> None:
    def edit(ws: Any) -> None:
        ws["G2"] = 400

    back = _table(repo, edit)
    table = repo / section_return.TABLE
    # somebody moved point 1 and raised point 2 while the file was away
    text = table.read_text("utf-8").replace("юг;500;", "юг;900;")
    table.write_text(text.replace("запад;1000;0;300", "запад;1000;0;900"), encoding="utf-8")
    says = section_return.receive(repo, [back], "Электрик")["difference"]
    assert says["changed"] == ["№ 1 Розетка, мест 2, Кухня: высота 300 → 400"]
    _apply(repo, 1)
    now = _now(repo)
    assert (now[1].along, now[1].height, now[2].height) == (900, 400, 900)


def test_a_failed_rebuild_leaves_the_return_unapplied(repo: Path) -> None:
    def edit(ws: Any) -> None:
        ws["G2"] = 400

    section_return.receive(repo, [_table(repo, edit)], "Электрик")

    def rebuild(before: Callable[[], object]) -> dict[str, Any]:
        raise RuntimeError("no")

    with pytest.raises(RuntimeError):
        section_return.apply(repo, 1, "ГИП", rebuild)
    record = json.loads((repo / section_return.RETURNS / "1/record.json").read_text("utf-8"))
    assert record["applied"] is None


def test_files_that_are_not_the_section_are_refused(repo: Path) -> None:
    empty = io.BytesIO()
    Workbook().save(empty)
    for name, data, says in (
        ("a.xlsx", empty.getvalue(), "нет листа «Точки»"),
        ("a.xlsx", b"no", "не читается"),
        ("a.dxf", b"no", "не читается"),
        ("a.skp", b"no", "нужны одна таблица"),
    ):
        path = repo / name
        path.write_bytes(data)
        with pytest.raises(SectionFileError, match=says):
            section_return.receive(repo, [path], "Электрик")
    assert not [p for p in (repo / section_return.RETURNS).iterdir() if p.name.isdigit()]
