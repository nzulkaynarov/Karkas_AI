"""First layouts of the zone «Бассейный комплекс»: two options in one picture, to choose from.

Lengths in mm, in the frame of the plot (x east, y north). Nothing of the neighbours is moved:
the owner's zones, the sauna with its decking strip and the veranda are drawn where they stand.
Run with the CAD runtime Python: python pool_layout.py <out.png>
"""

from __future__ import annotations

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Rectangle

ZONE = (16140.0, 16800.0, 24140.0, 24800.0)  # the owner's zone of the pool complex
KITCHEN = (16140.0, 24800.0, 24140.0, 27700.0)  # the owner's zone of the summer kitchen
PODIUM = (18125.0, 10408.0, 28940.0, 16800.0)  # the owner's zone of the stair podium
VERANDA = (18425.0, 10408.0, 26175.0, 13908.0)
VERANDA_DOOR = (20222.0, 21710.0)  # the sliding door to the garden, along x
STRIP = (24140.0, 16800.0, 24940.0, 24800.0)  # the sauna's decking strip, as built in its file
SAUNA = (24940.0, 16800.0, 28940.0, 24800.0)
#: The sauna's west face, along y: what looks at the pool.
FACE = (
    (17300.0, 18300.0, "окно хозблока", "frost"),
    (18700.0, 19700.0, "окно санузла", "frost"),
    (19900.0, 21100.0, "витраж холла", "glass"),
    (21100.0, 22300.0, "вход в сауну", "door"),
    (22400.0, 24500.0, "витраж галереи", "glass"),
)
POOL = (3500.0, 7000.0)  # the basin of the earlier concept
WATER, DECK, INK, RED, GREY = "#bfe0ee", "#efe3d0", "#222222", "#c0392b", "#8a8a8a"


def rect(ax, box, **kw):  # noqa: ANN001, ANN003, ANN201
    x0, y0, x1, y1 = box
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, **kw))


def text(ax, x, y, s, **kw):  # noqa: ANN001, ANN003, ANN201
    kw.setdefault("ha", "center")
    kw.setdefault("va", "center")
    kw.setdefault("fontsize", 7.5)
    ax.text(x, y, s, **kw)


def dim(ax, a, b, at, along="x", side=1):  # noqa: ANN001, ANN201
    """A size line between a and b at the level `at`, with its number."""
    n = f"{abs(b - a):.0f}"
    if along == "x":
        ax.plot([a, b], [at, at], color=INK, lw=0.5)
        for v in (a, b):
            ax.plot([v - 60, v + 60], [at - 60, at + 60], color=INK, lw=0.8)
        text(ax, (a + b) / 2, at + side * 130, n, fontsize=6.5)
    else:
        ax.plot([at, at], [a, b], color=INK, lw=0.5)
        for v in (a, b):
            ax.plot([at - 60, at + 60], [v - 60, v + 60], color=INK, lw=0.8)
        text(ax, at + side * 130, (a + b) / 2, n, fontsize=6.5, rotation=90)


def lounger(ax, x, y, along="y"):  # noqa: ANN001, ANN201
    w, long = (700.0, 2000.0) if along == "y" else (2000.0, 700.0)
    rect(ax, (x, y, x + w, y + long), fc="white", ec=GREY, lw=0.7)


def around(ax):  # noqa: ANN001, ANN201
    """What stands around the zone, the same in every option."""
    rect(ax, (15000, 13200, 29300, 28300), fc="#e3efd9", ec="none")  # lawn
    rect(ax, ZONE, fc=DECK, ec="none")  # the platform of the zone, level with the house floor
    rect(ax, PODIUM, fc="#e9e6e0", ec=GREY, lw=0.6, ls="--")
    text(ax, 24600, 15400, "Лестничный подиум (зона владельца)\nуровень 0,000", color="#555")
    rect(ax, (VERANDA[0], 13200, VERANDA[2], VERANDA[3]), fc="#d8d8d8", ec=INK, lw=0.8)
    text(ax, 24300, 13550, "Веранда старого дома", color="#444")
    ax.plot(VERANDA_DOOR, [VERANDA[3]] * 2, color="#2e7d9a", lw=3)
    mid = sum(VERANDA_DOOR) / 2
    ax.annotate("", (mid, 16650), (mid, 14000), arrowprops={"arrowstyle": "->", "color": RED})
    text(ax, mid + 80, 14700, "выход с веранды", color=RED, ha="left", fontsize=6.5)
    rect(ax, KITCHEN, fc="#f4ecd9", ec=GREY, lw=0.6, ls="--")
    text(ax, 20140, 26250, "Летняя кухня с мангалом (зона владельца, 8000 × 2900)", color="#555")
    rect(ax, STRIP, fc=DECK, ec=GREY, lw=0.5, hatch="||||")
    text(ax, 24540, 23600, "настил сауны 800", rotation=90, fontsize=6, color="#555")
    rect(ax, SAUNA, fc="#cfcfcf", ec=INK, lw=0.8)
    text(ax, 26940, 20800, "Сауна и хозблок\n(стоит по своему файлу)", color="#333")
    tone = {"frost": "#9fb7c4", "glass": "#2e7d9a", "door": RED}
    for a, b, name, kind in FACE:
        ax.plot([SAUNA[0]] * 2, [a, b], color=tone[kind], lw=3.5, solid_capstyle="butt")
        text(ax, SAUNA[0] + 150, (a + b) / 2, name, ha="left", fontsize=6, color="#333")
    rect(ax, (28940, 16800, 29800, 22140), fc="#bdbdbd", ec=GREY, lw=0.5)  # the roof stair
    ax.plot([15000, 29900], [28000, 28000], color=GREY, lw=3)
    text(ax, 22000, 28150, "забор", color=GREY, fontsize=6.5)
    ax.plot([29950, 29950], [13200, 28000], color=GREY, lw=3)
    ax.annotate("", (15600, 27600), (15600, 26300), arrowprops={"arrowstyle": "-|>", "color": INK})
    text(ax, 15600, 27800, "С", fontsize=10, weight="bold")


def basin(ax, box, steps, roller, skimmers, lights):  # noqa: ANN001, ANN201
    x0, y0, x1, y1 = box
    rect(ax, (x0 - 300, y0 - 300, x1 + 300, y1 + 300), fc="#f7f3ea", ec=GREY, lw=0.5)  # coping
    rect(ax, box, fc=WATER, ec=INK, lw=1.0)
    for a in steps:
        ax.add_patch(Polygon(a, closed=True, fc="#dbeef6", ec="#5b8ea3", lw=0.6))
    rect(ax, roller, fc="#c9c2b4", ec=INK, lw=0.6)
    for sx, sy in skimmers:
        rect(ax, (sx - 150, sy - 100, sx + 150, sy + 100), fc="white", ec=INK, lw=0.6)
    for lx, ly in lights:
        ax.plot(lx, ly, marker="o", ms=3, mfc="#ffd54f", mec=INK, mew=0.4)


def frame(ax, title):  # noqa: ANN001, ANN201
    ax.set_xlim(15000, 30100)
    ax.set_ylim(13200, 28400)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(title, fontsize=10.5, weight="bold", loc="left")


def notes(ax, words):  # noqa: ANN001, ANN201
    """What speaks for the option and against it, under its plan."""
    ax.text(0.01, -0.01, words, transform=ax.transAxes, ha="left", va="top", fontsize=8.5,
            linespacing=1.5)  # fmt: skip


def outline(ax):  # noqa: ANN001, ANN201
    rect(ax, ZONE, fc="none", ec=RED, lw=1.1, ls="--")
    dim(ax, ZONE[0], ZONE[2], ZONE[1] - 900, "x", -1)
    dim(ax, ZONE[1], ZONE[3], ZONE[0] - 500, "y", -1)


def option_a(ax):  # noqa: ANN001, ANN201
    """The long side along the sauna: the veranda looks at the end with the steps."""
    frame(ax, "Вариант А · чаша вдоль сауны (как в прежнем замысле)")
    around(ax)
    x0, y0 = ZONE[0] + 3600, ZONE[1] + 300
    box = (x0, y0, x0 + POOL[0], y0 + POOL[1])
    steps = [[(x0, y0 + 300 * i), (box[2], y0 + 300 * i), (box[2], y0 + 300 * (i + 1)),
              (x0, y0 + 300 * (i + 1))] for i in range(4)]  # fmt: skip
    basin(
        ax, box, steps, (x0 - 100, box[3] + 20, box[2] + 100, box[3] + 280),
        [(box[2], y0 + 2500), (box[2], y0 + 5200)],
        [(x0 + 60, y0 + 2300), (x0 + 60, y0 + 4700)],
    )  # fmt: skip
    text(
        ax,
        (box[0] + box[2]) / 2,
        y0 + 3900,
        "Чаша 3500 × 7000\nвода 1,40 м\n[ДОПУЩЕНИЕ]",
        fontsize=8,
    )
    text(ax, (box[0] + box[2]) / 2, y0 + 600, "ступени", fontsize=6.5, color="#356")
    text(ax, box[2] + 430, box[3] + 150, "ролета\nпокрытия", fontsize=5.5, ha="left")
    for i in range(3):
        lounger(ax, ZONE[0] + 500 + i * 950, ZONE[1] + 3400)
    text(ax, ZONE[0] + 1800, ZONE[1] + 6200, "Настил для отдыха\n3,3 м", fontsize=8)
    outline(ax)
    dim(ax, ZONE[0], box[0] - 300, ZONE[1] + 2300, "x")
    dim(ax, box[2], ZONE[2], ZONE[1] + 1500, "x")
    dim(ax, box[2], SAUNA[0], ZONE[1] + 7650, "x")
    dim(ax, box[3], ZONE[3], box[0] + 1750, "y")
    dim(ax, box[0], box[2], box[1] + 5600, "x")
    dim(ax, box[1], box[3], box[0] + 600, "y")
    notes(
        ax,
        "+ ось «веранда — ступени в воду»; из сауны до воды два шага;"
        " слева от воды настил 3,3 м с вечерним солнцем\n"
        "− от воды до зоны кухни и мангала 700 мм: тесно и небезопасно у огня\n"
        "− настил идёт полосой вдоль чаши: стол рядом с кухней не встаёт",
    )


def option_b(ax):  # noqa: ANN001, ANN201
    """The long side across: a wide deck between the water and the summer kitchen."""
    frame(ax, "Вариант Б · чаша поперёк, настил между водой и кухней (советую)")
    around(ax)
    x0, y0 = ZONE[0] + 300, ZONE[1] + 700
    box = (x0, y0, x0 + POOL[1], y0 + POOL[0])
    steps = [[(box[2] - 300 * (i + 1), y0), (box[2] - 300 * i, y0), (box[2] - 300 * i, box[3]),
              (box[2] - 300 * (i + 1), box[3])] for i in range(4)]  # fmt: skip
    basin(
        ax, box, steps, (x0 - 280, y0 - 100, x0 - 20, box[3] + 100),
        [(x0 + 2000, y0), (x0 + 4600, y0)],
        [(x0 + 1800, box[3] - 60), (x0 + 4200, box[3] - 60)],
    )  # fmt: skip
    text(ax, x0 + 2900, y0 + 1750, "Чаша 7000 × 3500\nвода 1,40 м [ДОПУЩЕНИЕ]", fontsize=8)
    text(ax, box[2] - 600, y0 + 1750, "ступени", fontsize=6.5, color="#356", rotation=90)
    text(ax, x0 + 150, box[3] + 420, "ролета покрытия", fontsize=5.5, ha="left")
    for i in range(4):
        lounger(ax, ZONE[0] + 500 + i * 950, box[3] + 900)
    rect(
        ax,
        (ZONE[0] + 4900, box[3] + 1500, ZONE[0] + 6900, box[3] + 2500),
        fc="white",
        ec=GREY,
        lw=0.7,
    )
    text(ax, ZONE[0] + 5900, box[3] + 2000, "стол", fontsize=6.5, color="#555")
    text(
        ax,
        ZONE[0] + 4000,
        ZONE[3] - 350,
        "Настил для отдыха и стола, 3,8 м: между водой и кухней",
        fontsize=8,
    )
    outline(ax)
    dim(ax, box[3], ZONE[3], ZONE[0] + 4500, "y")
    dim(ax, ZONE[1], box[1], ZONE[0] + 3200, "y")
    dim(ax, box[2], SAUNA[0], box[1] + 500, "x")
    dim(ax, box[0], box[2], box[1] + 1000, "x")
    dim(ax, box[1], box[3], box[0] + 900, "y")
    notes(
        ax,
        "+ между водой и мангалом 3,8 м настила: лежаки, стол, дети не у огня;"
        " вход в сауну выходит на настил, а не к воде\n"
        "+ с веранды и из холла сауны вода видна во всю длину\n"
        "− у витража холла до воды 1,5 м: проход есть, мебель там не встаёт",
    )


def main(out: str) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(17.5, 10.4), dpi=170)
    option_a(axes[0])
    option_b(axes[1])
    fig.suptitle(
        "Бассейный комплекс · первый черновик планировки · размеры в мм · "
        "зоны владельца и сауна не сдвинуты",
        fontsize=12, weight="bold", x=0.02, ha="left",
    )  # fmt: skip
    fig.text(
        0.02, 0.008,
        "Общее в обоих вариантах [ДОПУЩЕНИЕ]: чаша 3,5 × 7,0 м из прежнего замысла; скиммерная, вода на 100 мм ниже "
        "борта; глубина воды 1,40 м по всей чаше; ступени во всю ширину торца; автоматическое покрытие-жалюзи "
        "(держит ребёнка, когда закрыто); фильтр и насос — в хозблоке сауны (со слов владельца), до чаши 2–4 м; "
        "настил вровень с полом дома (0,000), на 500 мм выше газона.",
        fontsize=7.5, ha="left", va="bottom", wrap=True,
    )  # fmt: skip
    fig.subplots_adjust(left=0.01, right=0.99, top=0.92, bottom=0.14, wspace=0.02)
    fig.savefig(out)


if __name__ == "__main__":
    main(sys.argv[1])
