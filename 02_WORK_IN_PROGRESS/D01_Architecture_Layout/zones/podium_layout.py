"""Two layouts of the zone «Лестничный подиум», in one picture, to choose from.

The zone joins the veranda of the old house, the pool's terrace and the sauna; all three
stand at the clean floor of the house, 500 mm above the ground. What stands there already
(the veranda, the south platform of the sauna with its own steps and railing, the drain
well) is drawn as it is in the model of the plot and is not moved. Lengths in mm.
Run with the CAD runtime Python: python podium_layout.py <out.png>
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).parent))
import pool_complex as pool
from pool_layout import DECK, GREY, INK, PODIUM, RED, VERANDA, WATER, dim, rect, text

# read from the bodies of the plot's model, 27.12
GARDEN_DOOR = (21740.0, 23059.0)  # the open bay of the veranda's north side
WEST_DOOR = (10488.0, 11918.0)  # the open bay of its west side, towards the driveway
PLATFORM = (24140.0, 15550.0, 29800.0, 16800.0)  # the sauna's south platform
SAUNA_STEPS = (26140.0, 14950.0, 27640.0, 15550.0)  # its own steps, 3 risers of 167
WELL = (24940.0, 14450.0, 25540.0, 15050.0)  # the drain well, its lid at −0.450
BED = (28900.0, 9600.0, 29840.0, 13700.0)  # lavender along the fence

RISERS, TREAD = 3, 350.0  # 500 mm in 3 risers of 167, as the sauna's; a deeper tread
RUN = (RISERS - 1) * TREAD
STONE, STEP, GROUND, YARD = "#efe6d2", "#dccba6", "#e3efd9", "#e2e0da"
NEW = "#2e7d32"


def steps(ax, box, down):  # noqa: ANN001, ANN201
    """The treads of a flight; `down` is the side it goes down to: w, e or s."""
    x0, y0, x1, y1 = box
    for i in range(RISERS - 1):
        a, b = i * TREAD, (i + 1) * TREAD
        if down == "w":
            tread = (x1 - b, y0, x1 - a, y1)
        elif down == "e":
            tread = (x0 + a, y0, x0 + b, y1)
        else:
            tread = (x0, y1 - b, x1, y1 - a)
        rect(ax, tread, fc=STEP, ec=INK, lw=0.7)
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    tip, tail = {
        "w": ((x0 - 250, my), (x1 + 250, my)),
        "e": ((x1 + 250, my), (x0 - 250, my)),
        "s": ((mx, y0 - 250), (mx, y1 + 250)),
    }[down]
    ax.annotate("", tip, tail, arrowprops={"arrowstyle": "->", "color": INK, "lw": 0.9})


def around(ax):  # noqa: ANN001, ANN201
    rect(ax, (15200, 9500, 29900, 18200), fc=GROUND, ec="none")
    rect(ax, (15200, 9500, 26175, 10408), fc="#cfcfcf", ec=INK, lw=0.8)
    text(ax, 20800, 9900, "Старый дом", color="#333", fontsize=8)
    rect(ax, BED, fc="#cdbfdc", ec=GREY, lw=0.4)
    text(ax, 29370, 11600, "лаванда у забора", rotation=90, fontsize=6, color="#555")
    rect(ax, (16140, 16800, 24140, 18200), fc=DECK, ec=GREY, lw=0.5)
    x0, y0 = pool.X0 + pool.U0, pool.Y0 + pool.V0
    rect(ax, (x0, y0, pool.X0 + pool.U1, 18200), fc=WATER, ec=INK, lw=0.8)
    text(ax, 19900, 17880, "бассейн", fontsize=8)
    rect(ax, (24140, 16800, 29800, 18200), fc="#d9b48f", ec=GREY, lw=0.5)
    rect(ax, (24940, 16800, 28940, 18200), fc="#cfcfcf", ec=INK, lw=0.8)
    text(ax, 26940, 17500, "Сауна и хозблок", fontsize=8, color="#333")
    ax.plot([29950, 29950], [9500, 18200], color=GREY, lw=3)
    rect(ax, VERANDA, fc="#e4e8ea", ec=INK, lw=1.0)
    text(ax, 22300, 11900, "Веранда · пол ±0,000", fontsize=8.5, color="#333")


def standing(ax, buried=False):  # noqa: ANN001, ANN201
    """The sauna's platform with its steps and railing, and the drain well."""
    rect(ax, PLATFORM, fc="#d9b48f", ec=INK, lw=0.8)
    text(ax, 28700, 16150, "площадка сауны\n±0,000", fontsize=6.5, color="#333")
    colour = RED if buried else INK
    for y in (14950, 15250):
        rect(ax, (26140, y, 27640, y + 300), fc="none" if buried else "#c99f77", ec=colour, lw=0.8, ls="--" if buried else "-")  # fmt: skip
    for xs, ys in (((24140, 24140), (15550, 16790)), ((24140, 26140), (15570, 15570)), ((27640, 29760), (15570, 15570))):  # fmt: skip
        ax.plot(xs, ys, color=colour, lw=2.2)
    rect(ax, WELL, fc="white", ec=colour, lw=0.9, ls="--" if buried else "-")
    text(ax, 25240, 14750, "дренаж.\nколодец", fontsize=5.5, color=colour)


def doors(ax):  # noqa: ANN001, ANN201
    ax.plot(GARDEN_DOOR, [VERANDA[3]] * 2, color="#2e7d9a", lw=4)
    ax.plot([VERANDA[0]] * 2, WEST_DOOR, color="#2e7d9a", lw=4)
    mid = sum(GARDEN_DOOR) / 2
    ax.annotate("", (mid, 16650), (mid, 14000), arrowprops={"arrowstyle": "->", "color": "#2e7d9a", "lw": 1.2})  # fmt: skip
    text(ax, mid - 110, 14350, "выход с веранды", fontsize=6.5, color="#2e7d9a", ha="right")
    # the door towards the driveway: what a landing and a flight need lies outside the zone
    y0, y1 = 10908.0, 11918.0
    land = (VERANDA[0] - 900, y0, VERANDA[0], y1)
    rect(ax, (land[0] - RUN, y0, land[2], y1), fc="none", ec=NEW, lw=1.1, ls="--")
    for i in range(RISERS - 1):
        ax.plot([land[0] - i * TREAD] * 2, [y0, y1], color=NEW, lw=0.8, ls="--")
    text(ax, 16650, 12400, "дверь к навесу: крыльцу\nнужно 1,6 м, зона даёт 0,3 м", fontsize=6.5, color=NEW)  # fmt: skip


def outline(ax):  # noqa: ANN001, ANN201
    rect(ax, PODIUM, fc="none", ec=RED, lw=1.2, ls="--")


def frame(ax, title):  # noqa: ANN001, ANN201
    ax.set_xlim(14900, 30100)
    ax.set_ylim(9400, 18300)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(title, fontsize=10.5, weight="bold", loc="left")


def option_a(ax):  # noqa: ANN001, ANN201
    around(ax)
    rect(ax, (18125 + RUN, 13908, 28940, 16800), fc=STONE, ec=INK, lw=0.8)
    rect(ax, (26175, 10408 + RUN, 28940, 13908), fc=STONE, ec=INK, lw=0.8)
    rect(ax, (26190, 13800, 28925, 14000), fc=STONE, ec="none")
    steps(ax, (18125, 13908, 18125 + RUN, 16800), "w")
    steps(ax, (26175, 10408, 28940, 10408 + RUN), "s")
    standing(ax, buried=True)
    doors(ax)
    outline(ax)
    text(ax, 20950, 15900, "подиум ±0,000", fontsize=9, weight="bold")
    text(ax, 27550, 12700, "подиум\n±0,000", fontsize=9, weight="bold")
    text(ax, 28000, 14600, "ступени и ограждение\nсауны — лишние", fontsize=6.5, color=RED, ha="center")  # fmt: skip
    dim(ax, 13908, 16800, 19250, "y", 1)
    dim(ax, 18125, 28940, 17050, "x", 1)
    dim(ax, 26175, 28940, 11700, "x", 1)
    frame(ax, "Вариант А · вся зона на уровне пола дома, буквой «Г» вокруг веранды")


def option_b(ax):  # noqa: ANN001, ANN201
    around(ax)
    rect(ax, (24140, 10408, 28940, 15550), fc=YARD, ec=GREY, lw=0.6)
    rect(ax, (24130, 10408, 26175, 13908), fc="#e4e8ea", ec="none")
    rect(ax, VERANDA, fc="none", ec=INK, lw=1.0)
    rect(ax, (18125 + RUN, 13908, 24140, 16800), fc=STONE, ec=INK, lw=0.8)
    steps(ax, (18125, 13908, 18125 + RUN, 16800), "w")
    steps(ax, (24140 - RUN, 13908, 24140, 15550), "e")  # let into the podium: 0.8 m to the well
    standing(ax)
    doors(ax)
    outline(ax)
    text(ax, 20950, 15900, "подиум ±0,000", fontsize=9, weight="bold")
    text(ax, 27550, 12700, "нижний дворик\n−0,500", fontsize=9, weight="bold")
    dim(ax, 13908, 16800, 19250, "y", 1)
    dim(ax, 18125, 24140, 17050, "x", 1)
    dim(ax, 13908, 15550, 24380, "y", 1)
    dim(ax, 26175, 28940, 11700, "x", 1)
    frame(ax, "Вариант Б · подиум между верандой и бассейном, у сауны — нижний дворик (рекомендую)")


def section(ax, low):  # noqa: ANN001, ANN201
    """West to east through the podium at y = 14600, heights ×1."""
    rect(ax, (15200, -350, 29900, 0), fc="#cfc6b4", ec="none")

    end = 24140 - RUN if low else 28940
    rect(ax, (18125 + RUN, 0, end, 500), fc=STONE, ec=INK, lw=0.8)
    for i in range(RISERS - 1):
        top = 500 - (i + 1) * 500 / RISERS
        rect(ax, (18125 + RUN - (i + 1) * TREAD, 0, 18125 + RUN - i * TREAD, top), fc=STEP, ec=INK, lw=0.6)  # fmt: skip
        if low:
            rect(ax, (end + i * TREAD, 0, end + (i + 1) * TREAD, top), fc=STEP, ec=INK, lw=0.6)
    text(ax, 21400, 250, "подиум ±0,000", fontsize=7.5)
    text(ax, 16600, 200, "газон −0,500", fontsize=7)
    if low:
        text(ax, 27400, 200, "нижний дворик −0,500", fontsize=7)
    else:
        text(ax, 29600, 200, "забор", fontsize=6.5)
    ax.plot([29950, 29950], [0, 900], color=GREY, lw=3)
    ax.set_xlim(14900, 30100)
    ax.set_ylim(-400, 1000)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Разрез с запада на восток, у веранды", fontsize=8, loc="left", color="#444")


def words(ax, lines):  # noqa: ANN001, ANN201
    ax.axis("off")
    ax.text(0.02, 1.0, lines, ha="left", va="top", fontsize=8.6, linespacing=1.5)


def main(out: str) -> None:
    fig = plt.figure(figsize=(17.5, 9.4), dpi=150)
    grid = fig.add_gridspec(3, 2, height_ratios=(8.9, 1.4, 1.6), left=0.01, right=0.99, top=0.92, bottom=0.075, hspace=0.08, wspace=0.02)  # fmt: skip
    option_a(fig.add_subplot(grid[0, 0]))
    option_b(fig.add_subplot(grid[0, 1]))
    section(fig.add_subplot(grid[1, 0]), low=False)
    section(fig.add_subplot(grid[1, 1]), low=True)
    words(
        fig.add_subplot(grid[2, 0]),
        "За: с веранды, от бассейна и от сауны всё на одном уровне; сход и к газону, и в восточный сад.\n"
        "Против: 1,5 м ступеней сауны уходят под подиум, а её ограждение встаёт поперёк ровного пола —\n"
        "      ваш файл сауны пришлось бы менять; крышку дренажного колодца поднимать на 0,5 м;\n"
        "      камня и бетона вдвое больше: 35 м² против 17,4 м².",
    )
    words(
        fig.add_subplot(grid[2, 1]),
        "За: сауна остаётся как в вашем файле — её ступени и ограждение работают, колодец открыт;\n"
        "      к хозблоку можно подойти с восточной стороны, не проходя мимо бассейна;\n"
        "      вдвое меньше камня и бетона: 17,4 м² против 35 м².\n"
        "Против: с веранды в сауну — через край террасы бассейна (проход 1,5 м) или по ступеням вниз и вверх.",
    )
    fig.suptitle(
        "Лестничный подиум · планировка на выбор · размеры в мм · веранда, сауна и бассейн не сдвинуты",
        fontsize=12, weight="bold", x=0.02, ha="left",
    )  # fmt: skip
    fig.text(
        0.02, 0.012,
        "Что общего [ДОПУЩЕНИЕ]: ступени — 3 подъёма по 167 мм, как у сауны, проступь 350 мм; широкий сход на газон "
        "к новому дому во всю глубину подиума (2,9 м). Перепад 0,5 м ограждения не требует, поручень на трёх подъёмах тоже.\n"
        "Красный пунктир — ваша зона. Синее — открытые проёмы веранды. Зелёный пунктир — крыльцо у двери к навесу: "
        "площадка 0,9 м и ступени выходят за зону на 1,3 м к западу; без вашего слова не добавляю.",
        fontsize=8, ha="left", va="bottom",
    )  # fmt: skip
    fig.savefig(out)


if __name__ == "__main__":
    main(sys.argv[1])
