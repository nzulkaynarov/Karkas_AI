"""The sheets of the draft «Отвод воды и мощение» with the canopies of the same day.

<cad python> water_sheet.py <water.json> <balcony.json> <car_way.json> <out.pdf>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import plot_water as pw
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import FancyArrowPatch, Polygon, Rectangle

INK, GREY, BLUE, RED = "#22262a", "#8a8f94", "#1f6fa8", "#b3402a"
LAWN, HOUSE, DECK, TILE, CONC, NEW = (
    "#e3ecd6",
    "#e4e1da",
    "#e3c9ab",
    "#cfcabf",
    "#b9b9b5",
    "#3d4650",
)
KINDS = {
    "Мощение": TILE, "Отмостка": CONC, "Лотки": BLUE, "Уличный лоток": "#6f9fc4",
}  # fmt: skip


def rect(ax, r, **kw) -> None:  # noqa: ANN001, ANN003
    w, s, e, n = r
    ax.add_patch(Rectangle((w, s), e - w, n - s, **kw))


def text(ax, x, y, t, **kw) -> None:  # noqa: ANN001, ANN003
    kw = {"ha": "center", "va": "center", "fontsize": 7, "color": INK} | kw
    ax.text(x, y, t, **kw)


def dim(ax, a, b, t, off=0.0) -> None:  # noqa: ANN001
    """A size between two points along one axis."""
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="<->", mutation_scale=7, lw=0.7, color=RED, shrinkA=0, shrinkB=0))  # fmt: skip
    x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    up = abs(a[0] - b[0]) < 1
    text(ax, x + (off if up else 0), y + (0 if up else off), t, color=RED, fontsize=7, rotation=90 if up else 0)  # fmt: skip


def shadow(p: dict) -> tuple[float, float, float, float]:
    us = [u for u, _ in p["poly"]]
    if p["axis"] == "y":
        return min(us), p["y0"], max(us), p["y1"]
    return p["y0"], min(us), p["y1"], max(us)


def flow(ax, a, b) -> None:  # noqa: ANN001
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=11, lw=1.6, color=BLUE))


def page(title: str):  # noqa: ANN201
    fig = plt.figure(figsize=(16.54, 11.69))
    fig.text(0.03, 0.965, title, fontsize=15, weight="bold", color=INK)
    fig.text(0.97, 0.967, "ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА · 27.12.2026", fontsize=9, color=RED, ha="right")  # fmt: skip
    return fig


def bare(ax, x0, y0, x1, y1) -> None:  # noqa: ANN001
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("equal")
    ax.axis("off")


def ground(ax) -> None:  # noqa: ANN001
    plot = [(8904, -3000), (8824, 8543), (6524, 8543), (6524, 10368), (5604, 10368), (5604, 14368), (423, 27700), (29900, 27700), (29900, -3000)]  # fmt: skip
    ax.add_patch(Polygon(plot, closed=True, fc=LAWN, ec=INK, lw=1.3))
    for r, name in (
        ((13314, 0, 26175, 10368), "Старый дом"), ((6640, 15300, 14640, 24800), "Новый дом"),
        ((24940, 16800, 28940, 24800), "Сауна\nи хозблок"),
    ):  # fmt: skip
        rect(ax, r, fc=HOUSE, ec=INK, lw=1.2, zorder=3)
        text(ax, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2, name, fontsize=10, zorder=4)
    for r in ((14640, 15260, 29900, 27700), (18725, 13908, 29900, 16800)):
        rect(ax, r, fc=DECK, ec="none")
    rect(ax, (10840, 13908 + 1052, 18725, 15260), fc="#ecd6bd", ec=INK, lw=0.5)
    rect(ax, pw.RAMP, fc="#ecd6bd", ec=INK, lw=0.7)
    text(ax, 27650, 12100, "пандус", fontsize=7)
    rect(ax, (18425, 10368, 26175, 13908), fc="#f1efe9", ec=INK, lw=0.8)
    text(ax, 22300, 12100, "Веранда", fontsize=8)
    text(ax, 21600, 16100, "Подиум", fontsize=8)
    text(ax, 20140, 20800, "Бассейн", fontsize=9)
    text(ax, 20140, 26300, "Летняя кухня", fontsize=9)
    text(ax, 28650, 26800, "Бочка", fontsize=8)


def water(zone: dict) -> object:
    fig = page("Отвод воды и мощение: вся вода идёт с севера на юг, в лоток за забором")
    ax = fig.add_axes((0.02, 0.03, 0.60, 0.92))
    bare(ax, 4000, -4600, 31300, 28300)
    ground(ax)
    for p in zone["parts"]:
        if p["group"] in KINDS and "подготовка" not in p["element"] and "Основание" not in p["element"]:  # fmt: skip
            rect(ax, shadow(p), fc=KINDS[p["group"]], ec="white" if p["group"] == "Мощение" else "none", lw=0.25, zorder=2)  # fmt: skip
        elif p["group"] == "Трубы":
            rect(ax, shadow(p), fc="#c4683a", ec="none", zorder=2.5, alpha=0.8)
        elif p["group"] == "Водосток нового дома":
            rect(ax, shadow(p), fc=NEW, ec="none", zorder=5)
    rect(ax, (8904, -3100, 30000, -3000), fc=INK, ec="none", zorder=5)
    for a, b in (pw.GATE, pw.WICKET):
        rect(ax, (a, -3100, b, -3000), fc="white", ec=INK, lw=0.8, zorder=6)
    lw, le = pw.WX - pw.MW / 2, pw.EX + pw.MW / 2
    flow(ax, (lw, 9500), (lw, 5000))
    flow(ax, (le, 8000), (le, 3500))
    flow(ax, (14500, -3460), (24000, -3460))
    flow(ax, (24230, 24000), (24230, 18500))
    flow(ax, (5835, 22500), (5835, 19500))
    text(ax, 19400, -4200, "Большой лоток 500 × 700 сразу за забором, с запада на восток", fontsize=9, color=BLUE)  # fmt: skip
    text(ax, 10300, 3200, "Въезд:\nплитка 80", fontsize=8)
    text(ax, 27900, 5200, "Дорожка: плитка 600 × 600", fontsize=7.5, rotation=90)
    text(ax, 11100, -2550, "ворота", fontsize=7, zorder=7)
    text(ax, 27700, -2550, "калитка", fontsize=7, zorder=7)
    text(ax, 8900, 26300, "лоток вокруг нового дома", fontsize=7, color=BLUE)
    dim(ax, (17500, 0), (17500, -3000), "3000", -350)
    text(ax, 21500, -2000, "газон перед домом", fontsize=7.5)
    dim(ax, (13314, 6200), (12414, 6200), "900", 260)

    y = 0.90
    names = {
        "нового дома": "вокруг нового дома", "у ступени подиума": "у ступени подиума",
        "отмостки двора": "двор за старым домом", "фасада старого дома": "вдоль фасада старого дома",
        "у начала пандуса": "у начала пандуса", "западный, вдоль проезда": "западный, вдоль въезда",
        "восточный, вдоль дорожки": "восточный, вдоль дорожки",
    }  # fmt: skip
    fig.text(0.64, y, "Лотки с решёткой", fontsize=11, weight="bold")
    fig.text(0.64, y - 0.022, "где", fontsize=8, color=GREY)
    for x, t in ((0.80, "длина, м"), (0.86, "ширина"), (0.915, "дно, мм от земли")):
        fig.text(x, y - 0.022, t, fontsize=8, color=GREY)
    for n, (key, line) in enumerate(zone["lines"].items()):
        row = y - 0.044 - n * 0.02
        fig.text(0.64, row, names[key], fontsize=9)
        fig.text(0.80, row, f"{line['length'] / 1000:.1f}".replace(".", ","), fontsize=9)
        fig.text(0.86, row, f"{line['clear']:.0f}", fontsize=9)
        lo, hi = sorted((line["from"], line["to"]), reverse=True)
        fig.text(0.915, row, f"−{abs(lo):.0f} … −{abs(hi):.0f}", fontsize=9)
    west, east = zone["outlets"]["west"], zone["outlets"]["east"]
    notes = [
        ("Как идёт вода", [
            "Западная линия берёт новый дом, двор и половину старой крыши.",
            "Восточная линия берёт сауну, бочку, кухню, настил и пандус.",
            f"Обе выходят в большой лоток трубами Ø160 на {abs(west)} и {abs(east)} мм ниже земли.",
            "Уклон лотков 5 мм на метр, отмостка и плитка наклонены к лоткам.",
            "У карнизов нового дома добавлены жёлоба: в модели их не было.",
        ]),
        ("Мощение", [
            f"Въезд от ворот до нового дома: {zone['paved_m2']:.0f} м², плитка 80 на щебне 250.".replace(".", ",", 0),
            f"Дорожка от калитки до пандуса: {zone['path_m2']:.0f} м², ширина 1,2 м.",
            "Отмостка: 900 мм у старого дома, 700 мм у нового, уклон от стены.",
        ]),
        ("[ДОПУЩЕНИЕ] — проверить на месте", [
            "Земля в модели ровная, высоты участка никто не мерил.",
            "Размер большого лотка 500 × 700 мм и куда он выходит на востоке.",
            "Забор уходит на 1,1 м южнее края участка в модели: проверить границу.",
            "Септик 2 × 3 м между домом и забором: место точно не указано.",
            "Слив бассейна и бочки в уличный лоток не заведён: в воде хлор.",
        ]),
    ]  # fmt: skip
    y = 0.68
    for head, rows in notes:
        fig.text(0.64, y, head, fontsize=11, weight="bold")
        for t in rows:
            y -= 0.021
            fig.text(0.64, y, t, fontsize=8.8)
        y -= 0.036
    cut = fig.add_axes((0.64, 0.05, 0.34, 0.27))
    section(cut, zone)
    return fig


def section(ax, zone: dict) -> None:  # noqa: ANN001
    """Across the street side, from the wall of the house to the channel."""
    bare(ax, -4300, -1250, 900, 1500)
    text(ax, -1700, 1420, "Разрез у фасада старого дома (мм)", fontsize=9)
    ax.plot([-4300, 900], [0, 0], color=GREY, lw=0.6)
    rect(ax, (0, -400, 420, 1250), fc=HOUSE, ec=INK, lw=1)
    text(ax, 210, 900, "дом", fontsize=8, rotation=90)
    ax.add_patch(Polygon([(-900, -80), (0, -40), (0, 60), (-900, 20)], fc=CONC, ec=INK, lw=0.6))
    rect(ax, (-1060, -140, -900, 10), fc="white", ec=BLUE, lw=1.2)
    rect(ax, (-3000, 0, -1060, 70), fc="#a9c488", ec="none")
    text(ax, -2030, 180, "газон", fontsize=7.5)
    rect(ax, (-3100, -500, -3000, 1250), fc=INK, ec="none")
    text(ax, -2860, 950, "забор", fontsize=8, rotation=90)
    s, n = -3810, -3110
    ax.add_patch(Polygon([(s, 0), (s + 100, 0), (s + 100, -700), (n - 100, -700), (n - 100, 0), (n, 0), (n, -800), (s, -800)], fc=CONC, ec=INK, lw=0.8))  # fmt: skip
    rect(ax, (s + 100, -90, n - 100, 10), fc="#dcdcd8", ec=INK, lw=0.5)
    dim(ax, (-3000, 560), (0, 560), "3000 до забора", 110)
    dim(ax, (-900, 260), (0, 260), "900", 100)
    dim(ax, (s + 100, -480), (n - 100, -480), "500", 110)
    text(ax, -3460, 160, "лоток", fontsize=8, color=BLUE)
    text(ax, -450, -240, "отмостка", fontsize=7.5)


def canopies(balcony: dict, ways: list[dict]) -> object:
    fig = page("Три навеса: машина у нового дома, балкон, кухня с бочкой")
    a = fig.add_axes((0.02, 0.05, 0.44, 0.86))
    bare(a, 4700, 1500, 15400, 16700)
    a.set_title("Навес для машины перед новым домом", fontsize=11, color=INK)
    rect(a, (5604, 1500, 13314, 15300), fc="#efede6", ec="none")
    rect(a, (4700, 1500, 8904, 8543), fc="#d9d3c7", ec=INK, lw=0.8)
    rect(a, (4700, 8543, 6524, 10368), fc="#d9d3c7", ec=INK, lw=0.8)
    rect(a, (4700, 10368, 5604, 14368), fc="#d9d3c7", ec=INK, lw=0.8)
    text(a, 6700, 5000, "за стеной участка", fontsize=8)
    rect(a, (13314, 1500, 15400, 10368), fc=HOUSE, ec=INK, lw=1)
    text(a, 14400, 6000, "Старый\nдом", fontsize=9)
    rect(a, (6640, 15300, 14640, 16700), fc=HOUSE, ec=INK, lw=1)
    text(a, 9500, 16000, "Новый дом", fontsize=9)
    rect(a, (5304, 7822, 9704, 15028), fc="none", ec=GREY, lw=1.2, ls="--")
    rect(a, (5304, 7822, 13200, 15028), fc="#3d465018", ec=NEW, lw=1.8)
    for r in ((5304, 10042, 5484, 10262), (5304, 14148, 5484, 14368), (8624, 8284, 8824, 8504), (8624, 14148, 8824, 14368)):  # fmt: skip
        rect(a, r, fc=GREY, ec=INK, lw=0.6)
    for r in ((13100, 8284, 13200, 8504), (13000, 14148, 13200, 14368)):
        rect(a, r, fc=RED, ec=INK, lw=0.6)
    for w in ways:
        a.plot([x * 1000 for x, _ in w["way"]], [y * 1000 for _, y in w["way"]], color=BLUE, lw=1.2, ls=":")  # fmt: skip
        rect(a, w["car"], fc="#c9dcea", ec=BLUE, lw=1.3)
        text(a, (w["car"][0] + w["car"][2]) / 2, (w["car"][1] + w["car"][3]) / 2, "машина\n4,9 × 1,9 м", fontsize=8.5)  # fmt: skip
    dim(a, (5484, 13500), (8624, 13500), "3140 сейчас", 170)
    dim(a, (8824, 14258), (13000, 14258), "4176 станет", 170)
    dim(a, (9350, 8504), (9350, 14148), "5644", -170)
    dim(a, (8904, 4300), (13314, 4300), "4410 между стеной и домом", 180)
    text(a, 7300, 7500, "серый пунктир: навес сейчас", fontsize=7.5, color=GREY)
    b = fig.add_axes((0.50, 0.50, 0.47, 0.41))
    bare(b, 10000, 3200, 16200, 8300)
    b.set_title("Козырёк над балконом нового дома, вид с юга", fontsize=11, color=INK)
    rect(b, (10000, 3200, 10870, 7400), fc=HOUSE, ec=INK, lw=0.8)
    b.add_patch(Polygon([(10000, 7593), (10640, 8093), (11230, 7632), (11230, 7320), (10640, 7780), (10000, 7280)], fc=NEW, ec=INK, lw=0.6))  # fmt: skip
    b.add_patch(Polygon([(11300, 7577), (15280, 4467), (15280, 4100), (11300, 7210)], fc="#3d465022", ec=GREY, lw=0.6))  # fmt: skip
    text(b, 15560, 5150, "скат крыши\nпозади", fontsize=7, color=GREY)
    rect(b, (10870, 3400, 14640, 3680), fc=CONC, ec=INK, lw=0.8)
    b.plot([10870, 14640], [4780, 4780], color=INK, lw=1.4)
    for x in range(10870, 14641, 943):
        b.plot([x, x], [3680, 4780], color=INK, lw=0.8)
    for p in balcony["parts"]:
        if p["axis"] == "y":
            glass = p["mat"] == "glass"
            b.add_patch(Polygon(p["poly"], fc="#9cc7d6" if glass else NEW, ec=INK, lw=0.4, zorder=4))  # fmt: skip
    low, high = min(balcony["clear"]), max(balcony["clear"])
    dim(b, (11500, 3680), (11500, 3680 + high), f"{high}", -130)
    dim(b, (14300, 3680), (14300, 3680 + low), f"{low}", -130)
    text(b, 13000, 6800, "поликарбонат 8 мм, уклон 8 см на метр\n4,1 × 2,7 м", fontsize=8)
    c = fig.add_axes((0.50, 0.05, 0.47, 0.38))
    bare(c, 15700, 23500, 30300, 28700)
    c.set_title("Кухня и бочка под одним навесом", fontsize=11, color=INK)
    rect(c, (24940, 23500, 28940, 24800), fc=HOUSE, ec=INK, lw=0.8)
    text(c, 27000, 24100, "Сауна", fontsize=9)
    rect(c, (16140, 24800, 29800, 27900), fc="#3d465018", ec=NEW, lw=2.2)
    rect(c, (24170, 25755, 29650, 27745), fc="#bfe0e855", ec=BLUE, lw=0.8)
    text(c, 26900, 26900, "прозрачные панели\n(сдвижные, как были)", fontsize=8)
    rect(c, (27696, 25796, 29704, 27803), fc="none", ec=GREY, lw=1, ls=":")
    rect(c, (16140, 24800, 24170, 24900), fc=NEW, ec="none")
    text(c, 20100, 25150, "балка 100 × 300, пролёт 8,6 м", fontsize=8)
    for x, y in ((16140, 24800), (16140, 27590), (18890, 27590), (24040, 27590), (24190, 27750), (26890, 27750), (29650, 24850), (29650, 27750)):  # fmt: skip
        rect(c, (x, y, x + 100, y + 100), fc=GREY, ec=INK, lw=0.6, zorder=5)
    rect(c, (24840, 24830, 24940, 24930), fc=RED, ec=INK, lw=0.6, zorder=5)
    c.plot([16170, 29700], [27810, 27810], color=BLUE, lw=2)
    text(c, 20600, 28150, "общий жёлоб к трубе за бочкой", fontsize=8, color=BLUE)
    text(c, 24150, 24350, "новая стойка", fontsize=7.5, color=RED)
    fig.text(0.02, 0.022, "Красным показаны новые стойки. Сечения балок и стоек, снег и ветер считает инженер-конструктор.", fontsize=9)  # fmt: skip
    return fig


if __name__ == "__main__":
    zone, balcony, ways = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:4])
    with PdfPages(sys.argv[4]) as pdf:
        for n, fig in enumerate((water(zone), canopies(balcony, ways)), 1):
            pdf.savefig(fig)
            fig.savefig(Path(sys.argv[4]).with_suffix(f".{n}.png"), dpi=95)
