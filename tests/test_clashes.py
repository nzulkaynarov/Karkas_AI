"""The parts of the package laid over one another: where they meet, what an edit brings."""

from __future__ import annotations

import json
from pathlib import Path

from karkas_ai.services import ceilings, clashes, section_files, section_return, sections
from karkas_ai.services.base_plan import PLAN
from karkas_ai.services.ceilings import Ceiling
from karkas_ai.services.section_files import Row
from tests.test_section_return import HOUSE, NEXT, ROOM

WIRES = [
    Row(1, ROOM, "socket_1", "юг", 3050, height=500, x=3050, y=400),  # at the sink's drain
    Row(2, ROOM, "socket_2", "юг", 3700, height=1100, x=3700, y=400),  # 400 mm off the sink
    Row(3, ROOM, "socket_wet_1", "юг", 3650, height=1100, x=3650, y=400),  # splash-proof
    Row(4, NEXT, "socket_2", "юг", 2100, height=300, x=6200, y=400),  # behind the radiator
    Row(5, NEXT, "socket_2", "юг", 3500, height=300, x=7600, y=400),  # clear of it
    Row(6, ROOM, "cable_outlet", "запад", 500, height=2650, x=0, y=2900),  # above the ceiling
    Row(7, ROOM, "switch_1", "юг", 1500, height=1000, x=1500, y=400),  # in the window
]
WATER = [
    Row(1, ROOM, "sink", "юг", 3000, x=3000, y=400),
    Row(2, NEXT, "radiator", "юг", 2000, length=1000, x=6100, y=400),
]
CEIL = [Ceiling(ROOM, "gkl", 2600), Ceiling(NEXT, "gkl", 2200)]


def _texts() -> list[str]:
    return [c.text for c in clashes.of(HOUSE, WIRES, WATER, CEIL)]


def test_a_socket_at_a_pipe_beside_water_or_behind_a_radiator_is_named() -> None:
    said = _texts()
    assert (
        "№ 1 Розетка, мест 1 и вывод 1в (Раковина), Кухня: на одном месте стены, "
        "50 мм друг от друга"
    ) in said
    assert (
        "№ 2 Розетка, мест 2, Кухня: 400 мм от прибора «Раковина» (№ 1); "
        "ближе 600 мм ставят с защитой от брызг"
    ) in said
    assert not any(x.startswith("№ 3 ") for x in said)  # the splash-proof one may stand there
    assert (
        "№ 4 Розетка, мест 2, Гостиная-столовая: закрыт прибором «Радиатор стальной панельный, "
        "подключение снизу» (№ 2)"
    ) in said
    assert not any(x.startswith("№ 5 ") for x in said)


def test_no_socket_stands_at_the_shower_even_a_splash_proof_one() -> None:
    trap = [Row(1, ROOM, "shower_trap", "пол", 1000, across=1000, x=1000, y=1000)]
    wires = [
        Row(1, ROOM, "socket_wet_1", "запад", 900, height=1000, x=0, y=1500),  # 550 off, 50 off
        Row(2, ROOM, "socket_wet_1", "юг", 3000, height=1000, x=3000, y=400),
        Row(3, ROOM, "cable_outlet", "запад", 900, height=2400, x=0, y=1500),  # the fan
        Row(4, NEXT, "socket_wet_1", "запад", 900, height=1000, x=0, y=1500),
    ]
    said = [c.text for c in clashes.of(HOUSE, wires, trap, []) if "от душа" in c.text]
    assert said == [
        "№ 1 Розетка влагозащищённая, мест 1, Кухня: 552 мм от душа (№ 1); "
        "розетки и выключатели ставят не ближе 600 мм"
    ]


def test_the_house_and_the_ceiling_are_laid_over_the_points() -> None:
    said = _texts()
    assert "Электрика, № 7 Выключатель, клавиш 1, Кухня: попадает в проём window" in said
    assert "Электрика, № 6 Вывод кабеля, Кухня: высота 2650 — выше лица потолка 2600" in said
    # the window of the south wall ends at 2300; it belongs to the kitchen alone
    assert said.count(f"{ROOM}: верх проёма window на 2300, лицо потолка на 2600") == 0
    low = clashes.of(HOUSE, [], [], [Ceiling(ROOM, "gkl", 2200)])
    assert [c.text for c in low] == [f"{ROOM}: верх проёма window на 2300, лицо потолка на 2200"]
    assert low[0].parts == ("Потолки", "Дом")


def _repo(root: Path) -> Path:
    for path, text in (
        (Path(PLAN), json.dumps(HOUSE)),
        (sections.ELECTRICS.table, section_files.rows_csv(WIRES[4:5])),
        (sections.WATER.table, section_files.rows_csv(WATER)),
        (ceilings.TABLE, ceilings.rows_csv([Ceiling(ROOM, "gkl", 2600)])),
    ):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


def test_an_edit_of_one_part_is_checked_against_the_others(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    assert clashes.find(repo) == []
    # the plumber moves the radiator onto the socket the electrician has set
    moved = [WATER[0], Row(2, NEXT, "radiator", "юг", 3400, length=1000, x=7500, y=400)]
    back = repo / "ВК_точки.csv"
    back.write_text(section_files.rows_csv(moved), encoding="utf-8")
    says = section_return.receive(repo, [back], "Сантехник", sections.WATER)["difference"]
    assert says["clashes"] == [
        "№ 5 Розетка, мест 2, Гостиная-столовая: закрыт прибором «Радиатор стальной панельный, "
        "подключение снизу» (№ 2)"
    ]
    # and a ceiling lowered under the top of the window is named the same way
    lower = repo / "ПТ_потолки.csv"
    lower.write_text(ceilings.rows_csv([Ceiling(ROOM, "gkl", 2250)]), encoding="utf-8")
    says = section_return.receive(repo, [lower], "Дизайнер", sections.CEILINGS)["difference"]
    assert says["clashes"] == [f"{ROOM}: верх проёма window на 2300, лицо потолка на 2250"]


def test_a_standing_clash_is_not_repeated_with_every_edit(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    table = repo / sections.ELECTRICS.table
    table.write_text(section_files.rows_csv(WIRES[3:5]), encoding="utf-8")
    assert len(clashes.find(repo)) == 1
    assert clashes.added(repo, sections.ELECTRICS.table, table.read_text("utf-8")) == []
