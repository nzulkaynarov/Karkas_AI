"""The sheet of the summer kitchen's first draft: plan, the view from the pool, what is assumed.

Drawn from the same description as the model file (`kitchen_complex.py`); lengths in mm,
heights from the clean floor of the old house. Run with the CAD runtime Python:
python kitchen_sheet.py <out.pdf> [<out.png>]
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon

sys.path.insert(0, str(Path(__file__).parent))
import kitchen_complex as kc
from pool_layout import GREY, INK, RED, dim, rect, text

STONE, BRICK, DARK, WOOD, PINE = "#efe6d2", "#c98f75", "#3a3a3c", "#b98a5e", "#d8b88a"
BACK = kc.D - kc.SCREEN
FRONT = BACK - kc.DEPTH


def level(z: float) -> str:
    v = (z - kc.FLOOR) / 1000
    return ("±" if abs(v) < 1e-9 else "+" if v > 0 else "−") + f"{abs(v):.3f}".replace(".", ",")


def plan(ax) -> None:  # noqa: ANN001
    rect(ax, (-1700, -900, kc.W + 1100, kc.D + 500), fc="white", ec="none")
    rect(ax, (-1700, 0, 0, kc.D + 200), fc="#e3efd9", ec="none")
    text(ax, -850, 1450, "газон", fontsize=7, color="#557")
    rect(ax, (0, -900, kc.W, 0), fc="#f6efe2", ec=GREY, lw=0.4)
    text(ax, 4000, -450, "терраса бассейна, тот же пол ±0,000", fontsize=7, color="#555")
    rect(ax, (kc.W, -900, kc.W + 800, kc.D + 200), fc="#d9b48f", ec=GREY, lw=0.4)
    text(ax, kc.W + 400, 1000, "настил сауны", rotation=90, fontsize=7, color="#555")
    rect(ax, (-1700, kc.D + 200, kc.W + 1100, kc.D + 300), fc="#9a9a9a", ec="none")
    text(ax, 1500, kc.D + 400, "забор участка", fontsize=6.5, color="#555")
    rect(ax, (0, 0, kc.W, kc.D), fc=STONE, ec=INK, lw=1.0)
    # the line
    rect(ax, (kc.SHIFT, BACK, kc.END, kc.D), fc=BRICK, ec=INK, lw=0.6)
    g1 = kc.SHIFT + kc.GRILL
    rect(ax, (kc.SHIFT, FRONT, g1, BACK), fc=BRICK, ec=INK, lw=0.8)
    rect(ax, (kc.SHIFT + 200, FRONT + 150, g1 - 200, FRONT + 550), fc=DARK, ec=INK, lw=0.5)
    text(ax, (kc.SHIFT + g1) / 2, FRONT + 350, "мангал", color="white", fontsize=7)
    rect(ax, (g1, FRONT, kc.HOT, BACK), fc=BRICK, ec=INK, lw=0.8)
    ax.add_patch(Circle(((g1 + kc.HOT) / 2, FRONT + 350), 250, fc=DARK, ec=INK, lw=0.5))
    text(ax, (g1 + kc.HOT) / 2, FRONT + 350, "казан", color="white", fontsize=6)
    rect(ax, (kc.HOT, FRONT, kc.END, BACK), fc="#cfcfcf", ec=INK, lw=0.8)
    p1, s1 = kc.HOT + kc.PREP, kc.HOT + kc.PREP + kc.SINK
    for u in (p1, s1):
        ax.plot([u, u], [FRONT, BACK], color=INK, lw=0.4)
    text(ax, (kc.HOT + p1) / 2, FRONT + 350, "стол\nразделки", fontsize=6.5)
    rect(ax, (p1 + 100, FRONT + 150, s1 - 100, FRONT + 550), fc="white", ec=INK, lw=0.5)
    text(ax, (p1 + s1) / 2, FRONT + 350, "мойка", fontsize=6)
    text(ax, (s1 + kc.END) / 2, FRONT + 350, "холод.\nпод\nстолом", fontsize=6)
    # the canopy and its posts
    rect(ax, (kc.CANOPY, 0, kc.W, kc.D), fc="none", ec=INK, lw=0.9, ls=(0, (6, 3)))
    text(ax, 6300, 2550, "навес над всей зоной, низ +2,600", fontsize=7, color="#333")
    for u in kc.POSTS:
        for v in (0, BACK + 10):
            if v == 0 and u != kc.CANOPY:  # the owner took the two posts of the pool's side out
                continue
            rect(ax, (u, v, u + kc.POST, v + kc.POST), fc=DARK, ec=INK, lw=0.5)
    for a, b in ((kc.SHIFT, g1), (g1, kc.HOT)):  # the flues through the roof
        mid = (a + b) / 2
        rect(ax, (mid - kc.FLUE / 2, BACK - 500, mid + kc.FLUE / 2, BACK - 200), fc="none", ec=RED, lw=1.0, ls=(0, (3, 2)))  # fmt: skip
    text(ax, kc.SHIFT + 1050, FRONT - 180, "дымоходы сквозь кровлю", fontsize=6.5, color=RED)
    # the table
    tx, ty, tl, tw = kc.TABLE
    rect(ax, (tx, ty, tx + tl, ty + tw), fc=WOOD, ec=INK, lw=0.8)
    text(ax, tx + tl / 2, ty + tw / 2, "стол 2400 × 1000, 8 мест", fontsize=7)
    for n in range(8):
        u = tx + 90 + (n % 4) * 600
        v = ty - 420 if n < 4 else ty + tw - 80
        rect(ax, (u, v, u + 480, v + 500), fc="white", ec=GREY, lw=0.6)
    # sizes
    dim(ax, 0, kc.W, -1250, "x", -1)
    dim(ax, 0, kc.D, -1350, "y", -1)
    at = kc.D + 750
    for a, b in ((0, kc.SHIFT), (kc.SHIFT, g1), (g1, kc.HOT), (kc.HOT, p1), (p1, s1), (s1, kc.END), (kc.END, kc.W)):  # fmt: skip
        dim(ax, a, b, at, "x", 1)
    dim(ax, 0, FRONT, 350, "y", -1)
    dim(ax, FRONT, BACK, 350, "y", -1)
    dim(ax, 0, ty, tx + tl + 300, "y", 1)
    dim(ax, ty, ty + tw, tx + tl + 300, "y", 1)
    dim(ax, ty + tw, kc.D, tx + tl + 300, "y", 1)
    ax.annotate("", xy=(kc.W + 950, kc.D - 100), xytext=(kc.W + 950, kc.D - 900), arrowprops={"arrowstyle": "->", "lw": 0.8})  # fmt: skip
    text(ax, kc.W + 950, kc.D + 30, "С", fontsize=8)
    ax.set_xlim(-1700, kc.W + 1100)
    ax.set_ylim(-1500, kc.D + 1000)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("План · размеры в мм", fontsize=10, weight="bold", loc="left")


def view(ax) -> None:  # noqa: ANN001
    """As seen from the pool: x to the right, heights up."""
    f = kc.FLOOR
    rect(ax, (-1700, -300, kc.W + 1100, 0), fc="#d8d2c4", ec="none")
    rect(ax, (0, 0, kc.W, f), fc="#bdb8ad", ec=INK, lw=0.6)
    rect(ax, (kc.W, 0, kc.W + 1100, f), fc="#d9b48f", ec=GREY, lw=0.4)
    rect(ax, (kc.SHIFT, f, kc.END, f + kc.SCREEN_H), fc="#eadfc9", ec=INK, lw=0.6)
    g1 = kc.SHIFT + kc.GRILL
    rect(ax, (kc.SHIFT, f, g1, f + 850), fc="#dccfb6", ec=INK, lw=0.8)
    rect(ax, (g1, f, kc.HOT, f + 850), fc="#dccfb6", ec=INK, lw=0.8)
    rect(ax, (kc.SHIFT + 200, f + 850, g1 - 200, f + 1000), fc=DARK, ec=INK, lw=0.5)
    rect(ax, ((g1 + kc.HOT) / 2 - 250, f + 850, (g1 + kc.HOT) / 2 + 250, f + 1000), fc=DARK, ec=INK, lw=0.5)  # fmt: skip
    for a, b in ((kc.SHIFT, g1), (g1, kc.HOT)):
        mid, low, high = (a + b) / 2, f + 1650, f + 2250
        hood = [(a, low), (b, low), (mid + kc.FLUE / 2, high), (mid - kc.FLUE / 2, high)]
        ax.add_patch(Polygon(hood, closed=True, fc=DARK, ec=INK, lw=0.6))
        rect(ax, (mid - kc.FLUE / 2, high, mid + kc.FLUE / 2, kc.FLUE_TOP), fc=DARK, ec=INK, lw=0.6)
    rect(ax, (kc.HOT, f, kc.END, f + kc.TOP - 40), fc="#55575a", ec=INK, lw=0.6)
    rect(ax, (kc.HOT, f + kc.TOP - 40, kc.END, f + kc.TOP), fc="#8a8a8a", ec=INK, lw=0.6)
    for u in kc.POSTS:
        rect(ax, (u, f, u + kc.POST, kc.EDGE0), fc=DARK, ec=INK, lw=0.5)
    rect(ax, (kc.CANOPY, kc.EDGE0, kc.W, kc.EDGE1), fc="#2f3033", ec=INK, lw=0.8)
    rect(ax, (kc.W, kc.EDGE0, kc.W + 1100, kc.EDGE1), fc="#2f3033", ec=GREY, lw=0.4)
    text(ax, kc.W + 550, kc.EDGE1 + 180, "кромка кровли\nсауны", fontsize=6.5, color="#555")
    tx, _, tl, _ = kc.TABLE
    rect(ax, (tx, f + 710, tx + tl, f + 750), fc=WOOD, ec=INK, lw=0.6)
    for u in (tx + 80, tx + tl - 160):
        rect(ax, (u, f, u + 80, f + 710), fc=DARK, ec="none")
    for n in range(4):
        u = tx + 90 + n * 600
        rect(ax, (u, f + 420, u + 480, f + 460), fc=PINE, ec=GREY, lw=0.4)
        rect(ax, (u, f + 460, u + 480, f + 850), fc="none", ec=GREY, lw=0.4)
    # levels, to the left of the hearth
    marks = ((f, "пол"), (f + 850, "верх очага"), (f + kc.SCREEN_H, "верх экрана"), (kc.EDGE0, "низ навеса"),
             (kc.EDGE1, "верх навеса"), (kc.FLUE_TOP, "верх дымоходов"), (0, "земля"))  # fmt: skip
    for z, word in marks:
        ax.plot([-1650, -350], [z, z], color=RED, lw=0.5)
        text(ax, -1000, z + 110, f"{level(z)} {word}", fontsize=6.5, color=RED)
    dim(ax, f + 850, f + 1650, kc.SHIFT + 100, "y", 1)
    text(ax, kc.SHIFT + 800, f + 1250, "до зонта", fontsize=6.5, color="#333")
    ax.set_xlim(-1800, kc.W + 1100)
    ax.set_ylim(-350, kc.FLUE_TOP + 350)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Вид со стороны бассейна · высоты от чистого пола старого дома, м", fontsize=10, weight="bold", loc="left")  # fmt: skip


NOTES = """Что решено в черновике и что я допустил сам
1. Вариант Б, который вы выбрали: очаг на западном конце, стол на восьмерых у сауны; с 27.12 по вашему слову всё под одним навесом. Пол — тот же травертин и на той же отметке, что терраса бассейна (±0,000).
2. Очаг сдвинут от западного края зоны на 0,6 м: так от мангала до угла нового дома (место А) выходит 3,0 м: ближе к стенам дома мангал по мировой практике не ставят. Если дом встанет иначе, очаг переедет.
3. Навес продлён на запад на 2,75 м и закрывает очаг: теперь он над всей зоной, 8,0 × 2,9 м, от грани мангала до его края 0,6 м. Зонты и дымоходы стоят где стояли;
    дымоходы проходят сквозь кровлю и кончаются на 0,6 м выше неё. На западном конце добавлены две стойки. Две стойки со стороны бассейна владелец убрал 27.12:
    передняя балка 8 м осталась на одной западной стойке, на что опереть её восточный конец — решает конструктор.
4. Навес продолжает кромку кровли сауны (низ +2,600, верх +3,000, графит, подшив из термососны), стойки сталь 100 × 100. 
    [ДОПУЩЕНИЕ] Над очагом подшив не из дерева, а из стального листа, вокруг каждого дымохода утеплённая проходка с зазором 50 мм. Зазоры до горючего подтверждает изготовитель дымоходов: я их не заверяю.
    За линией — кирпичный экран 1,8 м, чтобы жар и брызги не шли на забор; экран и корпус очага оштукатурены под травертин, как стена сауны.
5. [ДОПУЩЕНИЕ] Все ширины линии мои: мангал 1,4 м, казан 0,7, стол разделки 0,9, мойка 0,7, холодильник под столом 0,7; стол 2,4 × 1,0 м; проход перед линией 2,1 м.
6. [ДОПУЩЕНИЕ] Плита 120 мм на уплотнённой засыпке — как у бассейна; основание под кирпичным очагом (около 1 т), сечения стоек и балок навеса, крепление дымоходов считает инженер.
7. Вода и слив мойки, розетка холодильника, свет под навесом — придут разделами (таблицы точек), когда черновик будет принят. Газа здесь нет.
8. Откуда на участке чаще дует ветер — не знаю: если с запада, дым мимо зонтов пойдёт под навесом на стол, и очаг стоит перенести на другой конец."""  # noqa: E501


def main() -> None:
    kc.build()
    fig = plt.figure(figsize=(16.54, 11.69))
    fig.suptitle("Летняя кухня с мангалом · вариант Б · черновик 2 от 27.12.2026: навес над всей зоной", x=0.03, ha="left", fontsize=14, fontweight="bold")  # fmt: skip
    plan(fig.add_axes((0.02, 0.58, 0.96, 0.35)))
    view(fig.add_axes((0.02, 0.235, 0.96, 0.31)))
    notes = fig.add_axes((0.03, 0.015, 0.94, 0.21))
    notes.axis("off")
    notes.text(0, 1, NOTES, va="top", fontsize=8.4, linespacing=1.4, wrap=True)
    for target in sys.argv[1:]:
        fig.savefig(target, dpi=110)


if __name__ == "__main__":
    main()
