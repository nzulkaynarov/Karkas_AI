"""The rules of the table of sizes: a lowered door, a window above it, a room's floor level."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

ENGINE = (
    Path(__file__).resolve().parents[1]
    / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts/freecad"
)
WINDOW = {
    "привязка": "727", "ширина": "846", "высота": "395", "низ": "2135",
    "заполнение": "окно", "элемент": "EH_E1_Window_13",
}  # fmt: skip


@pytest.fixture
def table(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    monkeypatch.syspath_prepend(str(ENGINE))
    import plan_table

    yield plan_table
    for name in ("plan_table", "params"):
        sys.modules.pop(name, None)


def _problems(table: ModuleType, floor: str | None, **changes: str) -> list[str]:
    """The object's own table with the boiler room's door at -300 and a window above it."""
    records, _ = table.load("EH")
    for name in ("EH_E1_Wall_04_Opening_05", "EH_E1_Space_06"):
        records.pop(name, None)

    def put(name: str, field: str, value: str) -> None:
        records.setdefault(name, table.Record(name)).cells[field] = table.Cell(
            value, "решение", "проверка", ""
        )

    put("EH_E1_Wall_04_Opening_01", "низ", changes.pop("door", "-300"))
    for field, value in {**WINDOW, **changes}.items():
        put("EH_E1_Wall_04_Opening_05", field, value)
    if floor is not None:
        put("EH_E1_Space_06", "уровень пола", floor)
    return [str(p) for p in table.problems(records, "EH")]


def test_a_door_below_the_house_floor_needs_a_lower_floor_behind_it(table: ModuleType) -> None:
    assert _problems(table, "-400") == []
    assert any("ниже самого низкого пола" in p for p in _problems(table, None))
    assert any("ниже самого низкого пола" in p for p in _problems(table, "-200"))
    assert any("не число" in p for p in _problems(table, "низко"))


def test_a_window_stands_above_a_door_but_not_in_it(table: ModuleType) -> None:
    assert any("перекрываются" in p for p in _problems(table, "-400", низ="2000"))
    assert any("может быть только дверь" in p for p in _problems(table, "-400", низ="-100"))
