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
    xs, zs = [q[0] - X0 for q in p["poly"]], [q[1] for q in p["poly"]]
    return min(xs), max(xs), p["y0"] - Y0, p["y1"] - Y0, min(zs), max(zs)


fig = plt.figure(figsize=(PAGE[0] / 25.4, PAGE[1] / 25.4))


def view(
    left: float, bottom: float, x: tuple[float, float], y: tuple[float, float], title: str
) -> plt.Axes:
    """Axes at true scale: `left`, `bottom` in page mm, the ranges in model mm."""
    w, h = (x[1] - x[0]) / SCALE, (y[1] - y[0]) / SCALE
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
            (sum(o["x"]) / 2, o["y"][1] - 250)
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
            xytext=(-1750, o["y"] + 1500),
            fontsize=5.5,
            color="#c0392b",
            arrowprops={"arrowstyle": "-", "color": "#c0392b", "lw": 0.5},
        )

if len(sys.argv) > 4 and sys.argv[4] == "plan":  # the plan alone, to talk the layout over
    fig.savefig(sys.argv[2], dpi=170, bbox_inches="tight", pad_inches=0.15)
    raise SystemExit(0)

# --- facade to the pool: seen from the west, so north is on the left
roof = zone["roof"]
fx = lambda y: L - y  # noqa: E731
ax = view(178, 196, (-500, L + 900), (-300, TOP + 400), "Фасад к бассейну (западный) · 1:50")
ax.add_patch(Rectangle((0, 0), L, FLOOR, fc="#bdbdbd", ec=INK, lw=0.5))
ax.add_patch(
    Rectangle((0, FLOOR), L, roof["west"][0] - FLOOR, fc="#e9d7bf", ec=INK, lw=0.6, hatch="|||")
)
ax.add_patch(
    Rectangle(
        (-300, roof["west"][0]),
        L + 600,
        roof["west"][1] - roof["west"][0],
        fc="#3a3a3a",
        ec=INK,
        lw=0.6,
    )
)
ax.plot([-500, L + 900], [0, 0], color=INK, lw=1.0)
seen: dict[str, list[float]] = {}
for p in parts:
    x0, x1, y0, y1, z0, z1 = span(p)
    if p["group"] == "Окна и двери" and x1 <= OUT:
        b = seen.setdefault(p["element"], [y0, y1, z0, z1])
        b[:] = [min(b[0], y0), max(b[1], y1), min(b[2], z0), max(b[3], z1)]
for name, (y0, y1, z0, z1) in seen.items():
    ax.add_patch(
        Rectangle(
            (fx(y1), z0),
            y1 - y0,
            z1 - z0,
            fc="#4a4f55" if "хозблока" in name else "#cfe6ee",
            ec=INK,
            lw=0.8,
        )
    )
    ax.text(
        fx((y0 + y1) / 2),
        z1 + 70,
        name.split()[-3] + "×" + name.split()[-1],
        fontsize=4.5,
        ha="center",
        color=INK,
    )
for z in (0.0, FLOOR, roof["west"][0], TOP):
    ax.plot([L + 150, L + 650], [z, z], color=INK, lw=0.4)
    ax.text(L + 660, z + 40, level(z), fontsize=6, ha="right", va="bottom", color=INK)
dim(ax, (0, 0), (L, 0), -220)

# --- section across the steam room, seen from the south
steam = next(r for r in zone["rooms"] if r["n"] == 5)
ys = (steam["y"][0] + steam["y"][1]) / 2
ax = view(178, 98, (-1500, W + 1500), (-300, TOP + 400), "Разрез 1–1 по парной (вид с юга) · 1:50")
for p in parts:
    x0, x1, y0, y1, z0, z1 = span(p)
    if y0 <= ys <= y1 and not p.get("render_only") and p["group"] != "Окна и двери":
        fill = {
            "Стены": "#3d3d3d",
            "Крыша": "#3a3a3a",
            "Фундамент": "#bdbdbd",
            "Вокруг": "#e9d7bf",
            "Потолок": "#777777",
        }.get(p["group"], "#d9b98f")
        ax.add_patch(
            Polygon([(q[0] - X0, q[1]) for q in p["poly"]], closed=True, fc=fill, ec=INK, lw=0.4)
        )
ax.plot([-1500, W + 1500], [0, 0], color=INK, lw=1.0)
ax.add_patch(Rectangle((W + 960, 0), 100, 2500, fc="#9a9a9a", ec=INK, lw=0.4))
ax.text(W + 1010, 2600, "забор", fontsize=5, ha="center", color=INK)
dim(ax, (W, 250), (W + 960, 250), 0.01, "960")
dim(ax, (OUT + 150, FLOOR), (OUT + 150, FLOOR + zone["ceiling"]), 0.01, f"{round(zone['ceiling'])}")
for z in (0.0, FLOOR, FLOOR + zone["ceiling"], TOP):
    ax.plot([-1400, -900], [z, z], color=INK, lw=0.4)
    ax.text(-1400, z + 40, level(z), fontsize=6, ha="left", va="bottom", color=INK)
ax.text(
    W / 2,
    TOP + 150,
    "уклон 8° к забору, желоб по восточной стороне",
    fontsize=5,
    ha="center",
    color=INK,
)


# --- tables
def volume(p: dict) -> float:
    q = p["poly"]
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, q[1:] + q[:1], strict=True))) / 2
    return area * (p["y1"] - p["y0"]) / 1e9


def total(group: str, mat: str | None = None) -> float:
    return sum(
        volume(p)
        for p in parts
        if p["group"] == group and not p.get("render_only") and (mat is None or p["mat"] == mat)
    )


openings = {(p["element"]) for p in parts if p["group"] == "Окна и двери"}
rows = [("№", "Помещение", "Размер, м", "Площадь, м²", "Пол")]
for r in zone["rooms"]:
    rows.append(
        (
            str(r["n"]),
            r["name"],
            f"{num((r['x'][1] - r['x'][0]) / 1000)} × {num((r['y'][1] - r['y'][0]) / 1000)}",
            num(r["area"], 1),
            r["floor"],
        )
    )
rows.append(("", "Всего в чистоте", "", num(sum(r["area"] for r in zone["rooms"]), 1), ""))
ax = fig.add_axes((18 / PAGE[0], 22 / PAGE[1], 132 / PAGE[0], 60 / PAGE[1]))
ax.axis("off")
ax.set_title("Помещения", fontsize=9, fontweight="bold", loc="left", color=INK)
t = ax.table(
    cellText=rows, loc="upper left", cellLoc="left", colWidths=[0.07, 0.33, 0.24, 0.18, 0.18]
)
t.auto_set_font_size(False)
t.set_fontsize(6.5)
t.scale(1, 1.25)
slope = math.cos(math.radians(roof["slope_deg"]))
counts = [
    ("Площадь застройки", f"{num(W * L / 1e6, 1)} м²"),
    ("Наружные стены 300 (за вычетом проёмов)", f"{num(total('Стены') / 0.3, 1)} м²"),
    ("Перегородки 100", f"{num(total('Перегородки') / 0.1, 1)} м²"),
    (
        "Кровля, фальц (по скату)",
        f"{num((W + roof['eave_west'] + roof['eave']) * (L + 2 * roof['eave']) / 1e6 / slope, 1)} м²",
    ),
    ("Потолок", f"{num(total('Потолок') / 0.02, 1)} м²"),
    (
        "Полы: плитка / доска",
        f"{num(total('Полы', 'tile') / 0.01, 1)} / {num((total('Полы', 'wood_floor') + total('Полы', 'wood_light')) / 0.01, 1)} м²",
    ),
    ("Плита пола с цоколем 490", f"{num(total('Фундамент'), 1)} м³"),
    (
        "Окна / двери",
        f"{sum(1 for n in openings if n.startswith('Окно'))} / {sum(1 for n in openings if n.startswith('Дверь'))} шт.",
    ),
]
ax = fig.add_axes((326 / PAGE[0], 104 / PAGE[1], 86 / PAGE[0], 78 / PAGE[1]))
ax.axis("off")
ax.set_title("Объёмы по модели (без цен)", fontsize=9, fontweight="bold", loc="left", color=INK)
t = ax.table(cellText=counts, loc="upper left", cellLoc="left", colWidths=[0.72, 0.28])
t.auto_set_font_size(False)
t.set_fontsize(5.6)
t.scale(1, 1.25)
notes = [
    "Принято без вашего слова — поправьте, что не так:",
    "1. Пол на уровне пола старого дома (0,000), земля −0,500.",
    "2. Высота в пределах вашего объёма: верх кровли +3,254.",
    "3. Кровля в один скат к забору; до забора от стены 960 мм.",
    "4. Вход и окна — к бассейну; на забор смотрит одно окно санузла.",
    "5. Материал стен и тип печи не выбраны: от печи зависят",
    "    дымоход и нагрузка на электрический ввод.",
    "6. Настил 800 мм между площадкой бассейна и сауной.",
    "Несущие конструкции, печь с дымоходом и электрику парной",
    "проверяет инженер: лист их не удостоверяет.",
]
fig.text(
    180 / PAGE[0],
    84 / PAGE[1],
    "\n".join(notes),
    fontsize=6.2,
    va="top",
    color=INK,
    linespacing=1.45,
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
