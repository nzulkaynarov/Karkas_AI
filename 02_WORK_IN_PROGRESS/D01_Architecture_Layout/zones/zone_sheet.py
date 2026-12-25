"""The sheet of a zone draft, A3, 1:50: <cad python> zone_sheet.py <zone.json> <out.pdf>

Plan, the facade to the pool, a section and the tables, all drawn from the same parts list.
Heights are named from the clean floor of the old house (0,000).
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Arc, Polygon, Rectangle

zone = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
X0, Y0 = zone["origin"]
W, L = zone["size"]
FLOOR, TOP = zone["floor"], zone["top"]
OUT = zone["walls"][0]
PAGE = (420.0, 297.0)
SCALE = 50.0
INK, SOFT, GLASS = "#1c1c1c", "#8a8a8a", "#2a7f9e"


def num(v: float, digits: int = 2) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


def level(z: float) -> str:
    v = (z - FLOOR) / 1000
    return ("±" if abs(v) < 0.0005 else "+" if v > 0 else "−") + num(abs(v), 3)


def span(p: dict) -> tuple[float, float, float, float, float, float]:
    if p.get("axis") == "z":  # an upright body: the polygon is in plan
        xs, ys = [q[0] - X0 for q in p["poly"]], [q[1] - Y0 for q in p["poly"]]
        return min(xs), max(xs), min(ys), max(ys), p["y0"], p["y1"]
    xs, zs = [q[0] - X0 for q in p["poly"]], [q[1] for q in p["poly"]]
    return min(xs), max(xs), p["y0"] - Y0, p["y1"] - Y0, min(zs), max(zs)


fig = plt.figure(figsize=(PAGE[0] / 25.4, PAGE[1] / 25.4))


def view(
    left: float,
    bottom: float,
    x: tuple[float, float],
    y: tuple[float, float],
    title: str,
    scale: float = SCALE,
) -> plt.Axes:
    """Axes at true scale: `left`, `bottom` in page mm, the ranges in model mm."""
    w, h = (x[1] - x[0]) / scale, (y[1] - y[0]) / scale
    ax = fig.add_axes((left / PAGE[0], bottom / PAGE[1], w / PAGE[0], h / PAGE[1]))
    ax.set_xlim(*x)
    ax.set_ylim(*y)
    ax.axis("off")
    ax.text(x[0], y[1], title, fontsize=9, fontweight="bold", va="bottom", color=INK)
    return ax


def dim(
    ax: plt.Axes, a: tuple[float, float], b: tuple[float, float], off: float, text: str = ""
) -> None:
    """A dimension line between two points, moved `off` mm to the left of a→b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    nx, ny = -dy / length, dx / length
    p, q = (a[0] + nx * off, a[1] + ny * off), (b[0] + nx * off, b[1] + ny * off)
    ax.plot([p[0], q[0]], [p[1], q[1]], color=INK, lw=0.4)
    for s, e in ((a, p), (b, q)):
        ax.plot(
            [s[0], e[0] + nx * 60 * (1 if off > 0 else -1)],
            [s[1], e[1] + ny * 60 * (1 if off > 0 else -1)],
            color=INK,
            lw=0.3,
        )
    for e in (p, q):
        ax.plot(
            [e[0] - 45 * (dx / length + nx), e[0] + 45 * (dx / length + nx)],
            [e[1] - 45 * (dy / length + ny), e[1] + 45 * (dy / length + ny)],
            color=INK,
            lw=0.7,
        )
    mid = ((p[0] + q[0]) / 2 + nx * 70, (p[1] + q[1]) / 2 + ny * 70)
    if length < 250 and not text:
        return
    ax.text(*mid, text or f"{round(length)}", fontsize=6, ha="center", va="center", color=INK,
            rotation=math.degrees(math.atan2(dy, dx)) % 180 if abs(dx) < 1 else 0)  # fmt: skip


parts = zone["parts"]
cut = FLOOR + 1200

# --- plan, north up
ax = view(18, 30, (-1900, W + 1900), (-1300, L + 3700), "План на отметке +1,200 · 1:50")
fence = zone.get("fence", {"east": [W + 860, W + 960], "north": [L + 3100, L + 3200]})
for o in zone.get("outdoor", []):
    if o["kind"] == "rect":
        ax.add_patch(
            Rectangle(
                (o["x"][0], o["y"][0]),
                o["x"][1] - o["x"][0],
                o["y"][1] - o["y"][0],
                fc=o["fill"],
                ec=SOFT,
                lw=0.5,
                hatch=o.get("hatch"),
            )
        )
        where = (
            tuple(o["text_at"])
            if "text_at" in o
            else (sum(o["x"]) / 2, o["y"][1] - 250)
            if o["name"].startswith("Терраса")
            else (sum(o["x"]) / 2, sum(o["y"]) / 2)
        )
        ax.text(
            *where,
            o["name"],
            fontsize=6,
            ha="center",
            va="center",
            color=INK,
            bbox={"fc": "white", "ec": "none", "pad": 0.8, "alpha": 0.9},
        )
    elif o["kind"] == "canopy":
        ax.add_patch(
            Rectangle(
                (o["x"][0], o["y"][0]),
                o["x"][1] - o["x"][0],
                o["y"][1] - o["y"][0],
                fc="none",
                ec="#c0392b",
                lw=0.9,
                ls=(0, (5, 3)),
                zorder=5,
            )
        )
        ax.text(
            o["x"][0] - 120,
            sum(o["y"]) / 2,
            o["name"],
            fontsize=5.5,
            rotation=90,
            ha="center",
            va="center",
            color="#c0392b",
        )
    elif o["kind"] == "circle":
        ax.add_patch(plt.Circle(o["at"], o["r"], fc=o["fill"], ec=INK, lw=0.6))
        ax.text(
            *o["at"], o["name"].replace(" ", "\n"), fontsize=6, ha="center", va="center", color=INK
        )
ax.add_patch(
    Rectangle(
        (fence["east"][0], -1300),
        fence["east"][1] - fence["east"][0],
        fence["north"][1] + 1300,
        fc="#9a9a9a",
        ec="none",
    )
)
ax.add_patch(
    Rectangle(
        (-1900, fence["north"][0]),
        fence["east"][1] + 1900,
        fence["north"][1] - fence["north"][0],
        fc="#9a9a9a",
        ec="none",
    )
)
ax.text(
    fence["east"][1] + 130,
    L / 2,
    "забор",
    fontsize=5,
    rotation=90,
    color=SOFT,
    ha="center",
    va="center",
)
ax.text(W / 2, fence["north"][1] + 130, "забор", fontsize=5, color=SOFT, ha="center", va="center")
ax.add_patch(
    Rectangle((-800, 0), 800, fence["north"][0], fc="#f1e6d6", ec=SOFT, lw=0.4, hatch="|||")
)
ax.text(
    -400,
    L / 2,
    "настил перед комплексом, до забора",
    fontsize=5,
    rotation=90,
    ha="center",
    va="center",
    color=INK,
)
for p in parts:
    x0, x1, y0, y1, z0, z1 = span(p)
    if p["group"] == "Оборудование":
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="none", ec=SOFT, lw=0.4))
        if p.get("label") and p.get("part", 0) == 0:
            ax.text(
                (x0 + x1) / 2,
                (y0 + y1) / 2,
                p["label"],
                fontsize=4.6,
                ha="center",
                va="center",
                color="#555555",
            )
for p in parts:
    x0, x1, y0, y1, z0, z1 = span(p)
    if p["group"] in ("Стены", "Перегородки") and z0 <= cut <= z1:
        ax.add_patch(
            Rectangle(
                (x0, y0),
                x1 - x0,
                y1 - y0,
                fc="#3d3d3d" if p["group"] == "Стены" else "#777777",
                ec="none",
            )
        )
for p in parts:
    x0, x1, y0, y1, z0, z1 = span(p)
    if p["group"] == "Фасад":
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc="#b98d5e", ec="none"))
for p in parts:
    x0, x1, y0, y1, z0, z1 = span(p)
    if p["group"] == "Окна и двери" and p["mat"].startswith("glass"):
        along_y = (y1 - y0) > (x1 - x0)
        line = ([(x0 + x1) / 2] * 2, [y0, y1]) if along_y else ([x0, x1], [(y0 + y1) / 2] * 2)
        ax.plot(
            *line,
            color=GLASS,
            lw=1.4 if z0 <= cut <= z1 else 0.8,
            ls="-" if z0 <= cut <= z1 else (0, (2, 1.5)),
        )
for d in zone["doors"]:
    hx, hy = d["hinge"]
    ox, oy = d["opens"]
    r = math.hypot(ox, oy)
    ax.plot([hx, hx + ox], [hy, hy + oy], color=INK, lw=0.7)
    a0 = math.degrees(math.atan2(d["leaf"][1], d["leaf"][0]))
    a1 = math.degrees(math.atan2(oy, ox))
    lo, hi = sorted((a0 % 360, a1 % 360))
    if hi - lo > 180:
        lo, hi = hi, lo + 360
    ax.add_patch(Arc((hx, hy), 2 * r, 2 * r, theta1=lo, theta2=hi, color=INK, lw=0.3))
for r in zone["rooms"]:
    cx, cy = sum(r["x"]) / 2, sum(r["y"]) / 2
    small = r["x"][1] - r["x"][0] < 2000
    ax.text(cx, cy + (0 if small else 240), f"{r['n']}  {r['name']}", fontsize=5.5 if small else 7, ha="center", va="center", fontweight="bold", color=INK,
            bbox={"fc": "white", "ec": "none", "pad": 0.6, "alpha": 0.85})  # fmt: skip
    ax.text(cx, cy - (260 if small else 60), f"{num(r['area'], 1)} м²", fontsize=5.5 if small else 6.5, ha="center", va="center", color=INK,
            bbox={"fc": "white", "ec": "none", "pad": 0.6, "alpha": 0.85})  # fmt: skip
dim(ax, (0, 0), (W, 0), -450)
dim(ax, (W, 0), (W, L), -450)
edges = [0.0, OUT] + [v for r in zone["rooms"] for v in r["y"]] + [L]
edges = sorted(set(edges))
for a, b in zip(edges, edges[1:], strict=False):
    dim(ax, (-800, a), (-800, b), 330)
ax.annotate(
    "",
    xy=(W + 1500, 0),
    xytext=(W + 1500, -1000),
    arrowprops={"arrowstyle": "-|>", "color": INK, "lw": 0.8},
)
ax.text(W + 1500, 100, "С", fontsize=8, ha="center", va="bottom", fontweight="bold")
dim(ax, (W, 1500), (fence["east"][0], 1500), 0.01, f"{round(fence['east'][0] - W)}")
for o in zone.get("outdoor", []):
    if o["kind"] == "idea":
        ax.plot(o["x"], [o["y"] - OUT / 2] * 2, color="white", lw=4.2)
        ax.plot(o["x"], [o["y"] - OUT / 2] * 2, color="#c0392b", lw=1.0, ls=(0, (3, 2)))
        ax.annotate(
            o["name"],
            xy=(sum(o["x"]) / 2, o["y"] - OUT / 2),
            xytext=tuple(o.get("note", (-1750, o["y"] + 1500))),
            fontsize=5.5,
            color="#c0392b",
            ha="center" if "note" in o else "left",
            bbox={"fc": "white", "ec": "none", "pad": 0.8, "alpha": 0.9},
            arrowprops={"arrowstyle": "-", "color": "#c0392b", "lw": 0.5},
        )

if len(sys.argv) > 4 and sys.argv[4] == "plan":  # the plan alone, to talk the layout over
    fig.savefig(sys.argv[2], dpi=170, bbox_inches="tight", pad_inches=0.15)
    raise SystemExit(0)

# --- facade to the pool: seen from the west, so north is on the left
roof = zone["roof"]
north = fence["north"][1]
TONE = {
    "stone_dark": "#3d3d3d", "concrete_dark": "#4a4a4a", "plaster": "#ece7db", "roof": "#2b2d30", "dark_metal": "#1f1f1f", "deck": "#e9d7bf",
    "wood_light": "#d9b98f", "door_wood": "#b98d5e", "tile": "#bdbdbd", "membrane": "#555555",
    "plaster_in": "#8a8a8a", "stove": "#1f1f1f", "white": "#f2f2f2",
}  # fmt: skip


def fx(y: float) -> float:
    return north - y


ax = view(
    180,
    208,
    (-200, north + 900),
    (-300, TOP + 1100),
    "Фасад к бассейну (западный) · 1:75",
    scale=75,
)
ax.add_patch(
    Rectangle((0, 0), fence["north"][1] - fence["north"][0], 2500, fc="#9a9a9a", ec=INK, lw=0.3)
)
outside = ("Стены", "Крыша", "Фундамент", "Вокруг", "Терраса", "Фасад")
shown = [
    p
    for p in parts
    if not p.get("render_only") and p["group"] in outside and p["mat"] != "membrane"
]
for p in sorted(shown, key=lambda q: -span(q)[0]):
    x0, x1, y0, y1, z0, z1 = span(p)
    line = 0.0 if p["group"] == "Стены" else 0.3
    ax.add_patch(
        Rectangle((fx(y1), z0), y1 - y0, z1 - z0, fc=TONE.get(p["mat"], "#999999"), ec=INK, lw=line)
    )
seen: dict[str, list[float]] = {}
for p in parts:
    x0, x1, y0, y1, z0, z1 = span(p)
    if p["group"] == "Окна и двери" and x1 <= OUT:
        b = seen.setdefault(p["element"], [y0, y1, z0, z1])
        b[:] = [min(b[0], y0), max(b[1], y1), min(b[2], z0), max(b[3], z1)]
for y0, y1, z0, z1 in seen.values():
    ax.add_patch(Rectangle((fx(y1), z0), y1 - y0, z1 - z0, fc="#cfe6ee", ec="#1f1f1f", lw=0.9))
for p in shown:  # the wooden screen stands before its windows, the slab before everything
    x0, x1, y0, y1, z0, z1 = span(p)
    if p["group"] == "Фасад" or (p["group"] == "Крыша" and x0 < 0):
        ax.add_patch(
            Rectangle(
                (fx(y1), z0), y1 - y0, z1 - z0, fc=TONE.get(p["mat"], "#999999"), ec=INK, lw=0.2
            )
        )
ax.plot([-200, north + 900], [0, 0], color=INK, lw=1.0)
for z in (0.0, FLOOR, roof["canopy"][1], TOP):
    ax.plot([north + 150, north + 800], [z, z], color=INK, lw=0.4)
    ax.text(north + 820, z + 50, level(z), fontsize=6, ha="right", va="bottom", color=INK)
dim(ax, (fx(L), 0), (fx(0), 0), -300)
dim(ax, (fx(fence["north"][0]), 0), (fx(L), 0), -300)
ax.text(
    fx(2600),
    TOP + 120,
    "одна плита кровли: над блоком, входом и террасой",
    fontsize=5.5,
    ha="center",
    color=INK,
)

# --- section across the steam room, seen from the south
steam = next(r for r in zone["rooms"] if r["name"] == "Парная")
ys = Y0 + (steam["y"][0] + steam["y"][1]) / 2
ax = view(180, 100, (-1700, W + 1500), (-300, TOP + 500), "Разрез 1–1 по парной (вид с юга) · 1:50")
for p in parts:
    if p.get("axis") == "z" or p.get("render_only") or p["mat"] == "frame":
        continue
    if p["y0"] <= ys <= p["y1"]:
        glass = p["group"] == "Окна и двери"
        ax.add_patch(
            Polygon(
                [(q[0] - X0, q[1]) for q in p["poly"]],
                closed=True,
                fc="#cfe6ee" if glass else TONE.get(p["mat"], "#999999"),
                ec="#2f7f9f" if glass else INK,
                lw=0.6 if glass else 0.4,
            )
        )
ax.plot([-1700, W + 1500], [0, 0], color=INK, lw=1.0)
ax.add_patch(
    Rectangle(
        (fence["east"][0], 0),
        fence["east"][1] - fence["east"][0],
        2500,
        fc="#9a9a9a",
        ec=INK,
        lw=0.4,
    )
)
ax.text(sum(fence["east"]) / 2, 2600, "забор", fontsize=5, ha="center", color=INK)
dim(ax, (W, 250), (fence["east"][0], 250), 0.01, f"{round(fence['east'][0] - W)}")
dim(ax, (OUT + 250, FLOOR), (OUT + 250, FLOOR + zone["ceiling"]), 0.01, f"{round(zone['ceiling'])}")
if zone.get("steam_ceiling"):
    sx = steam["x"][0] + 350
    dim(
        ax,
        (sx, FLOOR),
        (sx, FLOOR + zone["steam_ceiling"]),
        0.01,
        f"{round(zone['steam_ceiling'])}",
    )
for z in (0.0, FLOOR, FLOOR + zone["ceiling"], TOP):
    ax.plot([-1650, -1150], [z, z], color=INK, lw=0.4)
    ax.text(-1650, z + 40, level(z), fontsize=6, ha="left", va="bottom", color=INK)


# --- tables
def volume(p: dict) -> float:
    q = p["poly"]
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, q[1:] + q[:1], strict=True))) / 2
    return area * (p["y1"] - p["y0"]) / 1e9


def total(group: str, mat: str | None = None, element: str | None = None) -> float:
    return sum(
        volume(p)
        for p in parts
        if p["group"] == group
        and not p.get("render_only")
        and mat in (None, p["mat"])
        and element in (None, p["element"])
    )


openings = {(p["element"]) for p in parts if p["group"] == "Окна и двери"}
rows = [("№", "Помещение", "Размер, м", "Площадь, м²", "Пол")]
for r in sorted(zone["rooms"], key=lambda q: q["n"]):
    size = f"{num((r['x'][1] - r['x'][0]) / 1000)} × {num((r['y'][1] - r['y'][0]) / 1000)}"
    rows.append((str(r["n"]), r["name"], size, num(r["area"], 1), r["floor"]))
rows.append(("", "Всего в чистоте", "", num(sum(r["area"] for r in zone["rooms"]), 1), ""))
ax = fig.add_axes((180 / PAGE[0], 24 / PAGE[1], 118 / PAGE[0], 60 / PAGE[1]))
ax.axis("off")
ax.set_title("Помещения", fontsize=9, fontweight="bold", loc="left", color=INK)
t = ax.table(
    cellText=rows, loc="upper left", cellLoc="left", colWidths=[0.07, 0.33, 0.24, 0.18, 0.18]
)
t.auto_set_font_size(False)
t.set_fontsize(6)
t.scale(1, 1.2)
slab = sum(
    (span(p)[1] - span(p)[0]) * (span(p)[3] - span(p)[2]) / 1e6
    for p in parts
    if p["element"].startswith("Плита кровли и навеса")
    and not p.get("render_only")
    and span(p)[1] - span(p)[0] > 100
)
counts = [
    ("Площадь застройки", f"{num(W * L / 1e6, 1)} м²"),
    ("Наружные стены 300 до верха плиты", f"{num(total('Стены') / 0.3, 1)} м²"),
    ("Перегородки 100", f"{num(total('Перегородки') / 0.1, 1)} м²"),
    (
        "Плоская кровля в парапете",
        f"{num(total('Крыша', 'membrane') / (roof['surface'] - FLOOR - zone['ceiling']) * 1000, 1)} м²",
    ),
    ("Плита навеса: вход и терраса", f"{num(slab, 1)} м²"),
    ("Потолок", f"{num(total('Потолок') / 0.02, 1)} м²"),
    (
        "Полы: плитка / доска",
        f"{num(total('Полы', 'tile') / 0.01, 1)} / {num((total('Полы', 'wood_floor') + total('Полы', 'wood_light')) / 0.01, 1)} м²",
    ),
    ("Настил: у входа и терраса", f"{num(total('Вокруг', 'deck') / (FLOOR / 1000), 1)} м²"),
    ("Плита пола с цоколем 490", f"{num(total('Фундамент'), 1)} м³"),
    (
        "Окна / двери",
        f"{sum(1 for n in openings if n.startswith('Окно'))} / {sum(1 for n in openings if not n.startswith('Окно'))} шт.",
    ),
]
ax = fig.add_axes((326 / PAGE[0], 100 / PAGE[1], 86 / PAGE[0], 86 / PAGE[1]))
ax.axis("off")
ax.set_title("Объёмы по модели (без цен)", fontsize=9, fontweight="bold", loc="left", color=INK)
t = ax.table(cellText=counts, loc="upper left", cellLoc="left", colWidths=[0.72, 0.28])
t.auto_set_font_size(False)
t.set_fontsize(5.6)
t.scale(1, 1.25)
notes = [
    "Правило фасада: одна плита кровли над блоком, входом",
    "и террасой (край 400, верх +3,000, низ +2,600); все проёмы",
    "от пола до плиты; к бассейну где отдыхают — стекло,",
    "где служебное — рейка; цвета старого дома.",
    "Парная за утеплёнными перегородками, без наружного стекла",
    "и двери: 2,2 × 2,1 м, потолок 2,3 м, до 5 человек.",
    "Печь слева от входа в парную, топка — с террасы, сквозь",
    "северную стену. Бочка в углу заборов, дрова за задней стеной.",
    "Принято без вашего слова: материалы, печь, бочка и мебель",
    "не выбраны; дымоход — для дровяной печи.",
    "Несущие конструкции, навес, печь с дымоходом и электрику",
    "парной проверяет инженер: лист их не удостоверяет.",
]
fig.text(
    304 / PAGE[0], 88 / PAGE[1], "\n".join(notes), fontsize=6, va="top", color=INK, linespacing=1.4
)

fig.add_artist(
    plt.Line2D([10 / PAGE[0], 410 / PAGE[0]], [16 / PAGE[1], 16 / PAGE[1]], color=INK, lw=0.6)
)
fig.text(
    12 / PAGE[0],
    8 / PAGE[1],
    f"{zone['title']} · эскиз · ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА",
    fontsize=9,
    fontweight="bold",
    color=INK,
)
fig.text(
    408 / PAGE[0],
    8 / PAGE[1],
    f"Отметки от чистого пола старого дома · размеры в мм · {sys.argv[3] if len(sys.argv) > 3 else ''}",
    fontsize=7,
    ha="right",
    color=INK,
)
fig.savefig(sys.argv[2])
if sys.argv[2].endswith(".pdf"):
    fig.savefig(sys.argv[2][:-4] + ".png", dpi=130)
