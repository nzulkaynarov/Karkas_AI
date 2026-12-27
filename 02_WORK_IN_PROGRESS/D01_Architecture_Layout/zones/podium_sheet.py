"""The sheet of the stair podium's first draft: plan, two sections, what is assumed.

Drawn from the same description as the model file (`podium_complex.py`); lengths in mm,
heights from the clean floor of the old house. Run with the CAD runtime Python:
python podium_sheet.py <out.pdf> [<out.png>]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon

sys.path.insert(0, str(Path(__file__).parent))
import podium_complex as pc
from podium_layout import GARDEN_DOOR, WEST_DOOR
from pool_layout import DECK, GREY, INK, RED, WATER, dim, rect, text

FILL = {
    "concrete": "#b9b6af", "fill": "#d9cba8", "gravel": "#cfcfca", "screed": "#9c9c98",
    "drymix": "#c9c5b8", "travertine": "#efe6d2",
}  # fmt: skip
STEP, BLUE = "#dccba6", "#2e7d9a"


def level(z: float) -> str:
    v = (z - pc.FLOOR) / 1000
    return ("±" if abs(v) < 1e-9 else "+" if v > 0 else "−") + f"{abs(v):.3f}".replace(".", ",")


def tops(ax: Any, zone: dict[str, Any]) -> None:
    """Every piece of stone that is walked on, as the model has it."""
    for p in sorted(
        zone["parts"], key=lambda p: p["y1"] if p.get("axis") == "z" else p["poly"][2][1]
    ):
        if p["mat"] != "travertine" or not ("проступи" in p["element"] or p.get("ifc") == "IfcSlab" or p["group"] == "Полы" or "Мощение" in p["element"]):  # fmt: skip
            continue
        if p.get("axis") == "z":
            ax.add_patch(Polygon([(x - pc.X0, y - pc.Y0) for x, y in p["poly"]], fc="#e2e0da", ec="none"))  # fmt: skip
            continue
        xs = [x - pc.X0 for x, _ in p["poly"]]
        yard = p["group"] == "Нижний дворик"
        tread = "проступи" in p["element"]
        colour = "#e2e0da" if yard else STEP if tread else FILL["travertine"]
        box = (min(xs), p["y0"] - pc.Y0, max(xs), p["y1"] - pc.Y0)
        rect(ax, box, fc=colour, ec=INK if tread else colour, lw=0.6)


def arrow(ax: Any, tail: tuple[float, float], tip: tuple[float, float], colour: str = INK) -> None:
    ax.annotate("", tip, tail, arrowprops={"arrowstyle": "->", "color": colour, "lw": 1.0})


def plan(ax: Any, zone: dict[str, Any]) -> None:
    rect(ax, (-3900, -900, 11900, 8000), fc="#e3efd9", ec="none")
    rect(ax, (-3900, -900, 8185, 0), fc="#cfcfcf", ec=INK, lw=0.8)
    text(ax, 3600, -450, "Старый дом", fontsize=8.5, color="#333")
    rect(ax, (-3900, 0, -925, 500), fc="#cdbfdc", ec=GREY, lw=0.4)
    text(ax, -2600, 250, "гряда у стены", fontsize=6.5, color="#555")
    rect(ax, (10775, -900, 11715, 3292), fc="#cdbfdc", ec=GREY, lw=0.4)
    text(ax, 11245, 1600, "гряда у забора", rotation=90, fontsize=6.5, color="#555")
    rect(ax, (-1985, 6392, 6015, 8000), fc=DECK, ec=GREY, lw=0.5)
    rect(ax, (-1685, 7092, 5315, 8000), fc=WATER, ec=INK, lw=0.7)
    text(ax, 1800, 7550, "бассейн", fontsize=8)
    rect(ax, (6015, 5142, 11675, 6392), fc="#d9b48f", ec=INK, lw=0.8)
    text(ax, 9900, 5800, f"площадка сауны {level(pc.FLOOR)}", fontsize=7, color="#333")
    rect(ax, (6815, 6392, 10815, 8000), fc="#cfcfcf", ec=INK, lw=0.8)
    text(ax, 8800, 7200, "Сауна и хозблок", fontsize=8, color="#333")
    ax.plot([11825, 11825], [-900, 8000], color=GREY, lw=3)
    tops(ax, zone)
    rect(ax, (300, 0, 8050, 3500), fc="#e4e8ea", ec=INK, lw=1.0)
    text(ax, 4200, 1800, f"Веранда {level(pc.FLOOR)}", fontsize=9, color="#333")
    # what stands in the yard already
    for a in (4542.0, 4842.0):
        rect(ax, (8015, a, 9515, a + 300), fc="#c99f77", ec=INK, lw=0.7)
    text(ax, 8765, 4350, "ступени сауны", fontsize=6.5, color="#555")
    ax.add_patch(Circle((7115, 4342), 300, fc="white", ec=INK, lw=0.8))
    rect(ax, pc.DRAIN, fc="#bbb", ec=INK, lw=0.6)
    text(ax, 7115, 4342, "дрен.\nкол.", fontsize=5.5)
    for xs, ys in (((6015, 6015), (5142, 6382)), ((6015, 8015), (5162, 5162)), ((9515, 11635), (5162, 5162))):  # fmt: skip
        ax.plot(xs, ys, color=INK, lw=2.2)
    # the edges of the podium and of the porch, the doors, the ways
    ax.plot([700, 700], [3500, 6392], color=INK, lw=1.0)
    ax.plot([700, 6015], [6392, 6392], color=INK, lw=0.8)
    ax.plot([5315, 5315, 6015], [3500, 5142, 5142], color=INK, lw=1.0)
    ax.plot([-600, -600, 300], [0, 1510, 1510], color=INK, lw=1.0)
    ax.plot([d - pc.X0 for d in GARDEN_DOOR], [3500, 3500], color=BLUE, lw=4)
    ax.plot([300, 300], [d - pc.Y0 for d in WEST_DOOR], color=BLUE, lw=4)
    mid = sum(GARDEN_DOOR) / 2 - pc.X0
    arrow(ax, (mid, 3300), (mid, 6700), BLUE)
    arrow(ax, (1000, 5600), (-350, 5600))
    arrow(ax, (5150, 4900), (6450, 4900))
    arrow(ax, (150, 1000), (-1650, 1000))
    text(ax, 2300, 5650, f"подиум {level(pc.FLOOR)}", fontsize=10, weight="bold")
    text(ax, 9400, 2400, f"нижний дворик\n{level(pc.YARD)}", fontsize=9, weight="bold")
    text(ax, -2700, 1700, "крыльцо у западной двери\n(выходит за зону на 1300)", fontsize=7.5, color="#2e7d32")  # fmt: skip
    text(ax, -2700, 4300, f"газон {level(pc.GROUND)}", fontsize=8, color="#555")
    text(ax, mid - 90, 3850, "выход с веранды", fontsize=6.5, color=BLUE, ha="right")
    rect(ax, (0, 0, pc.W, pc.D), fc="none", ec=RED, lw=1.1, ls="--")
    # sizes
    dim(ax, 0, 350, 6050, "x", 1)
    dim(ax, 350, 700, 6050, "x", 1)
    dim(ax, 700, 5315, 4700, "x", 1)
    dim(ax, 5315, 5665, 3650, "x", 1)
    dim(ax, 5665, 6015, 3650, "x", 1)
    dim(ax, 3500, 6392, 1100, "y", 1)
    dim(ax, 3500, 5142, 4900, "y", -1)
    dim(ax, 6015, 6815, 4250, "x", -1)
    dim(ax, 8050, 10775, 700, "x", 1)
    dim(ax, 0, 6392, -300, "y", -1)
    dim(ax, -1300, -600, 1650, "x", 1)
    dim(ax, -600, 300, 1650, "x", 1)
    dim(ax, 0, 1510, -100, "y", -1)
    dim(ax, 500, 1510, -1450, "y", -1)
    arrow(ax, (-3500, 6500), (-3500, 7500))
    text(ax, -3500, 7700, "С", fontsize=9)
    for a, b in ((-3850, -3350), (11200, 11700)):  # where the section is cut
        ax.plot([a, b], [4000, 4000], color=RED, lw=1.6)
    text(ax, -3600, 4170, "1", color=RED, weight="bold")
    text(ax, 11450, 4170, "1", color=RED, weight="bold")
    ax.set_xlim(-3950, 11950)
    ax.set_ylim(-950, 8000)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("План · размеры в мм · красный пунктир — ваша зона", fontsize=10, weight="bold", loc="left")  # fmt: skip


def cut(ax: Any, zone: dict[str, Any], v: float) -> None:
    """Every body the plane y = v goes through, straight from the description."""
    y = pc.Y0 + v
    for p in zone["parts"]:
        if p.get("axis") != "z" and p["y0"] < y < p["y1"]:
            ax.add_patch(Polygon([(x - pc.X0, z) for x, z in p["poly"]], closed=True, fc=FILL[p["mat"]], ec=INK, lw=0.5))  # fmt: skip


def mark(ax: Any, x: float, z: float, words: str = "", side: int = 1) -> None:
    ax.plot([x, x + side * 260], [z, z], color=RED, lw=0.6)
    ax.annotate("", (x + side * 80, z), (x + side * 80, z + 130), arrowprops={"arrowstyle": "->", "color": RED, "lw": 0.6})  # fmt: skip
    text(ax, x + side * 120, z + 150, f"{level(z)}{' ' + words if words else ''}", fontsize=6.5, color=RED, ha="left" if side > 0 else "right")  # fmt: skip


def section(ax: Any, zone: dict[str, Any]) -> None:
    rect(ax, (-1500, -420, 11900, 0), fc="#ded5c0", ec="none")
    cut(ax, zone, 4000.0)
    for x, z in ((3000, 500), (-1300, 0), (9600, pc.YARD)):
        mark(ax, x, z)
    for z in (0, pc.RISE, 2 * pc.RISE):
        dim(ax, z, z + pc.RISE, -250, "y", -1)
    layers = "травертин 30\nстяжка 50\nплита 120\nуплотнённая засыпка 300"
    ax.annotate(layers, (4300, 330), (3850, 960), fontsize=6.5, ha="left", va="center", arrowprops={"arrowstyle": "-", "lw": 0.5})  # fmt: skip
    ax.annotate("травертин 30, сухая смесь 40, щебень 150", (8200, -120), (6900, 760), fontsize=6.5, ha="left", va="center", arrowprops={"arrowstyle": "-", "lw": 0.5})  # fmt: skip
    ax.plot([11825, 11825], [0, 1200], color=GREY, lw=3)
    ax.set_xlim(-1500, 11950)
    ax.set_ylim(-430, 1300)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Разрез 1–1, с запада на восток", fontsize=9.5, weight="bold", loc="left")


def porch(ax: Any, zone: dict[str, Any]) -> None:
    rect(ax, (-2300, -420, 1500, 0), fc="#ded5c0", ec="none")
    rect(ax, (300, -115, 1500, 500), fc="#c4c4c4", ec=INK, lw=0.6)
    cut(ax, zone, 1000.0)
    text(ax, 900, 200, "веранда", fontsize=6.5)
    mark(ax, -350, 500)
    mark(ax, -2200, 0)
    dim(ax, -1300, -600, 760, "x", 1)
    dim(ax, -600, 300, 760, "x", 1)
    ax.set_xlim(-2300, 1500)
    ax.set_ylim(-430, 1300)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Разрез по крыльцу", fontsize=9.5, weight="bold", loc="left")


NOTES = """Что решено в черновике и что я допустил сам
1. Вариант Б и крыльцо — как вы выбрали 27.12. Подиум на одном уровне с верандой и террасой бассейна (±0,000), тот же травертин. Сауна, её ступени и ограждение, бассейн, колодец и гряды не сдвинуты.
2. Ваш объём зоны был другим: одна ступень 250 мм вдоль всего запада (и перед западной дверью), на востоке — площадка на −0,250 и пандус шириной 2,8 м от неё на юг. На картинке вариантов я этого не показал. В черновике пандуса нет.
3. [ДОПУЩЕНИЕ] Все ступени — 3 подъёма по 167 мм, как у сауны, проступь 350. Ограждений и поручней нет: перепад 0,5 м. Если будут маленькие дети или пожилые люди, поручень у схода лучше поставить.
4. [ДОПУЩЕНИЕ] Плита 120 мм на уплотнённой засыпке — как у террасы бассейна; бетонные ступени на щебне 150. Основание и армирование подтверждает инженер.
5. [ДОПУЩЕНИЕ] Дворик вымощен тем же травертином на сухой смеси, без плиты. Дешевле — гравий; тогда первая ступень от этого не меняется. Дворик заложен на 5 мм выше газона; крышка колодца выступает над ним на 45 мм — её надо опустить вровень.
6. Уклон для воды в модели не показан: класть с уклоном 1,5 % — подиум к газону, дворик к колодцу. У стен дома и веранды — шов 20 мм с гидроизоляцией.
7. Крыльцо шире ступеней: площадка закрывает всю дверь (1430), а ступени 1010 обходят гряду у стены дома.
8. Кусок ограждения сауны между подиумом и её площадкой (1,24 м, жирная линия слева от площадки) после подиума не нужен: пол с обеих сторон вровень. Если его снять, с веранды в сауну можно пройти прямо. Без вашего слова не трогал.
9. Свет на ступенях не проектировал: придёт таблицей точек электрики, когда черновик будет принят."""


def main() -> None:
    zone = pc.build()
    fig = plt.figure(figsize=(16.54, 11.69))
    fig.suptitle("Лестничный подиум · вариант Б с крыльцом · первый черновик от 27.12.2026", x=0.03, ha="left", fontsize=14, fontweight="bold")  # fmt: skip
    plan(fig.add_axes((0.02, 0.36, 0.96, 0.57)), zone)
    section(fig.add_axes((0.02, 0.215, 0.7, 0.125)), zone)
    porch(fig.add_axes((0.75, 0.215, 0.24, 0.125)), zone)
    notes = fig.add_axes((0.03, 0.01, 0.94, 0.195))
    notes.axis("off")
    notes.text(0, 1, NOTES, va="top", fontsize=8.2, linespacing=1.4, wrap=True)
    for target in sys.argv[1:]:
        fig.savefig(target, dpi=110)


if __name__ == "__main__":
    main()
