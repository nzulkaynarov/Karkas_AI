"""The electrician's sheets: plans, every room with its ties, the panel, the points, materials.

A3 landscape, the plans 1:50. Every number comes from ``services/electrical.py``: changing a
row of the table of points and asking for the sheets again is the whole way to change them.
A room's sheet gives the distance of every point from one corner, as a fitter lays the tape:
no chain of sizes, no error that adds up. The light is drawn
by its keys: a letter beside a lamp is the key of its room that turns it on.
"""

from __future__ import annotations

import html
import math
from datetime import datetime

from karkas_ai.services import electrical, object_library
from karkas_ai.services.electrical import CEILING, OUTSIDE, Electrics, House, Point

SCALE = 20.0  # mm on paper per metre: 1:50
PAPER = 398.0  # the width a whole plan may take on its sheet, mm
SCALES = (50, 75, 100, 150, 200)


def paper_scale(wide: float) -> int:
    """The scale a plan `wide` mm across at 1:50 goes on its sheet in: 1:50 while it fits.

    A house of several storeys is drawn with its storeys side by side and is wider than the
    paper; the drawing is then made smaller as a whole, and its title says in which scale.
    """
    return next((n for n in SCALES if wide * 50 / n <= PAPER), SCALES[-1])


def _wide(house: House) -> float:
    xs = [v for w in house.walls for v in (w["start"][0], w["end"][0])]
    return (max(xs) - min(xs) + 2 * PAD_X) * SCALE if xs else 0.0


PAD = 1.0  # m of paper above and below the house: room for the points of the facades
PAD_X = 1.6  # and at its sides
ROWS = 33  # lines of the points table on one sheet
INK, WARN = "#1b1a17", "#9a5b00"
WALL, GLASS = "#c9c6bf", "#7fa8c9"

CSS = """
@page { size: A3 landscape; margin: 10mm }
body { font: 9pt "DejaVu Sans", sans-serif; color: #1b1a17; margin: 0 }
section { page-break-after: always; position: relative }
section:last-child { page-break-after: auto }
h1 { font-size: 14pt; margin: 0 0 1mm }
.sub { color: #55524b; margin: 0 0 3mm }
table { border-collapse: collapse; width: 100% }
td, th { border: .2mm solid #b8b4ab; padding: 1mm 1.6mm; text-align: left; vertical-align: top }
th { background: #f0eee9 }
.n { text-align: right; white-space: nowrap }
.draft { position: absolute; right: 0; top: 0; color: #b3261e; border: .4mm solid #b3261e;
  padding: 1mm 3mm; font-weight: bold }
.warn { color: #9a5b00 }
.legend { margin-top: 2mm }
ul { margin: 0 0 3mm; padding-left: 5mm }
table + h1, p + h1, ul + h1 { margin-top: 4mm }
.legend svg { vertical-align: middle; margin: 0 1mm 0 4mm }
h2 { font-size: 10.5pt; margin: 3mm 0 1mm }
.cols { column-count: 2; column-gap: 10mm }
.pts td:nth-child(2), .pts td:nth-child(3), .pts th { white-space: nowrap }
.two, .two td { border: 0; text-align: center }
.cols h2 { break-after: avoid }
.cols ul { break-inside: avoid }
"""


def _e(text: object) -> str:
    return html.escape(str(text))


def _symbol(kind: str, count: int, colour: str = INK, key: str = "", side: str = "") -> str:
    """The device's sign, drawn as if its wall were above it (the room is below)."""
    s = f'stroke="{colour}" stroke-width=".35" fill="none"'
    cross = f'<path d="M-.9-.9L.9 .9M-.9 .9L.9-.9" {s}/>'
    if key == "track":
        return _run(7, key, colour)
    if key.startswith("led_strip"):
        return _run(7, key, colour)
    if kind == "light" and side not in {CEILING, ""}:  # on a wall
        return f'<path d="M-1.9 0a1.9 1.9 0 0 0 3.8 0Z" {s} style="fill:#fff"/>'
    if kind == "light" and key.startswith("spot"):
        return f'<circle r="1.4" {s} style="fill:#fff"/>{cross}'
    if kind == "light" and key == "pendant":
        return f'<circle r="2.8" {s} style="fill:#fff"/><circle r=".9" fill="{colour}"/>'
    if kind == "light":
        return f'<circle r="2.4" {s}/><path d="M-1.7-1.7L1.7 1.7M-1.7 1.7L1.7-1.7" {s}/>'
    if kind == "sensor":
        dot = f'<circle r=".5" fill="{colour}"/>'
        return f'<rect x="-1.3" y="-1.3" width="2.6" height="2.6" {s}/>{dot}'
    if kind == "panel":
        return f'<rect x="-3.8" y="0" width="7.6" height="2.4" fill="{colour}"/>'
    if kind == "cabinet":
        return f'<rect x="-3.8" y="0" width="7.6" height="2.4" {s}/>'
    if kind == "outlet" and side == CEILING:
        return f'<path d="M0-1.8L1.8 0L0 1.8L-1.8 0Z" {s}/>'
    if kind == "outlet":
        return f'<path d="M0 0V2.2" {s}/><path d="M-1.4 2.2H1.4L0 4.4Z" fill="{colour}"/>'
    if kind == "switch":
        keys = "".join(f'<path d="M{1.4 + i * 0.9} 4.6l1.2 1" {s}/>' for i in range(count))
        return f'<circle cy="1.4" r="1" {s}/><path d="M.6 2.1L2.9 5" {s}/>{keys}'
    fill = colour if kind == "socket_wet" else "none"
    out = f'<path d="M0 0V1" {s}/><path d="M-2 3a2 2 0 0 1 4 0Z" {s} style="fill:{fill}"/>'
    return out


def _run(length: float, key: str, colour: str = INK) -> str:
    """A track or a strip of this length on paper, drawn along x about its middle."""
    half = length / 2
    if key == "track":
        dots = "".join(
            f'<circle cx="{-half + (i + 0.5) * length / n:.2f}" r=".75" fill="{colour}"/>'
            for n in [max(1, round(length / 10))]
            for i in range(n)
        )
        return f'<path d="M{-half:.2f} 0H{half:.2f}" stroke="{colour}" stroke-width=".7"/>{dots}'
    return (
        f'<path d="M{-half:.2f} 0H{half:.2f}" stroke="{colour}" stroke-width=".55" '
        'stroke-dasharray="1.7 .9"/>'
    )


_PHASES = {1: "одна фаза", 3: "три фазы"}
_TURN = {"север": 0, "восток": 90, "юг": 180, "запад": 270, CEILING: 0}
_ACROSS = {"север": "юг", "юг": "север", "запад": "восток", "восток": "запад", CEILING: CEILING}
_LETTERS = "абвгдежзик"


def _count(p: Point) -> int:
    params = object_library.library().get(p.key, {}).get("params", {})
    return int(params.get("gangs", params.get("keys", 1)))


def _label(x: float, y: float, text: str, size: float, colour: str, bold: bool = False) -> str:
    """A text on a white halo: drawn twice, as the PDF maker does not know `paint-order`."""
    at = f'x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="middle"'
    at += ' font-weight="bold"' if bold else ""
    halo = f'<text {at} fill="#fff" stroke="#fff" stroke-width=".9">{_e(text)}</text>'
    return f'{halo}<text {at} fill="{colour}">{_e(text)}</text>' if text else ""


def _plan(house: House, shown: list[Point], tags: dict[str, str]) -> str:
    xs = [v for w in house.walls for v in (w["start"][0], w["end"][0])]
    zs = [v for w in house.walls for v in (w["start"][1], w["end"][1])]
    x0, z0 = min(xs) - PAD_X, min(zs) - PAD
    width, height = (max(xs) + PAD_X - x0) * SCALE, (max(zs) + PAD - z0) * SCALE

    def at(x: float, z: float) -> tuple[float, float]:
        return (x - x0) * SCALE, (z - z0) * SCALE

    fit = 50 / paper_scale(width)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width * fit:.1f}mm" '
        f'height="{height * fit:.1f}mm" '
        f'viewBox="0 0 {width:.2f} {height:.2f}" font-family="DejaVu Sans">'
    ]
    for text, x, y in house.captions:
        cx, cy = at(x, y)
        out.append(_label(cx, cy - 4.0, text, 3.4, "#1b1a17", bold=True))
    for w in house.walls:
        (ax, ay), (bx, by) = at(*w["start"]), at(*w["end"])
        t = float(w.get("thickness") or 0.1) * SCALE
        out.append(
            f'<line x1="{ax:.2f}" y1="{ay:.2f}" x2="{bx:.2f}" y2="{by:.2f}" stroke="{WALL}" '
            f'stroke-width="{t:.2f}" stroke-linecap="square"/>'
        )
    for w in house.walls:
        (sx, sz), (ex, ez) = w["start"], w["end"]
        length = math.dist((sx, sz), (ex, ez)) or 1.0
        # a door last: a small window may stand above it in the same place
        for o in sorted(house.openings(w["id"]), key=lambda o: o["type"] == "door"):
            a, b = ((o["position"][0] + k * o["width"] / 2) / length for k in (-1, 1))
            (ax, ay), (bx, by) = (at(sx + (ex - sx) * v, sz + (ez - sz) * v) for v in (a, b))
            t = float(w.get("thickness") or 0.1) * SCALE + 0.2
            colour = "#ffffff" if o["type"] == "door" else "#eaf2f8"
            out.append(
                f'<line x1="{ax:.2f}" y1="{ay:.2f}" x2="{bx:.2f}" y2="{by:.2f}" '
                f'stroke="{colour}" stroke-width="{t:.2f}"/>'
            )
            if o["type"] == "window":
                out.append(
                    f'<line x1="{ax:.2f}" y1="{ay:.2f}" x2="{bx:.2f}" y2="{by:.2f}" '
                    f'stroke="{GLASS}" stroke-width=".5"/>'
                )
    taken: list[tuple[float, float, float]] = []
    marks: list[str] = []
    signs = [(*at(p.x, p.z), p.node_id) for p in shown]
    for p in shown:
        px, py = at(p.x, p.z)
        # On a facade the wall is on the other side of the device.
        side = _ACROSS[p.side] if p.room == OUTSIDE else p.side
        if p.length:
            # A strip on a wall is drawn a little off it, to be seen.
            off = -1.3 if p.side != CEILING else 0.0
            turn = p.turn if p.side == CEILING else _TURN[side]
            marks.append(
                f'<g transform="translate({px:.2f} {py:.2f}) rotate({turn}) translate(0 {-off})">'
                f"{_run(p.length / 1000 * SCALE, p.key)}</g>"
            )
        else:
            marks.append(
                f'<g transform="translate({px:.2f} {py:.2f}) rotate({_TURN[side]})">'
                f"{_symbol(p.kind, _count(p), key=p.key, side=p.side)}</g>"
            )
        small = [f"×{_count(p)}"] if p.kind in {"socket", "socket_wet"} and _count(p) > 1 else []
        small += [f"h{p.height}"] if p.side != CEILING else []
        small += [f"{p.length / 1000:.1f} м".replace(".", ",")] if p.length else []
        small += [tags[p.node_id]] if tags.get(p.node_id) else []
        text = " ".join(small)
        half = max(len(str(p.number)) * 1.0, len(text) * 0.62) + 0.6
        dx, dy = {
            "север": (0, 9.5),
            "юг": (0, -8.6),
            "запад": (4.5 + half, 1),
            "восток": (-4.5 - half, 1),
            CEILING: (4.2, -1.2),
        }[side]
        lx, ly = px + dx, py + dy

        def taken_at(lx: float, ly: float, half: float = half, p: Point = p) -> bool:
            return any(abs(lx - a) < half + h and abs(ly - b) < 5 for a, b, h in taken) or any(
                abs(lx - a) < half + 1.8 and abs(ly + 0.4 - b) < 4.2
                for a, b, i in signs
                if i != p.node_id or not i
            )

        if p.room == OUTSIDE and side in {"север", "юг"} and taken_at(lx, ly):
            # Beside a facade there is one row for the numbers: a number that finds its
            # place taken steps along the facade, and a thin line ties it to its sign.
            step = 2 * half + 1.2
            lx = next(
                (
                    lx + k * step
                    for n in range(1, 9)
                    for k in (n, -n)
                    if 2 < lx + k * step < width - 2 and not taken_at(lx + k * step, ly)
                ),
                lx,
            )
            tip = ly - 3.2 if side == "север" else ly + 3.6
            marks.append(
                f'<path d="M{px:.2f} {py + (dy * 0.45):.2f}L{lx:.2f} {tip:.2f}" '
                'stroke="#77736a" stroke-width=".2" fill="none"/>'
            )
        # Two devices one above another: their numbers step aside, not over each other
        # and not over the sign of a neighbour.
        while taken_at(lx, ly):
            ly += -5.4 if side == "юг" else 5.4
        taken.append((lx, ly, half))
        marks.append(_label(lx, ly, str(p.number), 2.9, "#0f4c81", bold=True))
        marks.append(_label(lx, ly + 2.6, text, 2.1, "#3f3d38"))
    for name in house.zones:
        west, east, north, south = house.rects[name]
        cx, cy = at((west + east) / 2, (north + south) / 2)
        size = f"{round((east - west) * 1000)}×{round((south - north) * 1000)}"
        half, room = max(len(name) * 1.0, len(size) * 0.8), (south - north) * SCALE / 2
        wide = (east - west) * SCALE / 2 - half
        busy = [(a, b) for a, b, _ in taken] + [at(p.x, p.z) for p in shown]
        # along a track or a strip too, not only at its middle
        busy += [
            at(p.x + (0 if p.turn else k / 5), p.z + (k / 5 if p.turn else 0))
            for p in shown
            if p.length and p.side == CEILING
            for k in range(-p.length // 400, p.length // 400 + 1)
        ]

        def clash(
            d: tuple[float, float],
            cx: float = cx,
            cy: float = cy,
            half: float = half,
            busy: list[tuple[float, float]] = busy,
        ) -> int:
            return sum(
                abs(cx + d[0] - a) < half + 5 and -5 < cy + d[1] + 8 - b < 8 for a, b in busy
            )

        # The name keeps to the middle of the room unless a point's number is there.
        steps = [
            (float(dx), float(dy))
            for dy in range(-48, 49, 4)
            for dx in range(-24, 25, 4)
            if -room - 3 < dy < room - 12 and abs(dx) <= max(0.0, wide)
        ]
        dx, dy = min(steps or [(0.0, 0.0)], key=lambda d: (clash(d), abs(d[1]) + abs(d[0])))
        out.append(
            f'<text x="{cx + dx:.1f}" y="{cy + dy + 7:.1f}" font-size="3.2" text-anchor="middle" '
            f'fill="#55524b">{_e(name)}</text><text x="{cx + dx:.1f}" y="{cy + dy + 10.6:.1f}" '
            f'font-size="2.5" text-anchor="middle" fill="#77736a">{size}</text>'
        )
    out += marks
    out.append("</svg>")
    return "".join(out)


#: Scales of a room's drawing, the largest that fits is taken: paper mm per metre → «1:N».
ROOM_SCALES = {50.0: 20, 40.0: 25, 100 / 3: 30, 25.0: 40, 20.0: 50}
ROOM_W, ROOM_H = 192.0, 250.0  # mm of paper for one drawing with its ties
BAND = 3.6  # mm of paper a wall is drawn with
NEAR, FAR = BAND + 1.6, BAND + 4.0  # a tie's line leaves the wall, its text begins
TEXT = 2.5  # height of a tie


def _spread(at: list[float], gap: float) -> list[float]:
    """Places for labels in the order given, no two closer than `gap`, near their own."""
    out = list(at)
    for _ in range(200):
        moved = False
        for i in range(len(out) - 1):
            lack = gap - (out[i + 1] - out[i])
            if lack > 1e-6:
                out[i] -= lack / 2
                out[i + 1] += lack / 2
                moved = True
        if not moved:
            break
    return out


def _tie(p: Point, tags: dict[str, str]) -> tuple[str, str, str]:
    """A tie in words: the point's number, the distance from the corner, the rest."""
    more = f" ×{_count(p)}" if p.kind in {"socket", "socket_wet"} and _count(p) > 1 else ""
    more += f" {tags[p.node_id]}" if tags.get(p.node_id) else ""
    return str(p.number), str(p.along), f"h{p.height}{more}"


def _margins(shown: list[Point], tags: dict[str, str]) -> dict[str, float]:
    """Paper for the ties of every wall, mm: as much as its longest one takes."""
    out = {}
    for side in ("север", "юг", "запад", "восток"):
        signs = [len(" ".join(_tie(p, tags))) for p in shown if p.side == side]
        out[side] = FAR + 1.5 + 0.62 * TEXT * max(signs, default=0)
    return out


def _fits(width: float, depth: float, k: float, margin: dict[str, float]) -> bool:
    return (
        width * k + margin["запад"] + margin["восток"] <= ROOM_W
        and depth * k + margin["север"] + margin["юг"] <= ROOM_H
    )


def _room(
    house: House,
    name: str,
    shown: list[Point],
    tags: dict[str, str],
    k: float,
    m: dict[str, float],
) -> str:
    """One room with the distance of every point from the room's corner written at its wall."""
    west, east, north, south = house.rects[name]
    w, h = (east - west) * k, (south - north) * k
    wide, high = w + m["запад"] + m["восток"], h + m["север"] + m["юг"]
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{wide:.1f}mm" height="{high:.1f}mm" '
        f'viewBox="{-m["запад"]:.2f} {-m["север"]:.2f} {wide:.2f} {high:.2f}" '
        f'font-family="DejaVu Sans">'
        f'<path d="M{-BAND} {-BAND}H{w + BAND:.2f}V{h + BAND:.2f}H{-BAND}ZM0 0V{h:.2f}H{w:.2f}V0Z" '
        f'fill="{WALL}"/>'
    ]
    for kind in ("window", "door"):  # a small window may stand above a door
        for width, x, z, runs, _other in house.through(name, kind):
            side, along = house.beside(name, x, z, runs)
            a, size = (along - width / 2) * k, width * k
            box = {
                "север": (a, -BAND, size, BAND),
                "юг": (a, h, size, BAND),
                "запад": (-BAND, a, BAND, size),
                "восток": (w, a, BAND, size),
            }[side]
            fill = "#ffffff" if kind == "door" else "#dbe9f4"
            out.append(
                '<rect x="{:.2f}" y="{:.2f}" width="{:.2f}" height="{:.2f}" '.format(*box)
                + f'fill="{fill}" stroke="{GLASS}" stroke-width=".2"/>'
            )
    # the corner every wall is measured from
    for ax, ay, arrow in (
        (0, -BAND - 1.2, "M0 0H6l-1.5-1M6 0l-1.5 1"),
        (0, h + BAND + 1.2, "M0 0H6l-1.5-1M6 0l-1.5 1"),
        (-BAND - 1.2, 0, "M0 0V6l-1-1.5M0 6l1-1.5"),
        (w + BAND + 1.2, 0, "M0 0V6l-1-1.5M0 6l1-1.5"),
    ):
        out.append(
            f'<path transform="translate({ax:.2f} {ay:.2f})" d="{arrow}" stroke="{WARN}" '
            'stroke-width=".3" fill="none"/>'
        )
    signs, texts = [], []
    for side in ("север", "юг", "запад", "восток"):
        mine = sorted((p for p in shown if p.side == side), key=lambda p: (p.along, p.height))
        places = _spread([p.along / 1000 * k for p in mine], 3.7)
        across = side in ("север", "юг")
        for p, at in zip(mine, places, strict=True):
            a = p.along / 1000 * k
            x, y = {"север": (a, 0.0), "юг": (a, h), "запад": (0.0, a), "восток": (w, a)}[side]
            d = -1 if side in ("север", "запад") else 1
            near, far = d * NEAR, d * FAR
            line = (
                f"M{x:.2f} {y:.2f}v{near:.2f}L{at:.2f} {y + far:.2f}"
                if across
                else f"M{x:.2f} {y:.2f}h{near:.2f}L{x + far:.2f} {at:.2f}"
            )
            signs.append(f'<path d="{line}" stroke="#6b675e" stroke-width=".18" fill="none"/>')
            sign = "translate(0 1.3)" if p.length else ""
            body = (
                _run(p.length / 1000 * k, p.key)
                if p.length
                else _symbol(p.kind, _count(p), key=p.key, side=p.side)
            )
            signs.append(
                f'<g transform="translate({x:.2f} {y:.2f}) rotate({_TURN[side]}) {sign}">{body}</g>'
            )
            number, far_off, more = _tie(p, tags)
            text = (
                f'<tspan font-weight="bold" fill="#0f4c81">{number}</tspan>'
                f'<tspan dx="1.2" font-weight="bold">{far_off}</tspan>'
                f'<tspan dx="1.2" fill="#55524b">{_e(more)}</tspan>'
            )
            if across:
                end = "start" if side == "север" else "end"
                put = f'transform="translate({at + 0.9:.2f} {y + far + d * 0.6:.2f}) rotate(-90)"'
            else:
                end = "end" if side == "запад" else "start"
                put = f'transform="translate({x + far + d * 0.6:.2f} {at + 0.9:.2f})"'
            texts.append(f'<text {put} font-size="{TEXT}" text-anchor="{end}">{text}</text>')
    over = [p for p in shown if p.side == CEILING]
    # What a label may not lie on, as boxes: the signs, whole tracks and strips, other labels.
    busy: list[tuple[float, float, float, float]] = []
    for p in over:
        x, y, half = p.along / 1000 * k, p.across / 1000 * k, p.length / 2000 * k
        dx, dy = (1.0, half) if p.length and p.turn == 90 else (half, 1.0)
        busy.append(
            (x - dx, y - dy, x + dx, y + dy) if p.length else (x - 2.6, y - 2.6, x + 2.6, y + 2.6)
        )
    for p in over:
        x, y = p.along / 1000 * k, p.across / 1000 * k
        body = (
            _run(p.length / 1000 * k, p.key)
            if p.length
            else _symbol(p.kind, 1, key=p.key, side=CEILING)
        )
        turn = p.turn if p.length else 0
        signs.append(f'<g transform="translate({x:.2f} {y:.2f}) rotate({turn})">{body}</g>')
        tag = f" {tags[p.node_id]}" if tags.get(p.node_id) else ""
        first = f"{p.number}{tag}" + (f" · {p.length}" if p.length else "")
        second = f"→{p.along} ↓{p.across}"
        half = max(len(first), len(second)) * 0.35 * TEXT
        spots = [
            (x + sx * a, y + b)
            for b in (v * 1.4 for v in range(-32, 33))
            for sx, a in ((0, 0.0), (1, half + 2), (-1, half + 2), (1, half + 8), (-1, half + 8))
        ]
        spots.sort(key=lambda c: abs(c[0] - x) + abs(c[1] - y) * (1 if c[1] >= y else 1.05))

        def fault(c: tuple[float, float], half: float = half) -> int:
            box = (c[0] - half, c[1] - 2.7, c[0] + half, c[1] + 2.7)
            out_of = box[0] < 0.3 or box[1] < 0.3 or box[2] > w - 0.3 or box[3] > h - 0.3
            return 2 * out_of + sum(
                box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in busy
            )

        lx, ly = min(spots, key=fault)
        busy.append((lx - half, ly - 2.7, lx + half, ly + 2.7))
        texts.append(_label(lx, ly - 0.4, first, TEXT, "#0f4c81", bold=True))
        texts.append(_label(lx, ly + 2.3, second, 2.3, INK))
    return "".join([*out, *signs, *texts, "</svg>"])


def _legend(kinds: list[tuple[str, int, str, str, str]]) -> str:
    cells = "".join(
        f'<svg width="9mm" height="8mm" viewBox="-4.5 -3 9 9">{_symbol(k, n, key=key, side=side)}'
        f"</svg>{_e(t)}"
        for k, n, key, side, t in kinds
    )
    return f'<div class="legend">{cells}</div>'


def _place(p: Point, whose: str = "дома") -> str:
    if p.side == CEILING and p.length:
        way = "с севера на юг" if p.turn == 90 else "с запада на восток"
        return (
            f"потолок: середина {p.along} от западной стены, {p.across} от северной; "
            f"длина {p.length}, идёт {way}"
        )
    if p.side == CEILING:
        return f"потолок: {p.along} от западной стены, {p.across} от северной"
    corner = "северного" if p.side in {"запад", "восток"} else "западного"
    long = f"; середина, длина {p.length}" if p.length else ""
    if p.room == OUTSIDE:
        wall = {"север": "северный", "юг": "южный", "запад": "западный", "восток": "восточный"}
        return f"{wall[p.side]} фасад, {p.along} от {corner} угла {whose}{long}"
    wall = {"север": "северная", "юг": "южная", "запад": "западная", "восток": "восточная"}
    return f"{wall[p.side]} стена, {p.along} от {corner} угла{long}"


def _name(p: Point) -> str:
    item = object_library.library().get(p.key)
    return str(item["name"]) if item else "Светильник потолочный"


def _letters(points: list[Point]) -> dict[tuple[str, str], str]:
    """A letter for every key of a room: in the order of its fullest switches, then the
    keys no switch has (a lamp with a switch of its own)."""
    lit = {(p.room, p.switch) for p in points if p.switch and p.kind != "switch"}
    wanted: list[tuple[str, str]] = []
    frames = [electrical.controls(p) for p in points if p.kind == "switch"]
    for room, keys in sorted(frames, key=lambda f: -len(f[1])):
        wanted += [(room, k) for k in keys]
    wanted += [(p.room, p.switch) for p in points if p.kind != "switch"]
    out: dict[tuple[str, str], str] = {}
    seen: dict[str, int] = {}
    for room, key in wanted:
        if (room, key) in lit and (room, key) not in out:
            out[(room, key)] = _LETTERS[seen.get(room, 0) % len(_LETTERS)]
            seen[room] = seen.get(room, 0) + 1
    return out


def _sheets_of(rows: list[tuple[str, int]]) -> list[list[str]]:
    """Rows of a table by the sheet: a long row takes two lines of the sheet's ROWS."""
    out: list[list[str]] = [[]]
    used = 0
    for row, lines in rows:
        if used + lines > ROWS and out[-1]:
            out.append([])
            used = 0
        out[-1].append(row)
        used += lines
    return out


def sheets_html(eo: Electrics, title: str, version: str | int | None) -> str:
    house = eo.house
    r = electrical.rules_of(eo)
    words = r.get("words") or {}  # an object of the plot is not «дом»
    whose = str(words.get("of_building", "дома"))
    all_points = list(eo.points)
    lines = electrical.groups(eo)
    made = datetime.now().strftime("%d.%m.%Y %H:%M")
    foot = (
        f"{title} · по таблице точек и {words.get('measured', 'обмеру дома')}"
        + (f", версия {version}" if version else "")
        + f" · {made}"
    )
    group_name = {g.key: g.number for g in lines}

    def sheet(n: int, name: str, body: str, sub: str = "") -> str:
        return (
            f'<section><div class="draft">ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА</div>'
            f'<h1>ЭО-{n}. {_e(name)}</h1><p class="sub">{_e(foot)}{sub}</p>{body}</section>'
        )

    boxes = electrical.BOXES
    light = [p for p in all_points if p.kind in {"light", "switch", "sensor"} or p.switch]
    power = [p for p in all_points if p not in light]
    letters = _letters(all_points)
    tags: dict[str, str] = {}
    for p in light:
        if p.kind == "switch":
            lit, keys = electrical.controls(p)
            tags[p.node_id] = ",".join(letters.get((lit, k), k) for k in keys)
        elif p.switch:
            tags[p.node_id] = letters[(p.room, p.switch)]

    def purpose(p: Point) -> str:
        key = f"клавиша «{p.switch}» ({letters[(p.room, p.switch)]})" if p.switch else ""
        return ", ".join(x for x in (p.note, key) if x)

    rows = [
        (
            f'<tr><td class="n">{p.number}</td><td>{_e(p.room)}</td><td>{_e(_name(p))}</td>'
            f"<td>{_e(_place(p, whose))}</td>"
            f'<td class="n">{p.height if p.side != CEILING else "—"}</td>'
            f"<td>{group_name.get(p.group, '') if p.kind not in boxes else ''}</td>"
            f"<td>{_e(purpose(p))}</td></tr>",
            2 if max(len(_place(p, whose)), len(_name(p)), len(purpose(p))) > 52 else 1,
        )
        for p in all_points
    ]
    # As many rows as one A3 sheet holds; the rest goes on with its own title.
    parts = _sheets_of(rows)
    inp = r.get("input") or {}
    many = int(inp.get("phases", 3)) > 1
    panel = "".join(
        f"<tr><td>{g.number}</td><td>{_e(g.name)}"
        + ('<div class="warn">Проверяет инженер</div>' if g.red_zone else "")
        + f'</td><td class="n">{len(g.points)}</td><td class="n">{g.watts or "—"}</td>'
        + (f"<td>{g.phase}</td>" if many else "")
        + f"<td>{_e(g.breaker)}</td><td>{_e(g.rcd)}</td><td>{_e(g.cable)}</td>"
        f'<td class="n">{g.cable_m}</td></tr>'
        for g in lines
    )
    total = sum(g.watts for g in lines)
    names = sorted({g.phase for g in lines if g.watts})
    load = (
        "По фазам, Вт: "
        + ", ".join(f"{k} {sum(g.watts for g in lines if g.phase == k)}" for k in names)
        if many
        else f"Всего по линиям: {total} Вт"
        + (f" — {_e(inp['total_note'])}" if inp.get("total_note") else "")
    )
    buy = "".join(
        f'<tr><td>{_e(name)}</td><td>{unit}</td><td class="n">{n:g}</td></tr>'
        for name, unit, n in electrical.materials(eo)
    )
    feed, checks = "", r.get("checks") or {}
    if inp:
        volts = int(inp.get("volts", 230))
        carry = ", ".join(f"{a} А — {a * volts} Вт" for a in inp.get("breakers_a", []))
        metres = electrical.feeder_m(eo)
        feed = (
            f"<p>Ввод: {_PHASES.get(inp['phases'], inp['phases'])}"
            + (f", автомат {_e(inp['breaker'])}" if inp.get("breaker") else "")
            + (f", кабель {_e(inp['cable'])}" if inp.get("cable") else "")
            + f" — {_e(inp['note'])}; в ведомость не входит."
            + (f" Автомат ввода пропускает: {carry}." if carry and not many else "")
            + (f" От основного щита участка до щита {whose} {metres} м кабеля." if metres else "")
            + (f" У ввода оставить: {_e('; '.join(inp['reserve']))}." if inp.get("reserve") else "")
            + "</p>"
        )
    notes = (
        electrical.remarks(eo)
        + [f"Нет в модели: {x}." for x in checks.get("not_in_model", [])]
        + [f"На месте: {x}" for x in checks.get("on_site", [])]
    )
    look = (
        "<h1>Что проверить</h1><ul>" + "".join(f"<li>{_e(x)}</li>" for x in notes) + "</ul>"
        if notes
        else ""
    )
    own = set((r.get("light") or {}).get("own_switch", []))
    key_rows = ""
    order = [*house.zones, OUTSIDE]
    for room, key, lamps, switches in sorted(
        electrical.light_keys(eo), key=lambda k: (order.index(k[0]), letters[(k[0], k[1])])
    ):
        kinds: dict[str, list[int]] = {}
        for p in lamps:
            # A bare cable end is named by what it is for.
            what = p.note.split(":")[0] if p.key == "cable_outlet" and p.note else _name(p)
            kinds.setdefault(what, []).append(p.length)
        lit = "; ".join(
            f"{k} — {len(v)}" + (f" шт, {sum(v) / 1000:.1f} м".replace(".", ",") if sum(v) else "")
            for k, v in kinds.items()
        )
        lm = sum(electrical.output(p)[0] for p in lamps)
        watts = sum(electrical.output(p)[1] for p in lamps)
        eye = any(p.kind == "sensor" for p in lamps)
        where = (
            "датчик движения"
            if eye
            else ", ".join(
                f"№ {p.number}" + (f" ({p.room})" if p.room != room else "") for p in switches
            )
            or ("выключатель на приборе" if key in own else "нет клавиши")
        )
        if room == OUTSIDE and any("датчик" in _name(p) for p in lamps):
            where += ", датчик движения на приборе"
        key_rows += (
            f"<tr><td>{_e(room)}</td><td>{letters[(room, key)]}</td><td>{_e(key)}</td>"
            f"<td>{_e(lit)}</td>"
            f'<td class="n">{lm or "—"}</td><td class="n">{watts or "—"}</td>'
            f"<td>{_e(where)}</td></tr>"
        )
    by_number = {p.number: p for p in all_points}
    boxes_named = {"panel": f"щит {whose}"}

    def start(key: str) -> str:
        """The box a cable starts at, the way the sheets call it."""
        item = object_library.library().get(key)
        return boxes_named.get(key) or (str(item["name"]).lower() if item else key)

    def cable_row(run: electrical.Run) -> tuple[str, int]:
        p = by_number.get(run.points[0]) if run.points else None
        what = run.name or (_name(p) if p else "")
        return (
            f'<tr><td class="n">{p.number if p else "—"}</td><td>{_e(run.room or "—")}</td>'
            f"<td>{_e(what)}</td><td>{_e(_place(p, whose) if p else 'между щитами')}</td>"
            f"<td>{_e(run.cable)}</td><td>{_e(start(run.start))}</td>"
            f'<td class="n">{run.metres}</td></tr>',
            2 if max(len(what), len(_place(p, whose)) if p else 0) > 52 else 1,
        )

    # Every cable that goes to one point alone, in the order of the table of points.
    low_rows = [
        cable_row(run)
        for run in sorted(
            electrical.point_runs(eo), key=lambda x: (not x.points, x.points[:1], x.name)
        )
    ]
    low_head = (
        "<table><tr><th>№</th><th>Помещение</th><th>Для чего</th><th>Место, мм</th>"
        "<th>Кабель</th><th>Откуда</th><th>м</th></tr>"
    )
    light_runs = electrical.light_runs(eo)
    had = electrical.controller(eo)
    run_rows = "".join(
        f"<tr><td>{_e(x.room)}</td><td>{_e(x.name)}</td>"
        f"<td>{', '.join(str(n) for n in x.points)}</td><td>{_e(x.cable)}</td>"
        f'<td class="n">{x.metres}</td><td class="n">{x.watts or "—"}</td>'
        f'<td class="n">{x.volts} В</td></tr>'
        for x in light_runs
    )
    smart = "".join(
        f"<h2>{_e(part['title'])}</h2><ul>"
        + "".join(f"<li>{_e(x)}</li>" for x in part["items"])
        + "</ul>"
        for part in r.get("smart", [])
    )
    body = [
        sheet(
            1,
            f"План розеток, выводов и щитов, 1:{paper_scale(_wide(house))}",
            _plan(house, power, {})
            + _legend(
                [
                    ("socket", 1, "", "", "розетка: ×2 — мест, h — низ от пола, мм"),
                    ("socket_wet", 1, "", "", "влагозащищённая"),
                    ("outlet", 1, "", "", "вывод кабеля"),
                    ("outlet", 1, "", CEILING, "точка на потолке"),
                    ("panel", 1, "", "", f"щит {whose}"),
                    ("cabinet", 1, "", "", "основной щит участка, слаботочный щит"),
                ]
            ),
            " · номер — строка в таблице ЭО-3",
        ),
        sheet(
            2,
            f"План света и выключателей, 1:{paper_scale(_wide(house))}",
            _plan(house, light, tags)
            + _legend(
                [
                    ("light", 1, "track", CEILING, "трек"),
                    ("light", 1, "led_strip", CEILING, "лента"),
                    ("light", 1, "spot", CEILING, "точечный"),
                    ("light", 1, "pendant", CEILING, "люстра-подвес"),
                    ("light", 1, "", CEILING, "накладной"),
                    ("light", 1, "", "север", "бра, уличный"),
                    ("sensor", 1, "", CEILING, "датчик движения"),
                    ("outlet", 1, "", "", "вывод: зеркало, вентилятор"),
                    ("switch", 1, "", "", "выключатель, чёрточки — клавиши"),
                ]
            ),
            " · буква — клавиша комнаты, которая включает прибор; у выключателя — его клавиши "
            "по порядку (таблица ЭО-6)",
        ),
        *(
            sheet(
                3,
                "Привязки точек" + (f", лист {k} из {len(parts)}" if len(parts) > 1 else ""),
                '<table class="pts"><tr><th>№</th><th>Помещение</th><th>Прибор</th>'
                "<th>Место, мм</th><th>Низ от пола, мм</th><th>Линия</th><th>Для чего</th></tr>"
                + "".join(part)
                + "</table>",
            )
            for k, part in enumerate(parts, 1)
        ),
        sheet(
            4,
            "Щит",
            "<table><tr><th>Линия</th><th>Что питает</th><th>Точек</th><th>Мощность, Вт</th>"
            + ("<th>Фаза</th>" if many else "")
            + "<th>Автомат</th><th>Защита</th><th>Кабель</th><th>Кабель, м</th></tr>"
            f"{panel}</table><p>{load}. Кабель — по потолку и вниз к точкам, запас 15 %.</p>"
            + feed
            + '<p class="warn">Мощности, сечения и защита типовые. Перед монтажом их, заземление '
            "и щит проверяет инженер-электрик.</p>" + look,
        ),
        sheet(
            5,
            "Ведомость материалов",
            f"<table><tr><th>Материал</th><th>Ед.</th><th>Кол-во</th></tr>{buy}</table>",
        ),
    ]
    if key_rows:
        body.append(
            sheet(
                6,
                "Свет: группы и клавиши",
                "<table><tr><th>Помещение</th><th>Буква</th><th>Клавиша</th><th>Что включает</th>"
                "<th>Свет, лм</th><th>Мощность, Вт</th><th>Где включается</th></tr>"
                f"{key_rows}</table>"
                + "".join(f"<p>{_e(x)}</p>" for x in (r.get("light") or {}).get("notes", [])),
            )
        )
    if run_rows:
        used = (
            f"<p>Реле контроллера занято {had['relays']} из {had['relays_of']}: групп света "
            f"{had['groups']}" + (f", {_e(had['other'])}" if had["other"] else "") + ". "
            f"Входов занято {had['inputs']} из {had['inputs_of']}: клавиши кнопок.</p>"
            if had
            else ""
        )
        body.append(
            sheet(
                6,
                "Свет: свой кабель каждой группе",
                "<table><tr><th>Помещение</th><th>Группа</th><th>Точки</th><th>Кабель</th>"
                "<th>Длина, м</th><th>Мощность, Вт</th><th>Питание</th></tr>"
                f"{run_rows}</table><p>Кабель — от щита {whose} по потолку и вниз, запас "
                "15 %. Питание ниже 230 В — от блока питания в щите.</p>" + used,
            )
        )
    low_title = str(
        words.get("low_title", "Умный дом, слаботочка, робот-пылесос: что заложить до отделки")
    )
    # A short list stands under the text; a long one takes sheets of its own.
    alone = sum(n for _, n in low_rows) > 12
    if smart or low_rows:
        body.append(
            sheet(
                7,
                low_title,
                f'<div class="cols">{smart}</div>'
                + (
                    f"<h2>Точки со своим кабелем</h2>{low_head}"
                    + "".join(row for row, _ in low_rows)
                    + "</table>"
                    if low_rows and not alone
                    else ""
                ),
            )
        )
    if alone:
        parts_low = _sheets_of(low_rows)
        body += [
            sheet(
                7,
                "Точки со своим кабелем"
                + (f", лист {k} из {len(parts_low)}" if len(parts_low) > 1 else ""),
                low_head + "".join(part) + "</table>",
                " · каждой точке один целый кабель от своего щита, без соединений по пути; "
                "номер точки — на обоих концах",
            )
            for k, part in enumerate(parts_low, 1)
        ]
    for n, name in enumerate(house.zones, 1):
        here = [p for p in all_points if p.room == name]
        if not here:
            continue
        west, east, north, south = house.rects[name]
        views = [
            (title_, [p for p in here if p in of])
            for title_, of in (("Розетки, выводы, щиты", power), ("Свет и выключатели", light))
        ]
        margins = [_margins(mine, tags) for _, mine in views]
        # One frame for both drawings, so that the room stands alike on them, if it fits.
        one = {side: max(m[side] for m in margins) for side in margins[0]}
        size = (east - west, south - north)
        k = max((k for k in ROOM_SCALES if _fits(*size, k, one)), default=min(ROOM_SCALES))
        if _fits(*size, k, one):
            margins = [one] * len(views)
        low_floor = round(house.floors.get(name, 0.0) * 1000)
        its_floor = (
            f" · высоты — от пола этого помещения: он {'ниже' if low_floor < 0 else 'выше'} "
            f"пола {whose} на {abs(low_floor)} мм"
            if low_floor
            else ""
        )
        body.append(
            sheet(
                8,
                f"Помещение {n}. {name}: размеры от угла, 1:{ROOM_SCALES[k]}",
                '<table class="two"><tr>'
                + "".join(
                    f"<td><b>{t}</b><br>{_room(house, name, mine, tags, k, m)}</td>"
                    for (t, mine), m in zip(views, margins, strict=True)
                    if mine
                )
                + "</tr></table>",
                " · север вверху; у стены: номер, расстояние от угла по стрелке, h — низ прибора "
                "от чистого пола; на потолке: → от западной стены, ↓ от северной; всё в мм"
                + its_floor,
            )
        )
    return f'<!doctype html><meta charset="utf-8"><style>{CSS}</style>{"".join(body)}'


def sheets_pdf(eo: Electrics, title: str, version: str | int | None = None) -> bytes:
    from weasyprint import HTML

    return bytes(HTML(string=sheets_html(eo, title, version)).write_pdf())
