"""First layouts of the zone «Летняя кухня с мангалом»: two options in one picture, to choose from.

Lengths in mm, in the frame of the plot (x east, y north). Nothing of the neighbours is moved:
the owner's zones, the sauna with its decking, the fence and the pool of the chosen draft are
drawn where they stand. Run with the CAD runtime Python: python kitchen_layout.py <out.png>
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

sys.path.insert(0, str(Path(__file__).parent))
import pool_complex as pool
from pool_layout import DECK, GREY, INK, RED, WATER, dim, notes, rect, text

ZONE = (16140.0, 24800.0, 24140.0, 27700.0)  # the owner's zone of the summer kitchen
POOL_ZONE = (16140.0, 16800.0, 24140.0, 24800.0)
FENCE = 27900.0  # the inner face of the north fence
STRIP = (24140.0, 16800.0, 24940.0, 27900.0)  # the sauna's decking, as built in its file
SAUNA = (24940.0, 16800.0, 28940.0, 24800.0)
SHOWER = (24940.0, 26900.0, 26040.0, 27900.0)  # the tray of the outdoor shower
STOVE = (26320.0, 24800.0, 27320.0, 25500.0)  # the fenced place where the sauna stove is fired
TUB = (28700.0, 26800.0, 1004.0)  # the sunk tub: centre and radius
CANOPY = (24170.0, 24830.0, 29770.0, 27850.0)  # the sauna's canopy over its terrace
HOT, WET, COLD, DRY, ROOF = "#e8b9a0", "#bcd9e8", "#cfe3c4", "#e6dcc6", "#6d7f8f"
DEPTH = 700.0  # the kitchen line: worktop depth
LINE = ZONE[3] - DEPTH  # its front edge
TABLE = (2400.0, 1000.0)  # a table for eight


def around(ax):  # noqa: ANN001, ANN201
    """What stands around the zone, the same in every option."""
    rect(ax, (15000, 20200, 30100, 28500), fc="#e3efd9", ec="none")  # lawn
    rect(ax, (15000, FENCE, 30100, FENCE + 100), fc="#9a9a9a", ec="none")
    text(ax, 20100, FENCE + 300, "забор участка, за ним сосед", color="#555", fontsize=7)
    rect(ax, (POOL_ZONE[0], 20200, POOL_ZONE[2], POOL_ZONE[3]), fc=DECK, ec="none")
    x0, x1 = POOL_ZONE[0] + pool.U0, POOL_ZONE[0] + pool.U1
    y1 = POOL_ZONE[1] + pool.V1
    rect(ax, (x0 - 300, 20200, x1 + 300, y1 + 300), fc="#f7f3ea", ec=GREY, lw=0.5)
    rect(ax, (x0, 20200, x1, y1), fc=WATER, ec=INK, lw=1.0)
    text(ax, (x0 + x1) / 2, 20600, "бассейн, вариант Б", fontsize=7.5)
    rect(ax, STRIP, fc="#d9b48f", ec=GREY, lw=0.5)
    text(ax, 24540, 23000, "настил сауны", rotation=90, fontsize=6.5)
    rect(ax, (STRIP[2], ZONE[1], 29800, FENCE), fc="#d9b48f", ec=GREY, lw=0.5)
    rect(ax, SAUNA, fc="#d8d8d8", ec=INK, lw=1.0)
    text(ax, 26940, 22600, "Сауна и хозблок", fontsize=8)
    rect(ax, SHOWER, fc="white", ec=INK, lw=0.6)
    text(ax, 25490, 27400, "уличный\nдуш", fontsize=6)
    rect(ax, STOVE, fc="#f0d0c0", ec=INK, lw=0.6)
    text(ax, 26820, 25150, "топка\nпечи", fontsize=6)
    ax.add_patch(Circle(TUB[:2], TUB[2], fc="#c9e2ea", ec=INK, lw=0.6))
    text(ax, TUB[0], TUB[1], "бочка", fontsize=6)
    rect(ax, CANOPY, fc="none", ec=ROOF, lw=0.9, ls=(0, (6, 3)))
    text(ax, 28300, 25300, "навес сауны\n(кромка 3,10 м)", fontsize=6, color=ROOF)
    text(ax, 15250, 26200, "газон", rotation=90, color="#557a45", fontsize=7.5)
    text(ax, 15400, 22300, "зона «Новый дом\nс мансардой»", rotation=90, color="#777", fontsize=6.5)
    rect(ax, ZONE, fc="#f2ece0", ec=RED, lw=1.1, ls="--")


def unit(ax, x0, x1, colour, words, y0=LINE, y1=ZONE[3]):  # noqa: ANN001, ANN201
    rect(ax, (x0, y0, x1, y1), fc=colour, ec=INK, lw=0.7)
    text(ax, (x0 + x1) / 2, (y0 + y1) / 2 - (110 if colour == HOT else 0), words, fontsize=6.3)


def chimney(ax, x):  # noqa: ANN001, ANN201
    ax.add_patch(Circle((x, ZONE[3] - 130), 90, fc="white", ec=INK, lw=0.7))  # the flue


def canopy(ax, x0, x1, at=ZONE[1] + 170):  # noqa: ANN001, ANN201
    rect(ax, (x0, ZONE[1], x1, ZONE[3]), fc=ROOF, alpha=0.13, ec=ROOF, lw=1.0, ls=(0, (6, 3)))
    text(ax, (x0 + x1) / 2, at, "навес на высоте кромки сауны, 3,10 м", fontsize=6.3, color=ROOF)  # fmt: skip


def table(ax, x, y, seats=4):  # noqa: ANN001, ANN201
    rect(ax, (x, y, x + TABLE[0], y + TABLE[1]), fc="#c9a57a", ec=INK, lw=0.7)
    text(ax, x + TABLE[0] / 2, y + TABLE[1] / 2, "стол на 8", fontsize=6.5)
    for k in range(seats):
        cx = x + TABLE[0] * (k + 0.5) / seats
        for cy in (y - 330, y + TABLE[1] + 330):
            rect(ax, (cx - 230, cy - 230, cx + 230, cy + 230), fc="white", ec=GREY, lw=0.6)


def loungers(ax, x, n):  # noqa: ANN001, ANN201
    for k in range(n):
        rect(ax, (x + k * 950, 21900, x + k * 950 + 700, 23900), fc="white", ec=GREY, lw=0.7)


def frame(ax, title):  # noqa: ANN001, ANN201
    dim(ax, ZONE[0], ZONE[2], ZONE[1] - 380, "x", -1)
    dim(ax, ZONE[1], ZONE[3], ZONE[0] - 300, "y", -1)
    ax.set_xlim(15000, 30100)
    ax.set_ylim(20200, 28500)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(title, fontsize=10.5, weight="bold", loc="left")


def option_a(ax):  # noqa: ANN001, ANN201
    around(ax)
    x = ZONE[0]
    canopy(ax, x + 2100, ZONE[2], LINE - 220)
    for wide, colour, words in (
        (1400, HOT, "мангал\n1400"), (700, HOT, "казан"), (1200, DRY, "стол\nразделки"),
        (800, WET, "мойка"), (1200, COLD, "холодильник\nпод столом"), (2700, DRY, "шкафы, посуда,\nподача"),
    ):  # fmt: skip
        unit(ax, x, x + wide, colour, words)
        x += wide
    chimney(ax, ZONE[0] + 700)
    chimney(ax, ZONE[0] + 1750)
    bar = (19000.0, ZONE[1] + 150, 23000.0, ZONE[1] + 750)
    rect(ax, bar, fc=DRY, ec=INK, lw=0.7)
    text(ax, 21000, bar[1] + 300, "барная стойка 4000 × 600", fontsize=6.5)
    for k in range(6):
        ax.add_patch(Circle((19350 + k * 660, bar[1] - 330), 180, fc="white", ec=GREY, lw=0.6))
    dim(ax, bar[3], LINE, 23500, "y", 1)
    table(ax, 20500, 22400)
    loungers(ax, 16700, 3)
    text(ax, 21700, 21650, "стол на террасе бассейна, под открытым небом", fontsize=6.3, color="#555")  # fmt: skip
    frame(ax, "Вариант А · кухня во всю длину забора, барная стойка к бассейну")
    notes(
        ax,
        "За: рабочая линия 8 м — места хватает на всё; повар стоит лицом к бассейну и гостям у стойки;\n"
        "      стойка сама отделяет кухню от мокрой зоны.\n"
        "Против: большой стол остаётся на солнце, ему нужен свой зонт или навес; на террасе бассейна\n"
        "      помещаются три шезлонга, а не четыре; шкафов больше, чем нужно летней кухне.",
    )


def option_b(ax):  # noqa: ANN001, ANN201
    around(ax)
    x = ZONE[0]
    canopy(ax, x + 2100, ZONE[2])
    for wide, colour, words in (
        (1400, HOT, "мангал\n1400"), (700, HOT, "казан"), (900, DRY, "стол\nразделки"),
        (700, WET, "мойка"), (700, COLD, "холод.\nпод\nстолом"),
    ):  # fmt: skip
        unit(ax, x, x + wide, colour, words)
        x += wide
    chimney(ax, ZONE[0] + 700)
    chimney(ax, ZONE[0] + 1750)
    tx, ty = 21140.0, ZONE[1] + 950
    table(ax, tx, ty)
    dim(ax, ty + TABLE[1], ZONE[3], tx + TABLE[0] + 330, "y", 1)
    dim(ax, ZONE[1], ty, tx + TABLE[0] + 330, "y", 1)
    dim(ax, x, tx, LINE - 250, "x", -1)
    dim(ax, ZONE[0], x, LINE - 250, "x", -1)
    loungers(ax, 16700, 4)
    rect(ax, (21000, 22400, 22000, 23400), fc="none", ec=GREY, lw=0.6)
    text(ax, 21500, 22900, "столик", fontsize=6, color="#555")
    frame(ax, "Вариант Б · очаг с запада, стол на восьмерых под навесом у сауны — рекомендую")
    notes(
        ax,
        "За: стол в тени и в трёх шагах от мойки и мангала; дым и жар — в дальнем от сауны углу,\n"
        "      в 6 м от её деревянного настила; терраса бассейна целиком остаётся шезлонгам;\n"
        "      навес продолжает кромку кровли сауны — один фасад на оба объекта.\n"
        "Против: рабочая линия 4,4 м — без запаса под печь или тандыр; стулья северной стороны\n"
        "      стоят в 0,95 м от линии забора.",
    )


def main(out: str) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(17.5, 7.1), dpi=170)
    option_a(axes[0])
    option_b(axes[1])
    fig.suptitle(
        "Летняя кухня с мангалом · первый черновик планировки · размеры в мм · "
        "зоны владельца, сауна и бассейн не сдвинуты",
        fontsize=12, weight="bold", x=0.02, ha="left",
    )  # fmt: skip
    fig.text(
        0.02, 0.012,
        "Общее в обоих вариантах [ДОПУЩЕНИЕ]: пол вровень с террасой бассейна (0,000); мангал на углях 1400 мм и очаг под казан "
        "стоят под открытым небом у западного края,\nнад каждым стальной зонт с трубой выше навеса (кружки на плане); за ними "
        "несгораемая стенка до забора; навес только над мойкой, столами и людьми; глубина столешницы 700, высота 900.\n"
        "Цвета: красноватое — жар, голубое — вода, зелёное — холод, бежевое — столы и шкафы. Газ, если нужен, "
        "проектирует и подписывает лицензированная фирма.\nОткуда обычно дует ветер, я не знаю: если с запада — "
        "очаг ставим зеркально, к сауне не ближе 3 м от её настила.",
        fontsize=7.5, ha="left", va="bottom",
    )  # fmt: skip
    fig.subplots_adjust(left=0.01, right=0.99, top=0.89, bottom=0.25, wspace=0.02)
    fig.savefig(out)


if __name__ == "__main__":
    main(sys.argv[1])
