"""Ceilings from their table by rooms: levels, niches, lights of electrics, the files, a return."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from karkas_ai.services import ceilings, section_files, section_return, sections
from karkas_ai.services.base_plan import PLAN
from karkas_ai.services.ceilings import Ceiling
from karkas_ai.services.section_files import CEILING, Row
from tests.test_section_return import HOUSE, NEXT, ROOM

LIGHTS = [
    Row(1, ROOM, "spot", CEILING, 1000, 1000, x=1000, y=2400),
    Row(2, ROOM, "led_strip", CEILING, 2000, 2950, length=3000, x=2000, y=450),
    Row(3, NEXT, "track", CEILING, 2000, 1500, length=2000, x=6100, y=1900),
    Row(4, ROOM, "socket_1", "юг", 500, height=300, x=500, y=400),
]
ROWS = [
    Ceiling(ROOM, "gkl", 2600, ("юг",), 150, hatches=((3000, 500),)),
    Ceiling(NEXT, "gkl", 2600),
]


def _count(rows: list[Ceiling] = ROWS, lights: list[Row] = LIGHTS) -> ceilings.Ceilings:
    return ceilings.of_table(HOUSE, rows, lights)


def test_the_lights_are_the_ceiling_points_of_electrics() -> None:
    c = _count()
    assert [p.number for p in c.lights] == [1, 2, 3]  # the socket is on a wall
    assert [p.number for p in c.of(ROOM)] == [1, 2]
    assert (ceilings.slab(c, ROWS[0]), ceilings.drop(c, ROWS[0])) == (2700, 100)


def test_the_face_is_the_room_without_its_curtain_niche() -> None:
    c = _count()
    assert ceilings.cornice_m(c, ROWS[0]) == 4.0  # the south wall of a 4 × 3 m room
    assert ceilings.area_m2(c, ROWS[0]) == pytest.approx(12.0 - 4.0 * 0.15)
    assert ceilings.area_m2(c, ROWS[1]) == 12.0


def test_materials_follow_the_table_and_the_lights() -> None:
    got = {name: n for name, _, n in ceilings.materials(_count())}
    assert got["Лист гипсокартонный 12,5 мм"] == round((11.4 + 12.0) * 1.05, 1)
    assert got["Ниша карниза: короб из листа"] == 4.0
    assert got["Люк ревизионный под окраску"] == 1
    assert got["Закладная под магнитный трек, ставится вместе с каркасом"] == 2.0
    # the strip lies in the curtain niche: it needs none of its own
    assert "Ниша ленты: профиль и короб из листа" not in got


def test_a_ceiling_too_close_to_the_slab_is_named() -> None:
    low = [Ceiling(ROOM, "gkl", 2650), ROWS[1]]
    said = ceilings.remarks(_count(low))
    assert (
        f"{ROOM}, № 1 Светильник точечный встраиваемый: над потолком 50 мм, прибору нужно 70"
        in said
    )
    # a ceiling that is the slab takes no recessed light either
    bare = ceilings.remarks(_count([Ceiling(ROOM, "slab"), ROWS[1]]))
    assert any("над потолком 0 мм" in x for x in bare)


def test_a_light_in_the_niche_and_a_hatch_on_a_light_are_named() -> None:
    lights = [*LIGHTS, Row(5, ROOM, "spot", CEILING, 3000, 2950, x=3000, y=450)]
    rows = [Ceiling(ROOM, "gkl", 2600, ("юг",), 150, hatches=((1100, 1100), (5000, 500))), ROWS[1]]
    said = ceilings.remarks(_count(rows, lights))
    assert f"{ROOM}, № 5 Светильник точечный встраиваемый: попадает в нишу карниза" in said
    assert f"{ROOM}, люк 1: попадает на светильник № 1" in said
    assert f"{ROOM}, люк 2: место 5000×500 вне помещения" in said
    assert not any("№ 2" in x for x in said)  # the strip belongs in the niche
    # a track is long: a grille at its end sits on it too
    ends = [ROWS[0], Ceiling(NEXT, "gkl", 2600, grilles=((2900, 1500),))]
    assert f"{NEXT}, решётка 1: попадает на светильник № 3" in ceilings.remarks(_count(ends))


def test_a_room_without_a_row_and_a_wrong_row_are_named() -> None:
    assert f"{NEXT}: в таблице потолков нет строки" in ceilings.remarks(_count(ROWS[:1]))
    with pytest.raises(ceilings.CeilingError, match="нет помещения «Чердак»"):
        _count([Ceiling("Чердак", "gkl", 2600)])
    with pytest.raises(ceilings.CeilingError, match="нет типа «зеркало»"):
        _count([Ceiling(ROOM, "зеркало", 2600)])
    with pytest.raises(ceilings.CeilingError, match="двумя числами"):
        ceilings.parse_csv(";".join(ceilings.COLUMNS) + f"\n{ROOM};gkl;2600;;0;у окна;;\n")


def test_the_table_reads_back_as_it_was_written() -> None:
    assert ceilings.parse_csv(ceilings.rows_csv(ROWS)) == ROWS
    assert ceilings.read_table("ПТ_потолки.xlsx", ceilings.table_xlsx(ROWS)) == ROWS


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for path, text in (
        (PLAN, json.dumps(HOUSE)),
        (sections.ELECTRICS.table, section_files.rows_csv(LIGHTS)),
        (ceilings.TABLE, ceilings.rows_csv(ROWS)),
    ):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    ceilings.issue(tmp_path)
    return tmp_path


def _pdf(repo: Path) -> str:
    pages = PdfReader(repo / ceilings.OUT / "ПТ_листы.pdf").pages
    return "".join(page.extract_text() for page in pages)


def test_every_room_gets_a_sheet_with_its_level_and_lights(repo: Path) -> None:
    text = _pdf(repo)
    assert "ПТ-1. План потолков" in text and f"ПТ-2. {ROOM}: потолок" in text
    assert f"ПТ-3. {NEXT}: потолок" in text and "ПТ-4. Материалы и что проверить" in text
    assert "ниже плиты на 100 мм" in text and "→1000 ↓1000" in text
    assert "Люк Л1: 3000 от западной стены, 500 от северной" in text


def _back(repo: Path, edit: Callable[[Any], None]) -> Path:
    book = load_workbook(io.BytesIO((repo / ceilings.OUT / "ПТ_потолки.xlsx").read_bytes()))
    edit(book["Потолки"])
    path = repo / "back.xlsx"
    book.save(path)
    return path


def test_a_returned_table_is_compared_and_written_in(repo: Path) -> None:
    def edit(sheet: Any) -> None:
        sheet["C2"] = 2550  # the kitchen 50 mm lower
        sheet["B3"] = "Натяжной"
        sheet["G3"] = "2000x1500"

    record = section_return.receive(repo, [_back(repo, edit)], "Дизайнер", sections.CEILINGS)
    says = record["difference"]
    assert record["section"] == "ceilings"
    assert says["changed"] == [
        f"{ROOM}: отметка 2600 → 2550",
        f"{NEXT}: тип Гипсокартон на каркасе, под окраску → Натяжной; решётки нет → 2000×1500",
    ]
    assert "Полотно натяжного потолка: 0 → 12 м²" in says["effect"]
    assert f"Проверить: {NEXT}, решётка 1: попадает на светильник № 3" in says["effect"]
    assert [r["number"] for r in section_return.listing(repo, sections.CEILINGS)] == [1]
    assert section_return.listing(repo, sections.ELECTRICS) == []

    def rebuild(before: Callable[[], object]) -> dict[str, Any]:
        before()
        return {"packages_rebuilt": []}

    section_return.apply(repo, 1, "ГИП", rebuild)
    rows = ceilings.parse_csv((repo / ceilings.TABLE).read_text("utf-8"))
    assert (rows[0].level, rows[1].kind, rows[1].grilles) == (2550, "stretch", ((2000, 1500),))
    assert "ниже плиты на 150 мм" in _pdf(repo)


def test_a_room_left_out_of_the_returned_table_stays(repo: Path) -> None:
    def edit(sheet: Any) -> None:
        sheet["C2"] = 2500
        sheet.delete_rows(3)

    text, says = ceilings.compare_files(repo, [_back(repo, edit)])
    assert says["look"] == [f"{NEXT}: в возвращённой таблице строки нет, прежняя остаётся"]
    assert [r.room for r in ceilings.parse_csv(text)] == [ROOM, NEXT]


def test_a_light_moved_in_electrics_moves_on_the_ceiling_sheets(repo: Path) -> None:
    moved = [Row(1, ROOM, "spot", CEILING, 1500, 1200, x=1500, y=2200), *LIGHTS[1:]]
    (repo / sections.ELECTRICS.table).write_text(section_files.rows_csv(moved), encoding="utf-8")
    section_return.issue(repo, sections.ELECTRICS)
    assert "→1500 ↓1200" in _pdf(repo)
