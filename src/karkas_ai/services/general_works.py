"""The builder's work on a house that stands: what is ahead and what is already built.

The contractor's package «Общестрой» is counted from here. A work is a row of the table
`general_works.csv` with its state: «впереди», «не сказано» (nobody said whether it is done:
it stays in the estimate until somebody does) or «построено» (named for reference, never
counted). A quantity the table leaves to the model is a word of `COUNTED`. The ceilings are
not rows of the table: their materials come from the ceilings' own table
(`services/ceilings.py`), those of the floors and walls from the table of finishes
(`services/finishes.py`), so a change there changes the list by itself. Windows and doors are
the fabrication package's and are not repeated here.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.services import base_plan, ceilings, finishes

TABLE = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/general_works.csv")
#: Assumed prices of the ceilings' materials, by the name the ceilings' count gives them.
PRICES = Path("02_WORK_IN_PROGRESS/D01_Architecture_Layout/pt_prices.json")
COLUMNS = ("позиция", "работа", "ед", "количество", "цена", "состояние", "примечание")
AHEAD, UNSAID, BUILT = "впереди", "не сказано", "построено"
STATES = (AHEAD, UNSAID, BUILT)


class GeneralWorksError(ValueError):
    """The table of the builder's work cannot be read; the message says what to put right."""


@dataclass(frozen=True)
class Work:
    code: str
    name: str
    unit: str
    qty: float
    price: float  # USD a unit, an assumption until a supplier names it
    state: str
    note: str

    @property
    def money(self) -> float:
        return round(self.qty * self.price, 2)


def _plasterboard_m2(plan: dict[str, Any]) -> float:
    """The plasterboard partitions of the plan, floor to slab, without their doors."""
    height = float(plan.get("ceiling") or 2700)
    area = 0.0
    for wall in plan["walls"]:
        if "ГКЛ" not in str(wall.get("kind", "")):
            continue
        x0, y0, x1, y1 = wall["rect"]
        area += max(x1 - x0, y1 - y0) * height
        area -= sum(float(o["width"]) * float(o["height"]) for o in wall["openings"])
    return round(area / 1e6, 1)


def _floor_m2(plan: dict[str, Any]) -> float:
    return round(sum(float(r["area_m2"]) for r in plan["rooms"]), 1)


#: What the column «количество» may name instead of a number.
COUNTED: dict[str, Callable[[dict[str, Any]], float]] = {
    "перегородки ГКЛ": _plasterboard_m2,
    "пол в чистоте": _floor_m2,
}


def _number(text: str, what: str, code: str) -> float:
    try:
        return float(text.replace(",", ".").replace(" ", ""))
    except ValueError:
        raise GeneralWorksError(f"{code}: {what} «{text}» не число.") from None


def parse_csv(text: str, plan: dict[str, Any]) -> list[Work]:
    """The rows of the table, a quantity the table leaves to the model counted from the plan."""
    table = [r for r in csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";") if any(r)]
    if not table or tuple(c.strip().lower() for c in table[0]) != COLUMNS:
        raise GeneralWorksError("Первая строка таблицы работ: " + ";".join(COLUMNS) + ".")
    out: list[Work] = []
    for cells in table[1:]:
        code, name, unit, qty, price, state, note = (
            c.strip() for c in [*cells, *[""] * len(COLUMNS)][: len(COLUMNS)]
        )
        if not (code and name):
            raise GeneralWorksError("В строке таблицы работ нет позиции или названия.")
        if state not in STATES:
            raise GeneralWorksError(f"{code}: состояние «{state}»; бывает " + ", ".join(STATES))
        if any(w.code == code for w in out):
            raise GeneralWorksError(f"{code}: позиция повторяется.")
        counted = COUNTED.get(qty)
        out.append(
            Work(
                code=code,
                name=name,
                unit=unit,
                qty=counted(plan) if counted else _number(qty, "количество", code),
                price=_number(price or "0", "цена", code),
                state=state,
                note=note,
            )
        )
    return out


def _prices(repo_root: Path) -> dict[str, float]:
    path = repo_root / PRICES
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: float(v) for k, v in data.items() if not k.startswith("$")}


def ceiling_works(repo_root: Path) -> list[Work]:
    """The materials of the ceilings as their table counts them, each a line of work ahead."""
    if not (repo_root / ceilings.TABLE).is_file():
        return []
    prices = _prices(repo_root)
    return [
        Work(
            code=f"ПТ-{n:02d}",
            name=name,
            unit=unit,
            qty=float(qty),
            price=prices.get(name, 0.0),
            state=AHEAD,
            note="Таблица потолков. "
            + ("Цена — допущение" if name in prices else "Цену называет поставщик"),
        )
        for n, (name, unit, qty) in enumerate(ceilings.materials(ceilings.load(repo_root)), 1)
    ]


def finish_works(repo_root: Path) -> list[Work]:
    """The materials of the floors and walls as the table of finishes takes them."""
    chosen = finishes.read(repo_root)
    if not any(r["Пол"] or r["Стены"] for r in chosen.values()):
        return []
    return [
        Work(
            code=f"ОТ-{n:02d}",
            name=m.name,
            unit=m.unit,
            qty=m.qty,
            price=m.price or 0.0,
            state=AHEAD,
            note=". ".join(
                x
                for x in (
                    m.note,
                    "Таблица отделки",
                    "Цену называет поставщик" if m.price is None else "Цена — допущение",
                )
                if x
            ),
        )
        for n, m in enumerate(finishes.materials(base_plan.load(repo_root), chosen), 1)
    ]


def load(repo_root: Path) -> list[Work]:
    """Every work of the builder: the ceilings and the finishes, then the table of works."""
    path = repo_root / TABLE
    rows = (
        parse_csv(path.read_text(encoding="utf-8"), base_plan.load(repo_root))
        if path.is_file()
        else []
    )
    return [*ceiling_works(repo_root), *finish_works(repo_root), *rows]


def counted(works: list[Work]) -> list[Work]:
    """What goes into the estimate: the work ahead and the work nobody said is done."""
    return [w for w in works if w.state != BUILT]


def built(works: list[Work]) -> list[Work]:
    return [w for w in works if w.state == BUILT]
