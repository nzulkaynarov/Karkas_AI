"""The sheet of the third draft of «Лестничный подиум»: plan, two cuts, what was decided.

<cad python> podium_sheet.py <out.pdf> [<out.png>]
"""

from __future__ import annotations

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import podium_complex as pc
from matplotlib.patches import Polygon
from pool_layout import GREY, INK, RED, VERANDA, VERANDA_DOOR, dim, rect, text

WOOD, STEP, STONE, CONCRETE, FILL, LAWN = "#d9b48f", "#ecd6bd", "#e4e1da", "#b9b7b1", "#ddd2b8", "#dfe9d0"  # fmt: skip
HOUSE = (6640.0, 15300.0, 14640.0, 24800.0)  # the new house, its porch in the south-east corner
PORCH = (10840.0, 15300.0, 14640.0, 17670.0)
POOL = (16140.0, 16800.0, 24140.0, 24800.0)
SAUNA_DECK = (24140.0, 16800.0, 29800.0, 24800.0)
SAUNA = (24940.0, 16800.0, 28940.0, 24800.0)
OLD_HOUSE = (13314.0, 0.0, 26175.0, 10368.0)
FENCE = 29900.0


def plan(ax) -> None:  # noqa: ANN001
    west, south, east, north = 9300.0, 9300.0, 30800.0, 18700.0
    rect(ax, (west, south, east, north), fc=LAWN, ec="none")
    rect(ax, (OLD_HOUSE[0], south, OLD_HOUSE[2], OLD_HOUSE[3]), fc=STONE, ec=INK, lw=1.0)
    text(ax, 19500, 9800, "Старый дом", fontsize=9)
    rect(ax, VERANDA, fc="#f1efe9", ec=INK, lw=1.0)
    text(ax, 22300, 12100, "Веранда, пол 0,000", fontsize=9)
    ax.plot(VERANDA_DOOR, [VERANDA[3]] * 2, color="#2a7f9e", lw=3)
    text(ax, sum(VERANDA_DOOR) / 2, VERANDA[3] - 220, "дверь в сад", fontsize=7)
    rect(ax, (HOUSE[0], HOUSE[1], HOUSE[2], north), fc=STONE, ec=INK, lw=1.0)
    rect(ax, (PORCH[0], PORCH[1], PORCH[2], PORCH[3]), fc="#f1efe9", ec=GREY, lw=0.6)
    text(ax, 12740, 16500, "крыльцо нового дома\n0,000", fontsize=8)
    text(ax, 9900, 17400, "Новый дом\nс мансардой", fontsize=9)
    rect(ax, (HOUSE[2], POOL[1], POOL[0], north), fc=WOOD, ec=GREY, lw=0.6, alpha=0.55)
    text(ax, 15390, 17750, "настил\nдома", fontsize=7)
    rect(ax, (POOL[0], POOL[1], POOL[2], north), fc=WOOD, ec=INK, lw=0.8, alpha=0.55)
    text(ax, 20140, 17750, "Площадка бассейна · тот же настил, 0,000", fontsize=9)
    rect(ax, (SAUNA_DECK[0], SAUNA_DECK[1], SAUNA_DECK[2], north), fc=WOOD, ec=GREY, lw=0.6, alpha=0.55)  # fmt: skip
    rect(ax, (SAUNA[0], SAUNA[1], SAUNA[2], north), fc=STONE, ec=INK, lw=1.0)
    text(ax, 26940, 17750, "Сауна и хозблок", fontsize=9)
    text(ax, 24540, 17750, "настил\nсауны", fontsize=7, rotation=90)
    ax.plot([FENCE, FENCE], [south, north], color=INK, lw=2.0)
    text(ax, FENCE + 250, 12000, "забор", fontsize=7.5, rotation=90)

    for box in pc.TOP:
        rect(ax, box, fc=WOOD, ec="none")
    for box in pc.TREADS:
        rect(ax, box, fc=STEP, ec=INK, lw=0.5)
    (aw, as_, ae, an), (bw, bs, _, _) = pc.TOP
    edge = [(aw, as_), (ae, as_), (ae, an), (bw, an), (bw, bs), (aw, bs)]
    ax.add_patch(Polygon(edge, closed=True, fc="none", ec=INK, lw=1.4))
    for y in range(int(bs) + 140, int(an), 420):  # the boards run east–west
        ax.plot([max(bw, aw if y < bs else bw) + 60, ae - 60], [y, y], color="#b98a5e", lw=0.35)
    text(ax, 23200, 15350, "Подиум · настил из термоясеня, как у сауны · 0,000 · 38,5 м²", fontsize=10, weight="bold")  # fmt: skip
    text(ax, 14600, 14760, "ступень 250: проступь 300 вдоль дома и вокруг угла подиума", fontsize=7.5)  # fmt: skip
    rw, rs, re, rn = pc.RAMP
    rect(ax, pc.RAMP, fc=WOOD, ec=INK, lw=1.0, alpha=0.8)
    for y in range(int(rs) + 200, int(rn), 300):  # across the way
        ax.plot([rw + 100, re - 100], [y, y], color="#b98a5e", lw=0.35)
    ax.annotate("", ((rw + re) / 2, rn - 300), ((rw + re) / 2, rs + 300), arrowprops={"arrowstyle": "->", "lw": 1.0})  # fmt: skip
    text(ax, (rw + re) / 2 + 420, (rs + rn) / 2, "пандус вверх · 1:7,2", fontsize=8, rotation=90)
    text(ax, (rw + re) / 2, rs - 220, "−0,500 (земля)", fontsize=7)

    dim(ax, bw, ae, an + 1250)
    dim(ax, aw, ae, as_ - 3950)
    dim(ax, rw, re, rs - 600)
    dim(ax, rs, rn, re + 500, "y")
    dim(ax, as_, an, ae + 500, "y")
    dim(ax, bs, an, bw + 900, "y", -1)
    dim(ax, pc.TREADS[1][0], bw, pc.TREADS[1][1] - 500)
    ax.plot([16000, 16000], [14300, 17100], color=RED, lw=0.8, ls="-.")
    for y in (14200, 17200):
        text(ax, 16000, y, "А", color=RED, fontsize=10, weight="bold")
    ax.plot([rw - 150] * 2, [rs - 100, rn + 400], color=RED, lw=0.8, ls="-.")
    for y in (rs - 250, rn + 520):
        text(ax, rw - 150, y, "Б", color=RED, fontsize=10, weight="bold")
    ax.annotate("", (30400, 18400), (30400, 17500), arrowprops={"arrowstyle": "->", "lw": 1.0})
    text(ax, 30400, 17350, "С", fontsize=9)
    ax.set_xlim(west, east)
    ax.set_ylim(south, north)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("План · размеры в мм, север вверху · отметки от чистого пола старого дома", loc="left", fontsize=10)  # fmt: skip


def layers(ax, a: float, b: float, top: float) -> None:  # noqa: ANN001
    """The deck over its slab between a and b, the boards' face at `top`."""
    under = top - pc.BOARD - pc.JOIST
    rect(ax, (a, 0, b, under - pc.SLAB), fc=FILL, ec=GREY, lw=0.4)
    rect(ax, (a, under - pc.SLAB, b, under), fc=CONCRETE, ec=INK, lw=0.5)
    x = a + 120
    while x < b - 60:
        rect(ax, (x, under, x + 60, under + pc.JOIST), fc="#9aa0a6", ec=INK, lw=0.4)
        x += 400
    rect(ax, (a, top - pc.BOARD, b, top), fc=WOOD, ec=INK, lw=0.6)


def across(ax) -> None:  # noqa: ANN001
    """Cut А–А at x = 16000, looking east: the lawn, the step, the deck, the house's deck."""
    s2, bs, an = pc.TREADS[1][1], pc.TOP[1][1], pc.TOP[1][3]
    rect(ax, (s2 - 1600, -700, an + 1500, 0), fc="#efe9dc", ec="none")
    ax.plot([s2 - 1600, s2], [0, 0], color=INK, lw=0.8)
    text(ax, s2 - 800, 70, "газон −0,500", fontsize=7, color=GREY)
    rect(ax, (s2, -300, bs, -150), fc=FILL, ec=GREY, lw=0.4)
    rect(ax, (s2 + pc.BOARD, -150, bs, pc.LOW - pc.BOARD), fc=CONCRETE, ec=INK, lw=0.5)
    rect(ax, (s2, 0, s2 + pc.BOARD, pc.LOW - pc.BOARD), fc=WOOD, ec=INK, lw=0.5)
    rect(ax, (s2, pc.LOW - pc.BOARD, bs, pc.LOW), fc=WOOD, ec=INK, lw=0.6)
    rect(ax, (bs, pc.LOW, bs + pc.BOARD, pc.FLOOR - pc.BOARD), fc=WOOD, ec=INK, lw=0.5)
    rect(ax, (bs + pc.BOARD, -300, bs + pc.BOARD + pc.KERB, pc.UNDER), fc=CONCRETE, ec=INK, lw=0.5)
    layers(ax, bs + pc.BOARD + pc.KERB, an - pc.KERB, pc.FLOOR)
    rect(ax, (an - pc.KERB, -300, an, pc.UNDER), fc=CONCRETE, ec=INK, lw=0.5)
    rect(ax, (bs, pc.FLOOR - pc.BOARD, an, pc.FLOOR), fc=WOOD, ec=INK, lw=0.6)
    rect(ax, (an, pc.FLOOR - 120, an + 1500, pc.FLOOR), fc=WOOD, ec=GREY, lw=0.5, alpha=0.6)
    text(ax, an + 800, pc.FLOOR - 260, "настил нового дома", fontsize=7, color=GREY)
    text(ax, (bs + an) / 2, pc.FLOOR + 90, "0,000 · доска 28, лаги 52, плита 120, засыпка", fontsize=7)  # fmt: skip
    text(ax, (s2 + bs) / 2, pc.LOW + 90, "−0,250", fontsize=7)
    dim(ax, s2, bs, -480)
    dim(ax, bs, an, -480)
    dim(ax, 0, pc.LOW, s2 - 250, "y", -1)
    dim(ax, pc.LOW, pc.FLOOR, s2 - 250, "y", -1)
    ax.set_xlim(s2 - 1700, an + 1600)
    ax.set_ylim(-760, 800)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Разрез А–А: ступень и настил (смотрим на восток)", loc="left", fontsize=9.5)


def along(ax) -> None:  # noqa: ANN001
    """Cut Б–Б along the ramp, looking east."""
    _, rs, _, rn = pc.RAMP
    deep = pc.BOARD + pc.JOIST + pc.SLAB
    rect(ax, (rs - 1200, -600, rn + 1600, 0), fc="#efe9dc", ec="none")
    ax.plot([rs - 1200, rs], [0, 0], color=INK, lw=0.8)
    for low, high, colour in ((-deep, -pc.BOARD - pc.JOIST, CONCRETE), (-pc.BOARD - pc.JOIST, -pc.BOARD, "#9aa0a6"), (-pc.BOARD, 0, WOOD)):  # fmt: skip
        band = [(rs, low), (rn, pc.FLOOR + low), (rn, pc.FLOOR + high), (rs, high)]
        ax.add_patch(Polygon(band, closed=True, fc=colour, ec=INK, lw=0.5))
    fill = [(rs + deep * (rn - rs) / pc.FLOOR, 0), (rn, 0), (rn, pc.FLOOR - deep)]
    ax.add_patch(Polygon(fill, closed=True, fc=FILL, ec=GREY, lw=0.4))
    layers(ax, rn, rn + 1500, pc.FLOOR)
    text(ax, rn + 750, pc.FLOOR + 110, "подиум 0,000", fontsize=7)
    text(ax, rs - 600, 80, "земля −0,500", fontsize=7, color=GREY)
    text(ax, (rs + rn) / 2, 560, "уклон 1:7,2 (14 %): подъём 500 на длине 3598; для 1:12 нужно 6,0 м", fontsize=7.5)  # fmt: skip
    dim(ax, rs, rn, -420)
    ax.set_xlim(rs - 1300, rn + 1700)
    ax.set_ylim(-700, 800)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Разрез Б–Б: пандус (смотрим на восток)", loc="left", fontsize=9.5)


NOTES = """Что здесь ваше и что я допустил сам
1. Контур, уровни, ступень и пандус — ваши, из файла от 27.12, миллиметр в миллиметр: верх 0,000 (пол старого дома), одна ступень 250 + 250 мм с проступью 300, пандус 2,5 × 3,6 м у восточного забора.
2. Настил — один на подиуме, площадке бассейна и у сауны: в модели сауны это термоясень. [ДОПУЩЕНИЕ] Доска террасная 28 × 140 вдоль подиума, алюминиевые лаги 40 × 60 на регулируемых опорах с шагом 400,
    под ними плита 120 мм на уплотнённой засыпке с бортом 200 мм по открытым краям. Торцы подиума и подступёнки закрыты той же доской. На пандусе доска лежит поперёк хода, с противоскользящими вставками.
3. Часть вашего объёма на уровне −0,250, которая попадает внутрь цоколя нового дома (3,84 × 1,54 м под крыльцом), я не делал: её не видно. Ступень вдоль дома осталась, она ведёт на крыльцо.
4. Ограждений и поручней нет: вы их убрали. Перепад у открытых краёв подиума и пандуса — до 0,5 м.
5. На что посмотреть: подъём ступени 250 мм выше удобного (150–180 мм); пандус 1:7,2 круче, чем 1:12, который берут для коляски и пожилых; водосточная труба старого дома стоит вплотную к началу пандуса.
6. Плиту, борт и основание подтверждает инженер. Свет и водоотвод с плиты (уклон 1 % от домов) не рисовал."""


def main() -> None:
    fig = plt.figure(figsize=(16.54, 11.69))
    fig.suptitle("Лестничный подиум · черновик 3 от 27.12.2026: ваш контур, настил как у сауны", x=0.03, ha="left", fontsize=14, fontweight="bold")  # fmt: skip
    plan(fig.add_axes((0.02, 0.36, 0.96, 0.57)))
    across(fig.add_axes((0.02, 0.19, 0.46, 0.15)))
    along(fig.add_axes((0.5, 0.19, 0.48, 0.15)))
    notes = fig.add_axes((0.03, 0.01, 0.94, 0.17))
    notes.axis("off")
    notes.text(0, 1, NOTES, va="top", fontsize=8.2, linespacing=1.4)
    for target in sys.argv[1:]:
        fig.savefig(target, dpi=110)


if __name__ == "__main__":
    main()
