"""The sheets of a section kept as data: the plan with its points, the points by rooms,
the lines with every point's own length, the materials and what to check.

Drawn from the same count as the tables (`services/counted.py`); the letters before a
sheet's number are the section's own.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from karkas_ai.services import counted
from karkas_ai.services.counted import Counted
from karkas_ai.services.electrical_sheets import _e, _label
from karkas_ai.services.plumbing_sheets import _IN, _SIDE, CSS, _house, _n, _svg, _table
from karkas_ai.services.section_files import FLAT, OUTSIDE, Row

#: A line's colour on the plan, by its place in the record.
COLOURS = ("#1f5fa8", "#b3261e", "#2e7d32", "#7a4a1e", "#6a3d9a", "#00838f", "#ad5a00")
INK = "#1b1a17"


def _colours(c: Counted) -> dict[str, str]:
    return {key: COLOURS[n % len(COLOURS)] for n, key in enumerate(c.spec["lines"])}


def _where(row: Row, whose: str = "дома") -> str:
    if row.place in FLAT:
        return f"{row.place}: {row.along} от западной стены, {row.across} от северной"
    corner = "северного" if row.place in ("запад", "восток") else "западного"
    if row.room == OUTSIDE:
        return f"фасад, {_SIDE[row.place][:-2]}ый: {row.along} от {corner} угла {whose}"
    return f"{_SIDE[row.place]} стена, {row.along} от {corner} угла"


def _mark(row: Row, at: Any, colour: str, box: bool) -> str:
    """A point on the plan of the house: a dot (a box is a square) and its number."""
    x, y = at(row.x, row.y)
    dx, dy = (0, 0) if row.place in FLAT else _IN[row.place]
    if row.room == OUTSIDE:
        dx, dy = -dx, -dy
    cx, cy = x + dx * 1.4, y + dy * 1.4
    sign = (
        f'<rect x="{cx - 1.5:.2f}" y="{cy - 1.5:.2f}" width="3" height="3" fill="{colour}"/>'
        if box
        else f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="1.3" fill="{colour}"/>'
    )
    lx, ly = (x, y - 3.4) if row.place in FLAT else (x + dx * 5.2, y + dy * 5.2 + 0.9)
    return sign + _label(lx, ly, str(row.number), 2.6, colour, bold=True)


def _plan(c: Counted) -> str:
    """The whole house 1:50 with every point, coloured by its line."""
    walls, at, wide, high = _house(c.plan, 0.02)
    out = [walls]
    for room in c.plan["rooms"]:
        x, y = at(*room["label"])
        out.append(_label(x, y, str(room["name"]), 2.6, "#55524b"))
    colours, boxes = _colours(c), counted.starts(c)
    out += [_mark(r, at, colours.get(r.line, INK), r.number in boxes) for r in c.rows]
    return _svg("".join(out), wide, high)


def sheets_html(c: Counted, title: str, version: str | int | None = None) -> str:
    made = datetime.now().strftime("%d.%m.%Y %H:%M")
    code, name = str(c.spec["code"]), str(c.spec["name"])
    whose = str((c.spec.get("words") or {}).get("whose", "дома"))
    foot = f"{name} · {title} · по таблице точек" + (f", версия {version}" if version else "")
    foot += f" · {made}"
    count = 0

    def sheet(head: str, body: str) -> str:
        nonlocal count
        count += 1
        return (
            '<section><div class="draft">ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА</div>'
            f'<h1>{_e(code)}-{count}. {_e(head)}</h1><p class="sub">{_e(foot)}</p>{body}</section>'
        )

    colours = _colours(c)
    used = counted.lines(c)
    key = '<p class="key">' + "".join(
        f'<span style="background:{colours[line["key"]]}"></span>{_e(line["name"])}'
        for line in used
    )
    key += "</p>" if used else "точки без линии</p>"
    length = {run.number: run.metres for run in counted.runs(c)}
    names = {k: str(v["name"]) for k, v in c.spec["lines"].items()}
    rooms: dict[str, list[Row]] = {}
    for row in c.rows:
        rooms.setdefault(row.room, []).append(row)
    points = "".join(
        f"<h2>{_e(room)}</h2>"
        + _table(
            ["№", "Прибор", "Где", "Высота", "Линия", "Длина, м", "Примечание"],
            [
                [
                    r.number,
                    c.item(r)["name"],
                    _where(r, whose),
                    r.height or "",
                    names.get(r.line, ""),
                    length.get(r.number, ""),
                    r.note,
                ]
                for r in rows
            ],
            {0, 3, 5},
        )
        for room, rows in rooms.items()
    )
    by_line = _table(
        ["Линия", "Материал", "Точек", "Всего, м"],
        [[line["name"], line["cable"], len(line["points"]), line["metres"]] for line in used],
        {2, 3},
    )
    notes = counted.remarks(c)
    body = [
        sheet("План: точки раздела", _plan(c) + key),
        sheet(
            "Точки по помещениям",
            f'<div class="small">{points}</div>'
            f"<p>{_e(c.spec.get('height_note') or 'Размеры в миллиметрах.')}</p>",
        ),
        sheet(
            "Линии, материалы и что проверить",
            '<div class="side"><div><h2>Линии</h2>'
            + by_line
            + "<h2>Материалы</h2>"
            + _table(
                ["Наименование", "Ед.", "Кол-во"],
                [[n, unit, _n(q)] for n, unit, q in counted.materials(c)],
                {2},
            )
            + "</div><div><h2>Проверить</h2><ul>"
            + ("".join(f"<li>{_e(x)}</li>" for x in notes) or "<li>Замечаний расчёта нет.</li>")
            + "</ul><p>Длина линии — путь от её начала вдоль осей дома до точки, с подъёмом и "
            "запасом. Это количество для закупки, а не трасса.</p></div></div>",
        ),
    ]
    return f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>{"".join(body)}'


def sheets_pdf(c: Counted, title: str, version: str | int | None = None) -> bytes:
    from weasyprint import HTML

    return bytes(HTML(string=sheets_html(c, title, version)).write_pdf())
