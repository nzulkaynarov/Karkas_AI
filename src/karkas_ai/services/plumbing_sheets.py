"""The plumber's sheets: the plan of fixtures, every wet room with its outlets, floor, sewer.

A3 landscape. Every number comes from ``services/plumbing.py``: changing a row of the table
and asking for the sheets again is the whole way to change them. A room's sheet gives every
outlet its distance from the room's corner and its height from the clean floor, as a fitter
lays the tape.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from karkas_ai.services import object_plan, plumbing
from karkas_ai.services.electrical_sheets import CSS as BASE_CSS
from karkas_ai.services.electrical_sheets import _e, _label, _spread, paper_scale
from karkas_ai.services.plumbing import Outlet, Plumbing
from karkas_ai.services.section_files import FLAT, OUTSIDE, Row

CSS = (
    BASE_CSS
    + """
.side { display: table; width: 100% }
.side > div { display: table-cell; vertical-align: top; padding-right: 6mm }
.side > div:last-child { padding-right: 0 }
.key { white-space: nowrap }
.small td, .small th { font-size: 7.5pt; padding: .6mm 1.2mm }
.key span { display: inline-block; width: 3mm; height: 3mm; border-radius: 50%;
  margin: 0 1mm 0 4mm; vertical-align: middle }
"""
)
RED, BLUE, BROWN, INK = "#b3261e", "#1f5fa8", "#7a4a1e", "#1b1a17"
WALL, GLASS = "#c9c6bf", "#7fa8c9"
COLOUR = {"hot": RED, "supply": RED, "cold": BLUE, "return": BLUE, "drain": BROWN}
KIND = {"drain": BROWN, "heater": RED, "radiator": RED, "manifold": RED}
SCALES = (20, 25, 40, 50)  # a room is drawn 1:N, the largest that fits
ROOM_MM = 190.0  # paper for a room's drawing without its ties
BAND, TEXT = 3.2, 2.5
_IN = {"север": (0, 1), "юг": (0, -1), "запад": (1, 0), "восток": (-1, 0)}  # on paper, y down
_SIDE = {"север": "северная", "юг": "южная", "запад": "западная", "восток": "восточная"}


def _what(o: Outlet) -> str:
    return str(plumbing.reference()["what"].get(o.what, o.what))


def _where(o: Outlet, whose: str = "дома") -> str:
    if o.side in FLAT:
        return f"{o.side}: {o.along} от западной стены, {o.across} от северной"
    corner = "северного" if o.side in ("запад", "восток") else "западного"
    if o.room == OUTSIDE:
        return f"фасад, {_SIDE[o.side][:-2]}ый: {o.along} от {corner} угла {whose}"
    return f"{_SIDE[o.side]} стена, {o.along} от {corner} угла"


def _house(plan: dict[str, Any], k: float, pad: float = 9.0) -> tuple[str, Any, float, float]:
    """The walls and openings of the house on paper; the way to put a point on it."""
    rects = [w["rect"] for w in plan["walls"]]
    x0, y1 = min(r[0] for r in rects), max(r[3] for r in rects)
    wide = (max(r[2] for r in rects) - x0) * k + 2 * pad
    high = (y1 - min(r[1] for r in rects)) * k + 2 * pad

    def at(x: float, y: float) -> tuple[float, float]:
        return (x - x0) * k + pad, (y1 - y) * k + pad

    out = []
    for body in plan.get("wall_section", []):
        d = ""
        for ring in [body["outer"], *body["holes"]]:
            d += "M" + "L".join("{:.2f} {:.2f}".format(*at(x, y)) for x, y in ring) + "Z"
        out.append(f'<path d="{d}" fill="{WALL}" fill-rule="evenodd"/>')
    for wall in plan["walls"]:
        for o in wall["openings"]:
            (ax, ay), (bx, by) = at(o["rect"][0], o["rect"][3]), at(o["rect"][2], o["rect"][1])
            fill = "#dbe9f4" if o["kind"] == "window" else "#ffffff"
            out.append(
                f'<rect x="{ax:.2f}" y="{ay:.2f}" width="{bx - ax:.2f}" height="{by - ay:.2f}" '
                f'fill="{fill}" stroke="{GLASS}" stroke-width=".2"/>'
            )
    for text, x, y in object_plan.captions(plan):
        cx, cy = at(x, y)
        out.append(_label(cx, cy - 4.0, text, 3.4, "#1b1a17", bold=True))
    return "".join(out), at, wide, high


def plan_scale(plan: dict[str, Any]) -> int:
    """The scale the whole house goes on its sheet in: 1:50 while it fits the paper."""
    return paper_scale(_house(plan, 0.02)[2])


def _svg(body: str, wide: float, high: float) -> str:
    """A drawing made 1:50; one wider than the paper is made smaller as a whole (`plan_scale`)."""
    small = 50 / paper_scale(wide)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{wide * small:.1f}mm" '
        f'height="{high * small:.1f}mm" '
        f'viewBox="0 0 {wide:.2f} {high:.2f}" font-family="DejaVu Sans">{body}</svg>'
    )


def _mark(p: Plumbing, row: Row, at: Any, k: float) -> str:
    """A fixture on the plan of the house: a dot or a bar of its length, and its number."""
    colour = KIND.get(str(p.item(row).get("kind")), BLUE)
    x, y = at(row.x, row.y)
    dx, dy = (0, 0) if row.place in FLAT else _IN[row.place]
    if row.room == OUTSIDE:
        dx, dy = -dx, -dy
    half = row.length * k / 2
    if half and row.place not in FLAT:
        ax, ay = (half, 0) if dy else (0, half)
        sx, sy = x + dx * 1.2, y + dy * 1.2
        sign = (
            f'<path d="M{sx - ax:.2f} {sy - ay:.2f}L{sx + ax:.2f} {sy + ay:.2f}" '
            f'stroke="{colour}" stroke-width="1.4"/>'
        )
    else:
        sign = f'<circle cx="{x + dx * 1.4:.2f}" cy="{y + dy * 1.4:.2f}" r="1.3" fill="{colour}"/>'
    lx, ly = (x, y - 3.4) if row.place in FLAT else (x + dx * 5.2, y + dy * 5.2 + 0.9)
    return sign + _label(lx, ly, str(row.number), 2.6, colour, bold=True)


def _plan(p: Plumbing, shown: list[Row], names: dict[str, str] | None = None) -> str:
    """The whole house 1:50 with the fixtures given; `names` writes a line under a room's name."""
    k = 0.02
    walls, at, wide, high = _house(p.plan, k)
    out = [walls]
    for room in p.plan["rooms"]:
        x, y = at(*room["label"])
        more = (names or {}).get(str(room["name"]), "")
        if names is not None and more:
            (ax, ay), (bx, by) = at(room["rect"][0], room["rect"][3]), at(*room["rect"][2:0:-1])
            out.append(
                f'<rect x="{ax:.2f}" y="{ay:.2f}" width="{bx - ax:.2f}" height="{by - ay:.2f}" '
                'fill="#f6dcd9" opacity=".55"/>'
            )
        out.append(_label(x, y, str(room["name"]), 2.6, "#55524b"))
        out.append(_label(x, y + 3.6, more, 2.6, RED, bold=True))
    out += [_mark(p, row, at, k) for row in shown]
    return _svg("".join(out), wide, high)


def _edges(plan: dict[str, Any], room: dict[str, Any]) -> list[tuple[str, float, float, str]]:
    """The openings in the room's walls: side, from and to along the wall's measure, kind."""
    x0, y0, x1, y1 = room["rect"]
    out = []
    for wall in plan["walls"]:
        for o in wall["openings"]:
            ox0, oy0, ox1, oy1 = o["rect"]
            if ox1 > x0 and ox0 < x1:
                if abs(oy0 - y1) < 5:
                    out.append(("север", ox0 - x0, ox1 - x0, o["kind"]))
                if abs(oy1 - y0) < 5:
                    out.append(("юг", ox0 - x0, ox1 - x0, o["kind"]))
            if oy1 > y0 and oy0 < y1:
                if abs(ox1 - x0) < 5:
                    out.append(("запад", y1 - oy1, y1 - oy0, o["kind"]))
                if abs(ox0 - x1) < 5:
                    out.append(("восток", y1 - oy1, y1 - oy0, o["kind"]))
    return out


def _tie(o: Outlet) -> str:
    return f"{o.label} {o.along} h{o.height}"


def _room(plan: dict[str, Any], room: dict[str, Any], ends: list[Outlet]) -> tuple[str, int]:
    """One room with every outlet's distance from the corner at its wall; the scale it took."""
    x0, y0, x1, y1 = room["rect"]
    scale = next((n for n in SCALES if max(x1 - x0, y1 - y0) / n <= ROOM_MM), SCALES[-1])
    k = 1 / scale
    w, h = (x1 - x0) * k, (y1 - y0) * k
    m = {}
    for side in _IN:
        longest = max((len(_tie(o)) for o in ends if o.side == side), default=0)
        m[side] = BAND + 6 + 0.62 * TEXT * longest
    wide, high = w + m["запад"] + m["восток"], h + m["север"] + m["юг"]
    out = [
        f'<g transform="translate({m["запад"]:.2f} {m["север"]:.2f})">'
        f'<path d="M{-BAND} {-BAND}H{w + BAND:.2f}V{h + BAND:.2f}H{-BAND}ZM0 0V{h:.2f}H{w:.2f}V0Z" '
        f'fill="{WALL}"/>'
    ]
    for side, a0, a1, kind in _edges(plan, room):
        span = (x1 - x0) if side in ("север", "юг") else (y1 - y0)
        a, size = max(a0, 0) * k, (min(a1, span) - max(a0, 0)) * k
        box = {
            "север": (a, -BAND, size, BAND), "юг": (a, h, size, BAND),
            "запад": (-BAND, a, BAND, size), "восток": (w, a, BAND, size),
        }[side]  # fmt: skip
        fill = "#dbe9f4" if kind == "window" else "#ffffff"
        out.append(
            '<rect x="{:.2f}" y="{:.2f}" width="{:.2f}" height="{:.2f}" '.format(*box)
            + f'fill="{fill}" stroke="{GLASS}" stroke-width=".2"/>'
        )
    for ax, ay, arrow in (  # the corner every wall is measured from
        (0, -BAND - 1.2, "M0 0H6l-1.5-1M6 0l-1.5 1"),
        (0, h + BAND + 1.2, "M0 0H6l-1.5-1M6 0l-1.5 1"),
        (-BAND - 1.2, 0, "M0 0V6l-1-1.5M0 6l1-1.5"),
        (w + BAND + 1.2, 0, "M0 0V6l-1-1.5M0 6l1-1.5"),
    ):
        out.append(
            f'<path transform="translate({ax:.2f} {ay:.2f})" d="{arrow}" stroke="#9a5b00" '
            'stroke-width=".3" fill="none"/>'
        )
    for side, (ix, iy) in _IN.items():
        mine = sorted((o for o in ends if o.side == side), key=lambda o: (o.along, o.height))
        places = _spread([o.along * k for o in mine], 3.4)
        across = side in ("север", "юг")
        for o, put in zip(mine, places, strict=True):
            a = o.along * k
            x, y = {"север": (a, 0.0), "юг": (a, h), "запад": (0.0, a), "восток": (w, a)}[side]
            colour = COLOUR.get(o.what, INK)
            out.append(f'<circle cx="{x + ix:.2f}" cy="{y + iy:.2f}" r="1" fill="{colour}"/>')
            near, far = BAND + 1.4, BAND + 4.2
            line = (
                f"M{x:.2f} {y:.2f}v{-iy * near:.2f}L{put:.2f} {y - iy * far:.2f}"
                if across
                else f"M{x:.2f} {y:.2f}h{-ix * near:.2f}L{x - ix * far:.2f} {put:.2f}"
            )
            out.append(f'<path d="{line}" stroke="#6b675e" stroke-width=".18" fill="none"/>')
            text = (
                f'<tspan font-weight="bold" fill="{colour}">{o.label}</tspan>'
                f'<tspan dx="1.2" font-weight="bold">{o.along}</tspan>'
                f'<tspan dx="1.2" fill="#55524b">h{o.height}</tspan>'
            )
            if across:
                end = "start" if side == "север" else "end"
                at = f"translate({put + 0.9:.2f} {y - iy * (far + 0.6):.2f}) rotate(-90)"
            else:
                end = "end" if side == "запад" else "start"
                at = f"translate({x - ix * (far + 0.6):.2f} {put + 0.9:.2f})"
            out.append(
                f'<text transform="{at}" font-size="{TEXT}" text-anchor="{end}">{text}</text>'
            )
    for o in (o for o in ends if o.side in FLAT):
        x, y = o.along * k, o.across * k
        colour = COLOUR.get(o.what, INK)
        out.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="1.6" fill="none" stroke="{colour}" '
            'stroke-width=".5"/>'
        )
        out.append(_label(x, y - 3, o.label, TEXT, colour, bold=True))
        out.append(_label(x, y + 5, f"→{o.along} ↓{o.across}", 2.3, INK))
    return _svg("".join(out) + "</g>", wide, high), scale


def _table(head: list[str], rows: list[list[object]], numbers: set[int] | None = None) -> str:
    right = numbers or set()
    cells = "".join(f"<th>{_e(h)}</th>" for h in head)
    body = "".join(
        "<tr>"
        + "".join(
            f'<td class="n">{_e(c)}</td>' if i in right else f"<td>{_e(c)}</td>"
            for i, c in enumerate(row)
        )
        + "</tr>"
        for row in rows
    )
    return f"<table><tr>{cells}</tr>{body}</table>"


def _ends_table(p: Plumbing, ends: list[Outlet], with_room: bool) -> str:
    by_number = {r.number: r for r in p.rows}
    rows = [
        [
            o.label,
            *([o.room] if with_room else []),
            p.name(by_number[o.number]),
            _what(o),
            _where(o, p.whose),
            o.height,
            o.d,
            ", ".join(x for x in (o.note, by_number[o.number].note) if x),
        ]
        for o in ends
    ]
    head = ["Вывод", *(["Помещение"] if with_room else []), "Прибор", "Что"]
    shift = 1 if with_room else 0
    return _table([*head, "Где", "Высота, мм", "Ø, мм", "Примечание"], rows, {4 + shift, 5 + shift})


def _n(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def sheets_html(p: Plumbing, title: str, version: str | int | None) -> str:
    made = datetime.now().strftime("%d.%m.%Y %H:%M")
    foot = (
        f"{title} · по таблице приборов и "
        f"{(p.said.get('words') or {}).get('measured', 'обмеру дома')}"
        + (f", версия {version}" if version else "")
        + f" · {made}"
    )
    count = 0

    def sheet(name: str, body: str, sub: str = "") -> str:
        nonlocal count
        count += 1
        return (
            '<section><div class="draft">ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА</div>'
            f'<h1>ВК-{count}. {_e(name)}</h1><p class="sub">{_e(foot)}{_e(sub)}</p>{body}</section>'
        )

    ends = plumbing.outlets(p)
    key = (
        '<p class="key">'
        f'<span style="background:{BLUE}"></span>вода, холодная и обратка'
        f'<span style="background:{RED}"></span>горячая, подача, отопление'
        f'<span style="background:{BROWN}"></span>канализация</p>'
    )
    fixtures = _table(
        ["№", "Помещение", "Прибор", "Примечание"],
        [
            [r.number, r.room, p.name(r) + (f" {r.length} мм" if r.length else ""), r.note]
            for r in p.rows
        ],
        {0},
    )
    body = [
        sheet(
            f"План приборов, 1:{plan_scale(p.plan)}",
            f'<div class="side"><div>{_plan(p, list(p.rows))}{key}</div>'
            f'<div class="small">{fixtures}</div></div>',
            " · север вверху; номер прибора тот же, что в таблице и на чертеже DXF; "
            "места и модели приборов — черновик, пока их не назвал владелец",
        )
    ]
    for room in sorted(p.plan["rooms"], key=lambda r: int(r["number"])):
        mine = [o for o in ends if o.room == room["name"]]
        if not mine:
            continue
        drawing, scale = _room(p.plan, room, mine)
        floor = float(room.get("floor") or 0)
        its_floor = (
            f" · высоты — от пола этого помещения: он {'ниже' if floor < 0 else 'выше'} "
            f"пола {p.whose} на {abs(floor):g} мм"
            if floor
            else ""
        )
        body.append(
            sheet(
                f"Помещение {room['number']}. {room['name']}: выводы от угла, 1:{scale}",
                f'<div class="side"><div>{drawing}{key}</div>'
                f"<div>{_ends_table(p, mine, with_room=False)}</div></div>",
                " · север вверху; у стены: вывод, расстояние от угла по стрелке, h — высота от "
                "чистого пола; на полу: → от западной стены, ↓ от северной; всё в мм" + its_floor,
            )
        )
    outside = [o for o in ends if o.room == OUTSIDE]
    entries = [r for r in p.rows if r.room == OUTSIDE and not p.item(r).get("outlets")]
    if outside or entries:
        rows: list[list[object]] = [
            [
                f"№ {r.number}",
                p.name(r),
                _where(
                    Outlet(r.number, "", "", r.room, r.place, r.along, 0, r.height, 0, r.x, r.y),
                    p.whose,
                ),
                r.note,
            ]
            for r in entries
        ]
        body.append(
            sheet(
                "Снаружи: вводы, выпуски, краны",
                _table(["№", "Что", "Где", "Примечание"], rows)
                + (_ends_table(p, outside, with_room=False) if outside else ""),
                f" · расстояния по фасаду — от угла {p.whose}",
            )
        )
    laid = plumbing.loops(p)
    if laid:
        names: dict[str, list[str]] = {}
        for loop in laid:
            names.setdefault(loop.room, []).append(loop.name)
        rule = plumbing.reference()["rules"]["floor_heating"]
        table = _table(
            ["Выход", "Помещение", "Площадь, м²", "Шаг, мм", "Труба, м", "Мощность, Вт", "л/мин"],
            [
                [x.name, x.room, _n(x.area_m2), x.pitch_mm, _n(x.length_m), x.power_w]
                + [_n(x.flow_l_min)]
                for x in laid
            ],
            {2, 3, 4, 5, 6},
        )
        total = sum(x.length_m for x in laid)
        body.append(
            sheet(
                f"Тёплый пол: коллектор и контуры, 1:{plan_scale(p.plan)}",
                '<div class="side"><div>'
                + _plan(p, p.of("ufh_manifold"), {k: ", ".join(v) for k, v in names.items()})
                + f"</div><div>{table}<p>Всего трубы {_n(round(total))} м, выходов коллектора "
                f"{len(laid)}. Вода {rule['supply_c']}/{rule['return_c']} °C. Длина контура "
                "— петля в комнате и путь до коллектора и обратно.</p></div></div>",
                " · выходы коллектора по порядку слева направо; контур не длиннее "
                f"{rule['loop_max_m']} м",
            )
        )
    warm = plumbing.heat(p)
    drains = plumbing.sewer(p)
    slopes = plumbing.reference()["rules"]["slope_mm_per_m"]
    parts = []
    if drains:
        parts.append(
            "<h2>Канализация</h2>"
            + _table(
                [
                    "От вывода",
                    "До",
                    "Ø, мм",
                    "Длина, м",
                    "Падение, мм",
                    f"Всего до выхода из {p.whose}, мм",
                ],
                [[d.start, d.end, d.d, _n(d.length_m), d.fall_mm, d.total_fall_mm] for d in drains],
                {2, 3, 4, 5},
            )  # fmt: skip
            + "<p>Уклон: "
            + ", ".join(f"Ø{d} — {v} мм на метр" for d, v in slopes.items())
            + ". Каждый прибор подключён к ближайшей уже проложенной трубе.</p>"
        )
    parts.append(
        "<h2>Тепло по помещениям</h2>"
        + _table(
            ["Помещение", "Потери, Вт", "Тёплый пол, Вт", "Радиаторы, Вт", "Не хватает, Вт"],
            [[h.room, h.loss_w, h.floor_w, h.radiators_w, h.short_w or "—"] for h in warm],
            {1, 2, 3, 4},
        )
        + "<p>Потери взяты по площади: "
        f"{plumbing.reference()['rules']['heat_loss_w_per_m2']} Вт на м². Это допущение до расчёта "
        "по стенам и окнам.</p>"
    )
    body.append(sheet("Канализация и тепло", '<div class="cols">' + "".join(parts) + "</div>"))
    notes = plumbing.remarks(p)
    body.append(
        sheet(
            "Материалы и что проверить",
            '<div class="side"><div>'
            + _table(
                ["Наименование", "Ед.", "Кол-во"],
                [[name, unit, _n(n)] for name, unit, n in plumbing.materials(p)],
                {2},
            )
            + "</div><div><h2>Проверить</h2><ul>"
            + "".join(f"<li>{_e(x)}</li>" for x in notes)
            + "</ul><p>Длины труб — путь вдоль стен с подъёмом к выводу и запасом; "
            "это количество для закупки, а не трасса.</p></div></div>",
        )
    )
    return f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>{"".join(body)}'


def sheets_pdf(p: Plumbing, title: str, version: str | int | None = None) -> bytes:
    from weasyprint import HTML

    return bytes(HTML(string=sheets_html(p, title, version)).write_pdf())
