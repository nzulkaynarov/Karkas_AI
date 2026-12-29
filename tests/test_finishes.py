"""What the floors and the walls take, counted from the table of finishes and the plan."""

from __future__ import annotations

from typing import Any

from karkas_ai.services import finishes

TILE, OAK = "Керамогранит бежевый 600 × 600", "Кварцвиниловая плитка под дуб"
PAINT = "Штукатурка и краска внутри"


def _plan() -> dict[str, Any]:
    """Two rooms 4 × 3 m side by side, a door 1 × 2 m between them."""
    door = {"name": "D", "rect": [4000, 1000, 4100, 2000], "width": 1000, "sill": 0, "height": 2000}
    return {
        "ceiling": 2700,
        "walls": [{"axis": "y", "rect": [4000, 0, 4100, 3000], "openings": [door]}],
        "rooms": [
            {"number": n, "name": name, "area_m2": 12.0, "rect": [x, 0, x + 4000, 3000],
             "outline": [[x, 0], [x + 4000, 0], [x + 4000, 3000], [x, 3000]]}
            for n, name, x in ((1, "Спальня", 0), (2, "Ванная", 4100))
        ],
    }  # fmt: skip


def _taken(chosen: dict[str, tuple[str, str]]) -> dict[str, finishes.Taken]:
    rows = {k: {"Пол": a, "Стены": b, "Потолок": ""} for k, (a, b) in chosen.items()}
    return {t.name: t for t in finishes.materials(_plan(), rows)}


def test_floors_and_walls_take_their_materials() -> None:
    got = _taken({"Спальня": (OAK, PAINT), "Ванная": (TILE, TILE)})
    walls = 14 * 2.7 - 2  # both rooms alike
    assert got[OAK].qty == 13.2
    assert got[TILE].qty == round((12 + walls) * 1.1, 1)
    assert got["Плинтус напольный"].qty == 14  # 13 m without the door and a reserve
    assert got["Гидроизоляция обмазочная"].qty == 18.5  # the floor and half a metre a metre
    assert got["Краска для стен моющаяся, два слоя"].qty == 9


def test_a_finish_nobody_described_stays_in_the_list_without_a_price() -> None:
    got = _taken({"Спальня": ("Пробка", "")})
    assert (got["Пробка"].qty, got["Пробка"].price) == (12.0, None)
    assert finishes.materials(_plan(), {}) == []
