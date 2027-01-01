"""What a section's table costs to buy, and what an edit of it does to that sum.

The lines are counted by the same code as the lists people get: the house's electrics by
the purchase with its lots (`electrical.purchase`), any other table by its materials and
the section's own price table by name. Prices are assumptions kept as data; a material
nobody priced is listed and counted as nothing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.services import counted, electrical, object_purchase
from karkas_ai.services.section_files import Row
from karkas_ai.services.sections import ELECTRICS, Section


@dataclass(frozen=True)
class Line:
    name: str
    unit: str
    quantity: float
    price: float | None  # nobody named a price
    lot: str = ""  # when it is bought, if the section's rules say
    later: bool = False  # named and never summed

    @property
    def total(self) -> float:
        return 0.0 if self.later else round(self.quantity * (self.price or 0), 2)


def _prices(repo_root: Path, section: Section) -> dict[str, Any]:
    path = repo_root / section.prices
    return dict(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else {}


def lines(repo_root: Path, section: Section, plan: dict[str, Any], rows: list[Row]) -> list[Line]:
    """Everything the table asks to buy, priced."""
    prices = _prices(repo_root, section)
    if section.key == ELECTRICS.key:
        eo = electrical.of_table(plan, rows, said=section.said())
        return [
            Line(b.name, b.unit, b.quantity, b.price, b.lot, b.later)
            for b in electrical.purchase(eo, prices)
        ]
    out = [
        Line(name, unit, n, object_purchase.price_of(prices, name))
        for name, unit, n in section.materials(plan, rows)
        if n
    ]
    if section.data is not None:
        # the rows a table cannot count: the record's, or the object's own instead of them
        more = counted.spec_of(section.data, section.said()).get("purchase") or []
    else:
        # an object's own rules name them, for a building of the plot and for a house alike
        more = section.said().get("purchase", [])
    for row in more:
        price = row.get("price")
        out.append(
            Line(
                str(row["name"]),
                str(row.get("unit", "шт")),
                float(row.get("quantity", 1)),
                None if price is None else float(price),
            )
        )
    return out


def total(found: list[Line]) -> float:
    return round(sum(line.total for line in found), 2)


def _usd(value: float, signed: bool = True) -> str:
    text = f"{value:+,.2f}" if signed else f"{value:,.2f}"
    return text.replace(",", " ").replace(".", ",") + " USD"


def _n(value: float, signed: bool = False) -> str:
    return (f"{value:+g}" if signed else f"{value:g}").replace(".", ",")


def difference(
    repo_root: Path, section: Section, plan: dict[str, Any], was: list[Row], now: list[Row]
) -> list[str]:
    """What the edit does to the sum of the section's purchase, line by line, then in all."""
    a = {(x.name, x.lot): x for x in lines(repo_root, section, plan, was)}
    b = {(x.name, x.lot): x for x in lines(repo_root, section, plan, now)}
    out, unpriced = [], []
    for key in sorted({*a, *b}):
        old, new = a.get(key), b.get(key)
        one = new or old
        assert one is not None
        n = (new.quantity if new else 0) - (old.quantity if old else 0)
        if not n:
            continue
        if one.price is None:
            unpriced.append(one.name)
            continue
        money = (new.total if new else 0) - (old.total if old else 0)
        when = f" ({one.lot})" if one.lot else ""
        out.append(
            f"{one.name}{when}: {_n(n, True)} {one.unit} по {_n(one.price)} = {_usd(money)}"
            + (" — отложено, в сумму не входит" if one.later else "")
        )
    delta = round(total(list(b.values())) - total(list(a.values())), 2)
    if not out and not unpriced:
        return ["Закупка раздела не меняется."]
    out.append(
        f"Итого закупка раздела: {_usd(delta)} (материалы по оценочным ценам, без работы; "
        f"было {_usd(total(list(a.values())), False)}, станет "
        f"{_usd(total(list(b.values())), False)})"
    )
    if unpriced:
        out.append("Без цены, в сумму не вошло: " + ", ".join(sorted(set(unpriced))))
    return out


__all__ = ["Line", "difference", "lines", "total"]
