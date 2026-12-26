"""Where the new house stands on the plot: two places in one picture, to choose from.

The house comes as its author's file around a zero of its own; the picture lays its walls,
roof edge, deck, porch and steps (read from the measures of that file) over what stands on
the plot. Lengths in mm, the frame of the plot. Nothing of the plot is moved.
Run with the CAD runtime Python: python house_place.py <takeoff.json> <out.png>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon

sys.path.insert(0, str(Path(__file__).parent))
import pool_complex as pool
from pool_layout import DECK, GREY, INK, RED, WATER, dim, notes, rect, text

ZONE = (6250.0, 16800.0, 15274.0, 24800.0)  # the owner's zone of the new house
POOL = (16140.0, 16800.0, 24140.0, 24800.0)
KITCHEN = (16140.0, 24800.0, 24140.0, 27700.0)
CANOPY = (5304.0, 7822.0, 9704.0, 15028.0)  # the canopy over the driveway
LAWN_SOUTH, FENCE = 15600.0, 27900.0
TREES = (  # trunk x, y and the radius of the crown
    (5000, 17600, 1300), (4300, 20500, 1400), (3450, 22300, 1200), (3300, 25200, 1100),
    (5600, 26500, 1000), (8200, 26800, 800), (10800, 26800, 850), (13400, 26800, 800),
)  # fmt: skip
WALLS, DECKING = "#3a3833", "#d9b48f"


def around(ax):  # noqa: ANN001, ANN201
    rect(ax, (2000, 12300, 25000, 28400), fc="#eeeeea", ec="none")
    rect(ax, (2000, LAWN_SOUTH, 16140, 28400), fc="#e3efd9", ec="none")
    rect(ax, (16140, FENCE - 200, 25000, 28400), fc="#e3efd9", ec="none")
    rect(ax, (2000, FENCE, 25000, FENCE + 100), fc="#9a9a9a", ec="none")
    text(ax, 12000, FENCE + 300, "забор участка", color="#555", fontsize=7)
    rect(ax, (CANOPY[0], 12300, CANOPY[2], CANOPY[3]), fc="#d9d9d9", ec=INK, lw=0.7, hatch="|||")
    text(ax, 7500, 13500, "навес над въездом", fontsize=7.5, bbox={"fc": "white", "ec": "none", "pad": 1.5})  # fmt: skip
    rect(ax, POOL, fc=DECK, ec=GREY, lw=0.5)
    x0, y0 = POOL[0] + pool.U0, POOL[1] + pool.V0
    rect(ax, (x0, y0, POOL[0] + pool.U1, POOL[1] + pool.V1), fc=WATER, ec=INK, lw=0.8)
    text(ax, 20000, 19250, "бассейн", fontsize=8)
    rect(ax, KITCHEN, fc="#f2ece0", ec=GREY, lw=0.5, ls="--")
    text(ax, 20100, 26250, "зона «Летняя кухня с мангалом»", fontsize=7, color="#555")
    rect(ax, (24140, 16800, 25000, FENCE), fc=DECKING, ec=GREY, lw=0.5)
    for x, y, r in TREES:
        ax.add_patch(Circle((x, y), r, fc="#b9d7a6", ec="#6f9a5a", lw=0.6, alpha=0.7))
        ax.add_patch(Circle((x, y), 100, fc="#6b4f3a", ec="none"))
    rect(ax, ZONE, fc="none", ec=RED, lw=1.2, ls="--")
    text(ax, ZONE[0] + 150, ZONE[3] - 250, "зона «Новый дом с мансардой» 9024 × 8000", color=RED, fontsize=7, ha="left")  # fmt: skip


def house(ax, data, dx, dy):  # noqa: ANN001, ANN201
    """The house of the file with its zero at (dx, dy)."""

    def draw(rings, **kw):  # noqa: ANN001, ANN003, ANN202
        for ring in rings:
            ax.add_patch(Polygon([(x + dx, y + dy) for x, y in ring], closed=True, **kw))

    by = {e["name"]: e for e in data["elements"]}
    draw(by["Настил у бассейна"]["shadow"], fc=DECKING, ec=INK, lw=0.6)
    for name in ("Крыльцо котельной", "Ступени входа", "Цветники площадки входа"):
        draw(by[name]["shadow"], fc="#efe6d2", ec=INK, lw=0.6)
    rect(ax, (dx - 4000, dy, dx + 4000, dy + 9500), fc="#f7f4ee", ec="none")
    for e in data["elements"]:
        if e["type"] == "IfcWall" and e["group"] == "Стены первого этажа":
            draw(e["cut"], fc=WALLS, ec=WALLS, lw=0.3)
    draw(by["Кровля"]["shadow"], fc="none", ec=GREY, lw=0.7, ls=(0, (5, 3)))
    text(ax, dx + 1840, dy + 4700, "Новый дом\n8,0 × 9,5 м", fontsize=9, weight="bold")
    text(ax, dx + 4750, dy + 7300, "настил дома", rotation=90, fontsize=6.5)
    text(ax, dx + 1000, dy - 300, "вход", fontsize=6.5)
    text(ax, dx - 4540, dy + 1775, "котельная", rotation=90, fontsize=6)


def frame(ax, title):  # noqa: ANN001, ANN201
    ax.set_xlim(2000, 25000)
    ax.set_ylim(12300, 28400)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(title, fontsize=10.5, weight="bold", loc="left")


def option_a(ax, data):  # noqa: ANN001, ANN201
    around(ax)
    dx, dy = 10640.0, 15300.0
    house(ax, data, dx, dy)
    dim(ax, dy, ZONE[1], 11500, "y", 1)  # the wall south of the zone
    text(ax, 4100, 15160, "от стены до балки навеса 272", fontsize=6.5, bbox={"fc": "white", "ec": "none", "pad": 1})  # fmt: skip
    dim(ax, dx + 4000, POOL[0], dy + 3300, "x", -1)  # the deck reaches the pool
    dim(ax, dx - 5040, ZONE[0], 16000, "x", -1)  # the porch west of the zone
    frame(ax, "Место А · северная стена по северной границе зоны — рекомендую")
    notes(
        ax,
        "За: настил дома встаёт вплотную к террасе бассейна и кончается вместе с ней, у границы летней кухни;\n"
        "      вход смотрит на въезд и навес; деревья, кухня и забор не задеты.\n"
        "Против: дом выходит из зоны на 1,5 м к югу — до балки навеса над въездом остаётся 0,27 м по стене\n"
        "      (свес крыши проходит над навесом); ступени входа и крыльцо котельной тоже вне зоны.",
    )


def option_b(ax, data):  # noqa: ANN001, ANN201
    around(ax)
    dx, dy = 10640.0, 16800.0
    house(ax, data, dx, dy)
    dim(ax, ZONE[3], dy + 9500, 11500, "y", 1)  # the wall north of the zone
    dim(ax, dy + 9500, FENCE, 9000, "y", 1)  # to the fence
    dim(ax, KITCHEN[1], dy + 9500, 16500, "y", 1)  # the deck along the summer kitchen
    frame(ax, "Место Б · южная стена по южной границе зоны")
    notes(
        ax,
        "За: до навеса над въездом 1,8 м, перед входом остаётся площадка.\n"
        "Против: дом выходит из зоны на 1,5 м к северу — три дерева у забора оказываются в 0,5 м от стены,\n"
        "      до забора 1,6 м; настил дома на 1,5 м заходит вдоль летней кухни, вплотную к её западному\n"
        "      краю, где в моём варианте стоит мангал.",
    )


def main(takeoff: str, out: str) -> None:
    data = json.loads(Path(takeoff).read_text(encoding="utf-8"))
    fig, axes = plt.subplots(1, 2, figsize=(17.5, 8.2), dpi=170)
    option_a(axes[0], data)
    option_b(axes[1], data)
    fig.suptitle(
        "Новый дом с мансардой · где дом из вашего файла встаёт на участке · размеры в мм",
        fontsize=12, weight="bold", x=0.02, ha="left",
    )  # fmt: skip
    fig.text(
        0.02, 0.012,
        "Что общего: дом в файле 8,0 × 9,5 м, а зона размечена 9,0 × 8,0 м — по длине дом в зону не помещается на 1,5 м, "
        "поэтому одну сторону приходится выпускать.\nС востока в обоих местах настил дома доходит ровно до границы зоны "
        "бассейна (стена дома в 1,5 м от неё); с запада крыльцо котельной выходит из зоны на 0,65 м.\n"
        "Пунктир вокруг дома — край крыши. Дом не повёрнут: настил в файле назван «у бассейна» и смотрит на восток.",
        fontsize=7.5, ha="left", va="bottom",
    )  # fmt: skip
    fig.subplots_adjust(left=0.01, right=0.99, top=0.90, bottom=0.25, wspace=0.02)
    fig.savefig(out)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
