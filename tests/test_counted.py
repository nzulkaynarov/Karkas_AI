"""A section kept as data: a record and a table make it, with no code written for it."""

from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import ezdxf
import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from karkas_ai.services import (
    ai_tools,
    ceilings,
    clashes,
    counted,
    release,
    section_cost,
    section_files,
    section_return,
    sections,
    start,
)
from karkas_ai.services.auth import Principal
from karkas_ai.services.ceilings import Ceiling
from karkas_ai.services.section_files import CEILING, OUTSIDE, Row
from tests.test_section_return import HOUSE, NEXT, ROOM, repo  # noqa: F401

TABLE = "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/tt_points.csv"
RECORD: dict[str, Any] = {
    "key": "air",
    "name": "Воздух",
    "code": "ТТ",
    "table": TABLE,
    "prices": "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/tt_prices.json",
    "layers": [["ТТ_Каналы", 1]],
    "signs": {
        "Узел": {"layer": "ТТ_Каналы", "shape": [["rect", -100, 0, 100, 80]]},
        "Решётка": {"layer": "ТТ_Каналы", "shape": [["circle", 0, 0, 60], ["line", 0, 0, 0, 60]]},
    },
    "devices": {
        "unit": {"name": "Приточная установка", "sign": "Узел"},
        "grille": {
            "name": "Решётка потолочная",
            "sign": "Решётка",
            "needs_line": True,
            "takes": [{"name": "Решётка Ø125", "each": 1}],
        },
        "outlet": {"name": "Вывод в стене", "sign": "Решётка", "cables": 2},
    },
    "lines": {
        "supply": {"name": "Приток", "cable": "Воздуховод Ø125", "from": "unit", "max_m": 6},
        "wall": {"name": "Через стену", "cable": "Гильза", "from": "unit", "route": "straight"},
    },
    "packs": {"Гильза": {"name": "Гильза, отрезок 2 м", "metres": 2}},
    "purchase": [{"name": "Пульт", "unit": "шт", "quantity": 1, "price": 40}],
    "notes": ["Расход считает инженер."],
}
ROWS = [
    Row(1, ROOM, "unit", "запад", 1000, 0, 2200, x=0, y=2400),
    Row(2, ROOM, "grille", CEILING, 2000, 1500, 0, "supply", x=2000, y=1900),
    Row(3, NEXT, "grille", CEILING, 2000, 1500, 0, "supply", x=6100, y=1900, note="у окна"),
    Row(4, ROOM, "outlet", "запад", 1400, 0, 2000, "wall", x=0, y=2000),
]


@pytest.fixture
def data(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:  # noqa: F811
    """The house of the section tests with one more section, kept as a record of data."""
    code = tmp_path / "code"
    (code / counted.PARTS).mkdir(parents=True)
    (code / counted.PARTS / "air.json").write_text(json.dumps(RECORD), encoding="utf-8")
    monkeypatch.setattr(sections, "_ROOT", code)
    (repo / TABLE).parent.mkdir(parents=True, exist_ok=True)
    (repo / TABLE).write_text(section_files.rows_csv(ROWS), encoding="utf-8")
    (repo / RECORD["prices"]).write_text(
        json.dumps({"Воздуховод Ø125": 4, "Решётка Ø125": 10, "Гильза, отрезок 2 м": 3}), "utf-8"
    )
    return repo


def _air() -> sections.Section:
    part = sections.by_key("air")
    assert isinstance(part, sections.Section)
    return part


def test_a_record_makes_a_section_every_list_names(data: Path) -> None:
    assert [p.key for p in sections.parts(data)] == ["electrics", "water", "air", "ceilings"]
    assert [s.key for s in sections.ALL] == ["electrics", "water", "air"]
    assert sections.PARTS[2].name == "Воздух"
    assert _air().files == ("ТТ_точки.xlsx", "ТТ_план.dxf", "ТТ_листы.pdf")
    assert sections.refused() == []


def test_lengths_follow_the_line_s_way(data: Path) -> None:
    c = counted.of_table(HOUSE, ROWS, RECORD)
    runs = {run.number: run for run in counted.runs(c)}
    # under the ceiling: up from the unit (2700 - 2200), 2000 + 500 along the axes, +15 %
    assert runs[2].metres == 4
    assert runs[3].metres == 9  # 500 + 6100 + 500 → 7.1 m, with the reserve 8.2
    assert runs[4].metres == 2  # straight: 400 along the wall + 200 of height, two of them
    assert 1 not in runs  # a line starts at the unit: it takes no length
    assert {line["key"]: line["metres"] for line in counted.lines(c)} == {"supply": 13, "wall": 2}
    assert ("Воздуховод Ø125", "м", 13.0) in counted.materials(c)
    assert ("Гильза, отрезок 2 м", "шт", 1.0) in counted.materials(c)
    assert ("Решётка Ø125", "шт", 2.0) in counted.materials(c)
    notes = counted.remarks(c)
    assert any("№ 3" in n and "больше 6 м" in n for n in notes)
    assert notes[-1] == "Расход считает инженер."


def test_what_the_table_cannot_hold_is_said(data: Path) -> None:
    with pytest.raises(counted.CountedError, match="нет прибора «fan»"):
        counted.of_table(HOUSE, [Row(9, ROOM, "fan", "запад", 100, x=0, y=3300)], RECORD)
    with pytest.raises(counted.CountedError, match="нет линии «power»"):
        counted.of_table(HOUSE, [Row(9, ROOM, "grille", CEILING, 100, 100, 0, "power")], RECORD)
    no_unit = counted.of_table(HOUSE, ROWS[1:], RECORD)
    assert counted.runs(no_unit) == []
    assert any("нет прибора «Приточная установка»" in n for n in counted.remarks(no_unit))


def test_the_files_go_out_and_a_return_comes_back(data: Path) -> None:
    air = _air()
    section_return.issue(data, air)
    out = data / section_return.OUT
    book = load_workbook(out / "ТТ_точки.xlsx")
    assert book["Точки"].max_row == 1 + len(ROWS)
    doc = ezdxf.readfile(out / "ТТ_план.dxf")
    names = {e.dxf.name for e in doc.modelspace().query("INSERT")}
    assert "ТТ_003 Решётка потолочная - Гостиная-столовая" in names
    assert "ТТ_Каналы" in {layer.dxf.name for layer in doc.layers}
    text = "".join(
        p.extract_text() for p in PdfReader(io.BytesIO((out / "ТТ_листы.pdf").read_bytes())).pages
    )
    assert "ТТ-1" in text and "Воздуховод Ø125" in text and "Расход считает инженер" in text

    sheet = book["Точки"]
    head = [c.value for c in sheet[1]]
    row = next(r for r in sheet.iter_rows(min_row=2) if r[0].value == 3)
    row[head.index("Вдоль стены, мм")].value = 1000
    back = data / "back.xlsx"
    book.save(back)
    record = section_return.receive(data, [back], "Инженер", air)
    assert record["section"] == "air"
    says = json.dumps(record, ensure_ascii=False)
    assert "2000 → 1000" in says
    assert "Воздуховод Ø125" in says  # what the edit does to the quantities

    def rebuild(before: Any) -> dict[str, Any]:
        before()
        return {"packages_rebuilt": []}

    section_return.apply(data, record["number"], "ГИП", rebuild)
    now = {r.number: r for r in section_files.parse_csv((data / TABLE).read_text("utf-8"))}
    assert now[3].along == 1000 and now[3].x == 5100


def test_the_purchase_takes_the_record_s_own_rows(data: Path) -> None:
    lines = {line.name: line for line in section_cost.lines(data, _air(), HOUSE, ROWS)}
    assert lines["Воздуховод Ø125"].total == 52.0
    assert lines["Пульт"].total == 40.0
    assert lines["Решётка Ø125"].quantity == 2


def test_a_record_that_does_not_read_is_left_out_and_named(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = sections._ROOT / counted.PARTS
    (folder / "bad.json").write_text(json.dumps({**RECORD, "key": "electrics"}), "utf-8")
    (folder / "worse.json").write_text("{", "utf-8")
    twin = {**RECORD, "key": "twin", "devices": {"x": {"name": "Икс", "sign": "Нет"}}}
    (folder / "twin.json").write_text(json.dumps(twin), "utf-8")
    assert [s.key for s in sections.kept()] == ["air"]
    why = " ".join(sections.refused())
    assert "ключ «electrics» уже занято" in why
    assert "worse.json" in why
    assert "знак «Нет», такого нет в signs" in why


def test_the_ai_gip_reads_it_and_the_release_keeps_it(data: Path) -> None:
    section_return.issue(data, _air())
    cfg: Any = SimpleNamespace(repo_root=data)
    ctx = ai_tools.Ctx(cfg, Principal("ГИП", "gip"))
    assert "Раздел air — «Воздух»: 4 точки" in ai_tools.overview(ctx)
    lines = ai_tools.call(ctx, "data", {"what": "lines", "section": "air"})
    assert "Приток; Воздуховод Ø125; 2; 13" in lines
    assert "Расход считает инженер" in ai_tools.call(
        ctx, "data", {"what": "rules", "section": "air"}
    )
    assert "Пульт" in ai_tools.call(ctx, "data", {"what": "materials", "section": "air"})
    own = start.own(data, Principal("ГИП", "gip"))
    assert "air" in {part["key"] for part in own}
    kept = {path.name for _, path in release.contents(data)}
    assert {"tt_points.csv", "ТТ_точки.xlsx", "ТТ_листы.pdf"} <= kept


def test_its_points_meet_the_house_and_the_ceilings(data: Path) -> None:
    assert clashes.find(data) == []
    (data / ceilings.TABLE).parent.mkdir(parents=True, exist_ok=True)
    (data / ceilings.TABLE).write_text(
        ceilings.rows_csv([Ceiling(ROOM, "gkl", 2100)]), encoding="utf-8"
    )
    found = [c.text for c in clashes.find(data)]
    assert any(
        "Воздух, № 1 Приточная установка" in t and "выше лица потолка 2100" in t for t in found
    )
    in_window = section_files.rows_csv(
        [*ROWS, Row(5, ROOM, "outlet", "юг", 1500, 0, 1200, x=1500, y=400)]
    )
    new = clashes.added(data, Path(TABLE), in_window)
    assert len(new) == 1 and "Воздух, № 5 Вывод в стене" in new[0] and "проём" in new[0]


def test_an_outside_point_is_seated_on_the_face(data: Path) -> None:
    row = section_return.seat(HOUSE, Row(1, OUTSIDE, "unit", "восток", 1000))
    assert (row.x, row.y) == (8100, 2400)


def test_the_records_in_work_read_and_their_tables_hold_what_they_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = Path(__file__).resolve().parents[1]  # noqa: F811
    monkeypatch.setattr(sections, "_ROOT", repo)
    assert sections.refused() == []
    for section in sections.kept():
        record = section.data or {}
        rows = counted.parse(repo, record)
        assert rows, f"{section.key}: the table is empty"
        assert {r.key for r in rows} <= set(record["devices"])
        assert {r.line for r in rows if r.line} <= set(record["lines"])
        assert len({r.number for r in rows}) == len(rows)
        prices = json.loads((repo / section.prices).read_text("utf-8"))
        named = {t["name"] for d in record["devices"].values() for t in d.get("takes", [])}
        named |= {p["name"] for p in (record.get("packs") or {}).values()}
        assert named - set(prices) <= {line["cable"] for line in record["lines"].values()}
