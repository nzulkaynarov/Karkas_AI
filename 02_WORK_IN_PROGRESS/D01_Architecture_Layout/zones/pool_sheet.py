"""The sheet of the pool complex: the plan with sizes, two sections with levels, what is assumed.

Run with the CAD runtime Python: python pool_sheet.py <out.pdf> [<out.png>]
Everything is read from `pool_complex.py`, so the sheet cannot say another size than the model.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Rectangle

sys.path.insert(0, str(Path(__file__).parent))
import pool_complex as pc

INK, SOFT, STONE, WATER, CONCRETE, FILL, WOOD, LAWN = (
    "#2b2a27", "#8d8a82", "#e9dfc9", "#bfe0ea", "#b9b7b1", "#ddd2b8", "#b98a5e", "#dfe9d0",
)  # fmt: skip
STRIP = 800.0  # the sauna's decking strip east of the zone
SAUNA = 4000.0


def level(z: float) -> str:
    """A height as builders write it: from the clean floor of the old house, in metres."""
    v = (z - pc.FLOOR) / 1000
    return ("±" if abs(v) < 1e-9 else "+" if v > 0 else "−") + f"{abs(v):.3f}".replace(".", ",")


def dim(ax, a, b, off, text=None, side="h", size=7.5):  # noqa: ANN001
    """A size line between two points along x (`h`) or along the vertical (`v`), `off` away."""
    if side == "h":
        (x0, y), (x1, _) = a, b
        ax.plot([x0, x1], [y + off] * 2, color=INK, lw=0.6)
        for x in (x0, x1):
            ax.plot([x, x], [y + off - 90, y + off + 90], color=INK, lw=0.6)
            ax.plot([x, x], [y, y + off], color=SOFT, lw=0.3, ls=":")
        ax.text((x0 + x1) / 2, y + off + 60, text or f"{abs(x1 - x0):.0f}", ha="center", va="bottom", fontsize=size)  # fmt: skip
    else:
        (x, y0), (_, y1) = a, b
        ax.plot([x + off] * 2, [y0, y1], color=INK, lw=0.6)
        for y in (y0, y1):
            ax.plot([x + off - 90, x + off + 90], [y, y], color=INK, lw=0.6)
            ax.plot([x, x + off], [y, y], color=SOFT, lw=0.3, ls=":")
        ax.text(x + off - 60, (y0 + y1) / 2, text or f"{abs(y1 - y0):.0f}", ha="right", va="center", rotation=90, fontsize=size)  # fmt: skip


def mark(ax, x, z, lift=0.0):  # noqa: ANN001
    """A level mark on a section: a tick at the height, its number to the right of it."""
    ax.plot([x, x + 500], [z + lift] * 2, color=INK, lw=0.6)
    if lift:
        ax.plot([x, x], [z, z + lift], color=INK, lw=0.6)
    ax.text(x + 560, z + lift, level(z), ha="left", va="center", fontsize=7.5)


def plan(ax) -> None:  # noqa: ANN001
    W, L = pc.W, pc.L
    ax.add_patch(Rectangle((-2600, -1500), 2600, L + 3200, fc=LAWN, ec="none"))
    ax.text(-1500, L / 2, "газон · в 0,87 м от зоны бассейна — зона «Новый дом с мансардой»", rotation=90, ha="center", va="center", fontsize=7.5, color=SOFT)  # fmt: skip
    ax.add_patch(Rectangle((0, L), W, 1700, fc="#f1efe9", ec=SOFT, lw=0.5, ls="--"))
    ax.text(W / 2, L + 850, "зона «Летняя кухня с мангалом»", ha="center", va="center", fontsize=8, color=SOFT)  # fmt: skip
    ax.add_patch(Rectangle((1985, -1500), W - 1985 + STRIP + SAUNA, 1500, fc="#f1efe9", ec=SOFT, lw=0.5, ls="--"))  # fmt: skip
    ax.text(5200, -750, "зона «Лестничный подиум» · к веранде дома", ha="center", va="center", fontsize=8, color=SOFT)  # fmt: skip
    ax.add_patch(Rectangle((W, 0), STRIP, L + 1700, fc=WOOD, ec=SOFT, lw=0.5, alpha=0.55))
    ax.text(W + STRIP / 2, 6300, "настил сауны", rotation=90, ha="center", va="center", fontsize=7.5)  # fmt: skip
    ax.add_patch(Rectangle((W + STRIP, 0), SAUNA, L, fc="#e4e1da", ec=INK, lw=1.2))
    ax.text(W + STRIP + SAUNA / 2, L / 2, "Сауна и хозблок", rotation=90, ha="center", va="center", fontsize=9)  # fmt: skip
    for y0, y1, what in ((4300, 5500, "вход"), (880, 1500, "хозблок:\nфильтр, насос")):
        ax.text(W + STRIP + 250, (y0 + y1) / 2, what, ha="left", va="center", fontsize=7, color=INK)  # fmt: skip
    ax.plot([W + STRIP] * 2, [4300, 5500], color="#2a7f9e", lw=3)

    ax.add_patch(Rectangle((0, 0), W, L, fc=STONE, ec=INK, lw=1.0))
    c = pc.COPING
    ax.add_patch(Rectangle((pc.U0 - c, pc.V0 - c), pc.U1 - pc.U0 + 2 * c, pc.V1 - pc.V0 + 2 * c, fc="#f4ecd9", ec=SOFT, lw=0.5))  # fmt: skip
    ax.add_patch(Rectangle((pc.U0, pc.V0), pc.U1 - pc.U0, pc.V1 - pc.V0, fc=WATER, ec=INK, lw=1.0))  # fmt: skip
    for k in range(pc.TREADS + 1):
        x = pc.U1 - pc.TREAD * k
        ax.plot([x, x], [pc.V0, pc.V1], color=INK, lw=0.5)
    ax.annotate("", (pc.U1 - 1150, pc.V0 + 1750), (pc.U1 - 50, pc.V0 + 1750), arrowprops={"arrowstyle": "->", "lw": 0.7})  # fmt: skip
    ax.text(pc.U1 - 600, pc.V0 + 1900, "вниз", ha="center", fontsize=7)
    ax.add_patch(Rectangle((20, pc.V0 - 150), 270, pc.V1 - pc.V0 + 300, fc=WOOD, ec=INK, lw=0.6))
    ax.text(155, (pc.V0 + pc.V1) / 2, "скамья · ролета покрытия", rotation=90, ha="center", va="center", fontsize=6.5)  # fmt: skip
    for u in (2300, 4900):
        ax.add_patch(Rectangle((u - 150, pc.V0 - 260), 300, 260, fc="white", ec=INK, lw=0.6))
    ax.text(3600, pc.V0 - 130, "скиммеры", ha="center", va="center", fontsize=6.5)
    for u in (1500, 3500, 5300):
        ax.plot([u], [pc.V1 - 40], marker="v", ms=4, color=INK)
    for u in (2100, 4500):
        ax.plot([u], [pc.V1 - 40], marker="s", ms=4, mfc="#f3c64d", mec=INK)
    ax.text(3200, pc.V1 - 330, "▼ возврат воды   ■ свет под водой", ha="center", fontsize=6.5)
    ax.add_patch(Rectangle((3000, pc.V0 + 1650), 250, 250, fc="white", ec=INK, lw=0.6))
    ax.text(3125, pc.V0 + 1350, "донный слив", ha="center", fontsize=6.5)
    ax.text(3300, pc.V0 + 2600, f"вода {pc.DEPTH / 1000:.2f} м · зеркало 24,5 м² · 34 м³".replace(".", ","), ha="center", fontsize=8)  # fmt: skip
    ax.plot([pc.U1 - 1100, pc.U1 - 100], [pc.V0 - 150] * 2, color=INK, lw=2)
    ax.text(pc.U1 - 600, pc.V0 - 420, "поручень", ha="center", fontsize=6.5)
    for i in range(4):  # for scale only
        ax.add_patch(Rectangle((500 + i * 950, pc.V1 + 900), 700, 2000, fc="none", ec=SOFT, lw=0.6))
    ax.add_patch(Rectangle((4900, pc.V1 + 1500), 2000, 1000, fc="none", ec=SOFT, lw=0.6))
    ax.text(3950, pc.V1 + 3250, "терраса: шезлонги и стол — для масштаба, в файл не входят", ha="center", fontsize=6.5, color=SOFT)  # fmt: skip

    dim(ax, (0, 0), (pc.U0, 0), -2100)
    dim(ax, (pc.U0, 0), (pc.U1, 0), -2100)
    dim(ax, (pc.U1, 0), (W, 0), -2100)
    dim(ax, (0, 0), (W, 0), -2700, f"{W:.0f} — зона, размеченная владельцем")
    dim(ax, (W, 0), (W + STRIP, 0), -2100)
    dim(ax, (0, 0), (0, pc.V0), -3100, side="v")
    dim(ax, (0, pc.V0), (0, pc.V1), -3100, side="v")
    dim(ax, (0, pc.V1), (0, L), -3100, side="v")
    dim(ax, (0, 0), (0, L), -3700, side="v")
    dim(ax, (pc.U1 - pc.TREAD * pc.TREADS, pc.V1), (pc.U1, pc.V1), 380, "4 × 300", size=6.5)
    for label, (xa, ya, xb, yb) in (("А", (-2400, 2450, W + STRIP + 600, 2450)), ("Б", (3900, -1300, 3900, L + 600))):  # fmt: skip
        ax.plot([xa, xb], [ya, yb], color="#a23b2a", lw=0.7, ls=(0, (8, 4, 1, 4)))
        for x, y in ((xa, ya), (xb, yb)):
            ax.text(x, y, label, color="#a23b2a", fontsize=10, fontweight="bold", ha="center", va="center", bbox={"fc": "white", "ec": "none", "pad": 1})  # fmt: skip
    ax.annotate("С", (W + STRIP + SAUNA - 500, L + 1500), (W + STRIP + SAUNA - 500, L + 500), ha="center", fontsize=9, arrowprops={"arrowstyle": "->", "lw": 0.9})  # fmt: skip
    ax.set_xlim(-4100, W + STRIP + SAUNA + 200)
    ax.set_ylim(-3000, L + 1900)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("План · размеры в мм, север вверху", loc="left", fontsize=10)


def section(ax, along: str) -> None:  # noqa: ANN001
    """A cut through the middle of the basin: `x` looks north (А–А), `y` looks west (Б–Б)."""
    lo, hi, far = (pc.U0, pc.U1, pc.W) if along == "x" else (pc.V0, pc.V1, pc.L)
    s, top = pc.SHELL, pc.FLOOR - pc.COPING_T
    under = pc.FLOOR - pc.PAVE - pc.BED
    ax.add_patch(Rectangle((-2000, -2200), far + 4400, 2200, fc="#efe9dc", ec="none"))  # ground
    for a, b in ((min(pc.KERB, lo - s), lo - s), (hi + s, far - (0 if along == "x" else pc.KERB))):
        ax.add_patch(Rectangle((a, 0), b - a, under - pc.SLAB, fc=FILL, ec=SOFT, lw=0.4))
        ax.add_patch(Rectangle((a, under - pc.SLAB), b - a, pc.SLAB, fc=CONCRETE, ec=INK, lw=0.5))
    for a in () if along == "x" else (0.0, far - pc.KERB):  # along the basin its wall is the edge
        ax.add_patch(Rectangle((a, -300), pc.KERB, under + 300, fc=CONCRETE, ec=INK, lw=0.5))
    ax.add_patch(Rectangle((lo - s, pc.BOTTOM - s), hi - lo + 2 * s, s, fc=CONCRETE, ec=INK, lw=0.7))  # fmt: skip
    for a in (lo - s, hi):
        ax.add_patch(Rectangle((a, pc.BOTTOM), s, top - pc.BOTTOM, fc=CONCRETE, ec=INK, lw=0.7))
    ax.add_patch(Rectangle((lo, pc.BOTTOM), hi - lo, pc.WATER - pc.BOTTOM, fc=WATER, ec="none"))
    if along == "x":
        pts = [(hi - pc.TREAD * pc.TREADS, pc.BOTTOM), (hi, pc.BOTTOM)]
        for k in range(pc.TREADS):
            z = pc.WATER - pc.RISER * (k + 1)
            pts += [(hi - pc.TREAD * k, z), (hi - pc.TREAD * (k + 1), z)]
        ax.add_patch(Polygon(pts, fc=CONCRETE, ec=INK, lw=0.6))
        ax.add_patch(Rectangle((20, pc.FLOOR), 270, 400, fc=WOOD, ec=INK, lw=0.6))
        ax.text(155, pc.FLOOR + 480, "скамья\nс ролетой", ha="center", va="bottom", fontsize=6.5)
        ax.add_patch(Rectangle((far, 0), STRIP, pc.FLOOR, fc=WOOD, ec=INK, lw=0.5, alpha=0.6))
        ax.add_patch(Rectangle((far + STRIP, pc.FLOOR), 1500, 1500, fc="#e4e1da", ec=INK, lw=0.8))
        ax.text(far + STRIP + 750, pc.FLOOR + 750, "сауна", ha="center", va="center", fontsize=7.5)  # fmt: skip
        ax.text(far + STRIP / 2, pc.FLOOR - 330, "настил", ha="center", fontsize=6.5)
        ax.plot([-2000, 0], [0, 0], color=INK, lw=0.8)
        ax.text(-1000, 60, "газон", ha="center", fontsize=7, color=SOFT)
    else:
        ax.add_patch(Rectangle((-1500, 0), 1500, pc.FLOOR, fc="#f1efe9", ec=SOFT, lw=0.5, ls="--"))
        ax.text(-750, pc.FLOOR / 2, "подиум", ha="center", va="center", fontsize=7, color=SOFT)
        ax.add_patch(Rectangle((far, 0), 1700, pc.FLOOR, fc="#f1efe9", ec=SOFT, lw=0.5, ls="--"))
        ax.text(far + 850, pc.FLOOR / 2, "летняя кухня", ha="center", va="center", fontsize=7, color=SOFT)  # fmt: skip
    for a, b in ((0, lo), (hi, far)):
        ax.add_patch(Rectangle((a, pc.FLOOR - pc.PAVE), b - a, pc.PAVE, fc="#f4ecd9", ec=INK, lw=0.5))  # fmt: skip
    ax.plot([lo, hi], [pc.WATER] * 2, color="#2a7f9e", lw=1.0)
    mark(ax, lo + 500, pc.WATER, -220)
    mark(ax, lo + 500, pc.BOTTOM, 220)
    ax.text((lo + hi) / 2 + 300, (pc.WATER + pc.BOTTOM) / 2, f"вода {pc.DEPTH:.0f}", ha="center", va="center", fontsize=7.5)  # fmt: skip
    mark(ax, hi + 150, pc.FLOOR, 330)
    ax.text(far + (2400 if along == "x" else 1800), -1700, f"земля {level(pc.GROUND)}", ha="right", fontsize=7, color=SOFT)  # fmt: skip
    dim(ax, (lo, pc.BOTTOM - s), (hi, pc.BOTTOM - s), -420)
    if along == "y":
        dim(ax, (hi, pc.BOTTOM - s), (far, pc.BOTTOM - s), -420)
        dim(ax, (0, pc.BOTTOM - s), (lo, pc.BOTTOM - s), -420)
    ax.set_xlim(-2100, far + 2500)
    ax.set_ylim(-2300, 2300 if along == "x" else 1600)
    ax.set_aspect("equal")
    ax.axis("off")
    name = "А–А, вдоль чаши (смотрим на север)" if along == "x" else "Б–Б, поперёк (смотрим на запад)"  # fmt: skip
    ax.set_title(f"Разрез {name}", loc="left", fontsize=10)


NOTES = """Что решено в черновике и что я допустил сам
• Чаша 3,5 × 7,0 м лежит поперёк зоны: до сауны 1,5 м прохода (0,7 м мощения и 0,8 м настила сауны), от воды до летней кухни — терраса 3,8 м. Зона, сауна, её настил и веранда не тронуты.
• Отметка 0,000 — чистый пол старого дома; терраса бассейна вровень с ним и с настилом сауны.
• [ДОПУЩЕНИЕ] Вода 1,40 м по всей чаше, дно ровное: можно стоять взрослому, нырять нельзя.
• [ДОПУЩЕНИЕ] Скиммерная чаша: вода на 100 мм ниже борта, два скиммера в южной стене, три возвратные форсунки и два прожектора 12 В в северной, донный слив.
• [ДОПУЩЕНИЕ] Вход в воду — четыре ступени во всю ширину у сауны (проступь 300, подъём 280), поручень.
• [ДОПУЩЕНИЕ] Автоматическое покрытие-жалюзи: ролета в скамье у западного торца. Защищает ребёнка только когда закрыто.
• [ДОПУЩЕНИЕ] Отделка: чаша — стеклянная мозаика, борт и терраса — травертин с нескользящей поверхностью, как подступёнок настила сауны.
• Оборудование (фильтр, насос, шкаф химии) уже стоит в хозблоке сауны, до чаши 2–4 м. Трубы, подогрев, электрика и автоматика — отдельным шагом, таблицами разделов над этим объектом.
• Нужна подпись инженера: железобетон чаши (стены и дно 250 мм — допущение), гидроизоляция, основание и уравнивание потенциалов. Я этого не подтверждаю."""


def main() -> None:
    fig = plt.figure(figsize=(16.54, 11.69))
    fig.suptitle("Бассейный комплекс · вариант Б · первый черновик от 27.12.2026", x=0.03, ha="left", fontsize=14, fontweight="bold")  # fmt: skip
    plan(fig.add_axes((0.02, 0.27, 0.50, 0.66)))
    section(fig.add_axes((0.53, 0.62, 0.45, 0.31)), "x")
    section(fig.add_axes((0.53, 0.30, 0.45, 0.29)), "y")
    notes = fig.add_axes((0.03, 0.02, 0.94, 0.25))
    notes.axis("off")
    notes.text(0, 1, NOTES, va="top", fontsize=8.6, linespacing=1.4)
    for target in sys.argv[1:]:
        fig.savefig(target, dpi=110)


if __name__ == "__main__":
    main()
