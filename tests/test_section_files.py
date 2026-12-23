"""A section's files by the package standard: the table of points and its drawing."""

from __future__ import annotations

import io

import ezdxf
import pytest
from openpyxl import load_workbook

from karkas_ai.services import section_files as sf

CATALOG = {
    "socket_2": {"name": "Розетка, мест 2", "kind": "socket"},
    "switch_1": {"name": "Выключатель, клавиш 1", "kind": "switch"},
    "spot": {"name": "Светильник точечный встраиваемый", "kind": "light"},
    "track": {"name": "Трек магнитный встраиваемый", "kind": "light"},
    "cable_outlet": {"name": "Вывод кабеля", "kind": "outlet"},
    "sofa": {"name": "Диван", "kind": "furniture"},
}
LINES = {
    "living": "Розетки: гостиная, холл",
    "light": "Свет: зал, кухня, холл",
    "low": "Слабые токи",
}
PLAN = {
    "walls": [
        {
            "name": "W1",
            "axis": "x",
            "rect": [0, 0, 4000, 400],
            "openings": [{"name": "O1", "kind": "window", "rect": [1000, 0, 2200, 400]}],
        }
    ],
    "wall_section": [
        {"outer": [[0, 0], [1000, 0], [1000, 400], [0, 400]], "holes": []},
        {"outer": [[2200, 0], [4000, 0], [4000, 400], [2200, 400]], "holes": []},
    ],
    "rooms": [{"name": "Кухня", "label": [2000, 2000], "area_m2": 13.32}],
}
ROWS = [
    sf.Row(1, "Кухня", "socket_2", "юг", along=500, height=300, line="living", x=500, y=400),
    sf.Row(2, "Кухня", "switch_1", "запад", along=900, height=900, line="light", x=0, y=2500),
    sf.Row(3, "Кухня", "spot", sf.CEILING, along=2000, across=1500, line="light", x=2000, y=2100),
    sf.Row(
        4, "Кухня", "track", sf.CEILING, along=2000, across=800, line="light", control="треки",
        length=2400, turn=90, x=2000, y=2800,
    ),
    sf.Row(5, "Кухня", "cable_outlet", "юг", along=600, height=1400, line="low", x=600, y=400,
           note="Видеодомофон: монитор"),
]  # fmt: skip


def test_the_table_reads_back_as_it_was_written() -> None:
    text = sf.rows_csv(ROWS)
    assert text.splitlines()[0] == ";".join(column for column, _ in sf.COLUMNS)
    assert sf.parse_csv(text) == ROWS
    # a table saved from a spreadsheet: a byte-order mark, decimal commas, empty cells
    again = "\ufeff" + text.replace(";300;", ";300,0;").replace(";0;0;", ";;;", 1)
    assert sf.parse_csv(again) == ROWS


@pytest.mark.parametrize(
    ("spoil", "says"),
    [
        (lambda t: t.replace("номер;", "№;", 1), "Первая строка"),
        (lambda t: t.replace("\n2;", "\n1;", 1), "номер 1 уже стоит в строке 2"),
        (lambda t: t.replace(";запад;900;", ";запад;девять;", 1), "нужно число в миллиметрах"),
        (lambda t: t.replace(";запад;", ";слева;", 1), "«где»: «слева»"),
        (lambda t: t.replace("\n3;", "\n;", 1), "у точки нет номера"),
    ],
)
def test_a_table_that_cannot_be_read_says_what_is_wrong(spoil, says: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(sf.SectionFileError, match=says):
        sf.parse_csv(spoil(sf.rows_csv(ROWS)))


def _through_a_file(doc: ezdxf.document.Drawing) -> ezdxf.document.Drawing:
    return ezdxf.read(io.StringIO(sf.dxf_text(doc)))


def test_every_point_is_a_block_named_by_its_number_on_its_layer() -> None:
    doc = _through_a_file(sf.section_dxf(PLAN, ROWS, CATALOG))
    assert doc.units == ezdxf.units.MM
    refs = {r.dxf.name: r for r in doc.modelspace().query("INSERT")}
    assert sorted(refs) == ["ЭО_001", "ЭО_002", "ЭО_003", "ЭО_004", "ЭО_005"]
    assert refs["ЭО_001"].dxf.layer == "ЭО_Розетки"
    assert refs["ЭО_002"].dxf.layer == "ЭО_Выключатели"
    assert refs["ЭО_003"].dxf.layer == "ЭО_Свет"
    assert refs["ЭО_005"].dxf.layer == "ЭО_Слаботочка"  # by its line, whatever the device
    assert (refs["ЭО_002"].dxf.insert.x, refs["ЭО_002"].dxf.insert.y) == (0, 2500)
    # inside: the shared sign turned into the room, and the number as outlines (no text at all)
    inside = doc.blocks.get("ЭО_002")
    sign = inside.query("INSERT").first
    assert sign.dxf.name == "ЭО_Выключатель"
    assert sign.dxf.rotation == -90  # from the west wall towards the east
    assert len(inside.query("LWPOLYLINE")) >= 1
    assert not doc.modelspace().query("TEXT MTEXT") and not inside.query("TEXT MTEXT ATTDEF")
    # a track is a line of its own length, north to south
    line = max(
        doc.blocks.get("ЭО_004").query("LINE"), key=lambda e: e.dxf.start.distance(e.dxf.end)
    )
    assert (line.dxf.start.y, line.dxf.end.y) == (-1200, 1200)
    # the base under it: the walls cut at the opening, the opening, the room's name
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert {"АР_Стены", "АР_Проёмы", "АР_Помещения"} <= layers


def test_a_returned_drawing_tells_moved_repeated_and_added_points() -> None:
    doc = sf.section_dxf(PLAN, ROWS, CATALOG)
    msp = doc.modelspace()
    assert sf.read_dxf(doc).points == {r.number: (r.x, r.y) for r in ROWS}
    moved = next(r for r in msp.query("INSERT") if r.dxf.name == "ЭО_001")
    moved.dxf.insert = (750, 400)
    msp.add_blockref("ЭО_003", (3000, 2100))  # somebody copied point 3
    msp.add_blockref("ЭО_Розетка", (3500, 400))  # and stood a bare sign: a new point
    drawn = sf.read_dxf(_through_a_file(doc))
    assert drawn.points[1] == (750, 400)
    assert 3 not in drawn.points and drawn.repeated == {3: [(2000, 2100), (3000, 2100)]}
    assert drawn.added == [("ЭО_Розетка", 3500, 400)]


def test_the_table_for_a_person_names_things_and_offers_lists() -> None:
    wb = load_workbook(io.BytesIO(sf.points_xlsx(ROWS, CATALOG, LINES, base_version="v95")))
    assert wb.sheetnames == ["Точки", "Каталог", "Линии", "Как заполнять"]
    ws = wb["Точки"]
    assert [c.value for c in ws[2]][:4] == [1, "Кухня", "Розетка, мест 2", "юг"]
    assert ws["H2"].value == "Розетки: гостиная, холл"
    # only what the section places is offered: a sofa is not an electrical device
    offered = [row[0].value for row in wb["Каталог"].iter_rows(min_row=2)]
    assert "Диван" not in offered and "Вывод кабеля" in offered
    lists = {str(v.sqref)[0] for v in ws.data_validations.dataValidation}
    assert lists == {"C", "D", "H"}
    assert any("v95" in str(row[0].value) for row in wb["Как заполнять"].iter_rows())
