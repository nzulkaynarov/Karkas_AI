"""The sheet of the stair podium's second draft: plan, two sections, what is assumed.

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
    "travertine": "#efe6d2", "dark_metal": "#2b2b2d",
}  # fmt: skip
STEP, BLUE, NEW = "#dccba6", "#2e7d9a", "#2e7d32"


def level(z: float) -> str:
    v = (z - pc.FLOOR) / 1000
    return ("±" if abs(v) < 1e-9 else "+" if v > 0 else "−") + f"{abs(v):.3f}".replace(".", ",")


def tops(ax: Any, zone: dict[str, Any]) -> None:
    """Every piece of stone that is walked on, as the model has it."""
    for p in sorted(zone["parts"], key=lambda p: p["poly"][2][1]):
        tread = "проступи" in p["element"]
        if p["mat"] != "travertine" or not (tread or "Мощение" in p["element"]):
            continue
        xs = [x - pc.X0 for x, _ in p["poly"]]
        box = (min(xs), p["y0"] - pc.Y0, max(xs), p["y1"] - pc.Y0)
        colour = STEP if tread else FILL["travertine"]
        rect(ax, box, fc=colour, ec=INK if tread else colour, lw=0.6)


def arrow(ax: Any, tail: tuple[float, float], tip: tuple[float, float], colour: str = INK) -> None:
    ax.annotate("", tip, tail, arrowprops={"arrowstyle": "->", "color": colour, "lw": 1.0})


def plan(ax: Any, zone: dict[str, Any]) -> None:
    low = -2300
    rect(ax, (-3900, low, 11900, 8000), fc="#e3efd9", ec="none")
    rect(ax, (-3900, low, 8090, 0), fc="#cfcfcf", ec=INK, lw=0.8)
    text(ax, 3600, -1100, "Старый дом", fontsize=8.5, color="#333")
    rect(ax, (-3900, 0, -925, 500), fc="#cdbfdc", ec=GREY, lw=0.4)
    text(ax, -2600, 250, "гряда у стены", fontsize=6.5, color="#555")
    rect(ax, (10775, low, 11715, 3292), fc="#cdbfdc", ec=GREY, lw=0.4)
    text(ax, 11245, 1000, "гряда у забора", rotation=90, fontsize=6.5, color="#555")
    rect(ax, (-1985, 6392, 6015, 8000), fc=DECK, ec=GREY, lw=0.5)
    rect(ax, (-1685, 7092, 5315, 8000), fc=WATER, ec=INK, lw=0.7)
    text(ax, 1800, 7550, "бассейн", fontsize=8)
    rect(ax, (6015, 5142, 11675, 6392), fc="#d9b48f", ec=INK, lw=0.8)
    text(ax, 10500, 6000, f"площадка сауны {level(pc.FLOOR)}", fontsize=7, color="#333")
    rect(ax, (6815, 6392, 10815, 8000), fc="#cfcfcf", ec=INK, lw=0.8)
    text(ax, 8800, 7300, "Сауна и хозблок", fontsize=8, color="#333")
    ax.plot([8340, 9180], [6392, 6392], color=BLUE, lw=4)
    text(ax, 8760, 6620, "дверь хозблока", fontsize=6, color=BLUE)
    ax.plot([11825, 11825], [low, 8000], color=GREY, lw=3)
    tops(ax, zone)
    rect(ax, (300, 0, 8050, 3500), fc="#e4e8ea", ec=INK, lw=1.0)
    text(ax, 4200, 1800, f"Веранда {level(pc.FLOOR)}", fontsize=9, color="#333")
    rect(ax, (6765, 3992, 7465, 4692), fc="none", ec=INK, lw=1.0)
    ax.add_patch(Circle((7115, 4342), 300, fc="none", ec=GREY, lw=0.6, ls="--"))
    text(ax, 7115, 4342, "люк над\nколодцем", fontsize=5.5)
    # the ramp
    s, n, w, e = pc.RAMP_S, pc.RAMP_N, pc.RAMP_W, pc.RAMP_E
    rect(ax, (w, s, e, n), fc="#b9b6af", ec=INK, lw=0.8)
    rect(ax, (w + pc.CURB, s, e - pc.CURB, n), fc=FILL["travertine"], ec=INK, lw=0.5)
    arrow(ax, ((w + e) / 2, s + 200), ((w + e) / 2, n - 200))
    text(ax, (w + e) / 2 + 190, 2300, "пандус 1:12, подъём 0,5 м", rotation=90, fontsize=7.5, weight="bold")  # fmt: skip
    text(ax, 8240, 60, "труба", fontsize=5, color="#555", ha="center")
    rect(ax, (8195, -98, 8275, -18), fc="#777", ec=INK, lw=0.4)
    # railings: the sauna's that stay, the new ones, the piece that goes
    ax.plot([9515, 11635], [5162, 5162], color=INK, lw=2.2)
    ax.plot([8050, w], [3520, 3520], color=NEW, lw=2.6)
    for u in (w + 50, e - 50):
        ax.plot([u, u], [s, n], color=NEW, lw=1.4)
    ax.plot([6015, 6015, 8015], [6382, 5162, 5162], color=RED, lw=1.8, ls=":")
    rect(ax, (8015, 4542, 9515, 5142), fc="none", ec=RED, lw=1.0, ls=":")
    rect(ax, (-1300, 0, 300, 1510), fc="none", ec=RED, lw=1.0, ls=":")
    text(ax, -1900, 1750, "крыльцо убрано;\nдверь закрыть наглухо", fontsize=7, color=RED)
    text(ax, 10250, 4600, "ступени сауны\nубраны", fontsize=6.5, color=RED)
    text(ax, 7000, 5350, "ограждение сауны снято", fontsize=6.5, color=RED)
    # the edges of the podium, the doors, the ways
    ax.plot([700, 700], [3500, 6392], color=INK, lw=1.0)
    ax.plot([700, 6015], [6392, 6392], color=INK, lw=0.8)
    ax.plot([d - pc.X0 for d in GARDEN_DOOR], [3500, 3500], color=BLUE, lw=4)
    ax.plot([300, 300], [d - pc.Y0 for d in WEST_DOOR], color=RED, lw=3)
    mid = sum(GARDEN_DOOR) / 2 - pc.X0
    arrow(ax, (mid, 3300), (mid, 6700), BLUE)
    arrow(ax, (-400, 5600), (1100, 5600))
    arrow(ax, (5300, 5800), (7900, 5800), BLUE)
    text(ax, 2300, 5650, f"подиум {level(pc.FLOOR)}", fontsize=10, weight="bold")
    text(ax, -2700, 4300, f"газон {level(pc.GROUND)}", fontsize=8, color="#555")
    text(ax, mid - 90, 3850, "выход с веранды", fontsize=6.5, color=BLUE, ha="right")
    rect(ax, (0, 0, pc.W, pc.D), fc="none", ec=RED, lw=1.1, ls="--")
    # sizes
    dim(ax, 0, 350, 6050, "x", 1)
    dim(ax, 350, 700, 6050, "x", 1)
    dim(ax, 700, w, 4850, "x", 1)
    dim(ax, 3500, 6392, 1300, "y", 1)
    dim(ax, 0, 6392, -300, "y", -1)
    dim(ax, s, n, 9900, "y", 1)
    dim(ax, s, 0, 9700, "y", -1)
    dim(ax, w, e, -1150, "x", -1)
    dim(ax, w + pc.CURB, e - pc.CURB, -600, "x", 1)
    dim(ax, 5142, 6392, 10000, "y", 1)
    arrow(ax, (-3500, 6500), (-3500, 7500))
    text(ax, -3500, 7700, "С", fontsize=9)
    ax.set_xlim(-3950, 11950)
    ax.set_ylim(low, 8000)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("План · размеры в мм · красный пунктир — ваша зона, красные точки — что убрано, зелёное — новые ограждения и поручни", fontsize=9.5, weight="bold", loc="left")  # fmt: skip


def cut(ax: Any, zone: dict[str, Any], v: float) -> None:
    """Every body the plane y = v goes through, straight from the description."""
    y = pc.Y0 + v
    for p in zone["parts"]:
        if p.get("axis") is None and p["y0"] < y < p["y1"]:
            ax.add_patch(Polygon([(x - pc.X0, z) for x, z in p["poly"]], closed=True, fc=FILL[p["mat"]], ec=INK, lw=0.5))  # fmt: skip


def mark(ax: Any, x: float, z: float, words: str = "", side: int = 1) -> None:
    ax.plot([x, x + side * 260], [z, z], color=RED, lw=0.6)
    ax.annotate("", (x + side * 80, z), (x + side * 80, z + 130), arrowprops={"arrowstyle": "->", "color": RED, "lw": 0.6})  # fmt: skip
    text(ax, x + side * 120, z + 150, f"{level(z)}{' ' + words if words else ''}", fontsize=6.5, color=RED, ha="left" if side > 0 else "right")  # fmt: skip


def ramp(ax: Any, zone: dict[str, Any], v: float) -> None:
    """The bodies of the ramp where the plane y = v crosses them."""
    y = pc.Y0 + v
    for p in zone["parts"]:
        if p.get("axis") != "x":
            continue
        ring = p["poly"]
        hits = []
        for (y0, z0), (y1, z1) in zip(ring, ring[1:] + ring[:1], strict=True):
            if min(y0, y1) <= y <= max(y0, y1) and y0 != y1:
                hits.append(z0 + (z1 - z0) * (y - y0) / (y1 - y0))
        if len(hits) >= 2:
            box = (p["y0"] - pc.X0, min(hits), p["y1"] - pc.X0, max(hits))
            rect(ax, box, fc=FILL[p["mat"]], ec=INK, lw=0.5)


def section(ax: Any, zone: dict[str, Any]) -> None:
    """West to east through the podium."""
    rect(ax, (-1500, -420, 11000, 0), fc="#ded5c0", ec="none")
    cut(ax, zone, 4300.0)
    ramp(ax, zone, 4300.0)
    for x, z in ((3000, 500), (-1300, 0), (10000, 0)):
        mark(ax, x, z)
    for z in (0, pc.RISE, 2 * pc.RISE):
        dim(ax, z, z + pc.RISE, -250, "y", -1)
    layers = "травертин 30\nстяжка 50\nплита 120\nуплотнённая засыпка 300"
    ax.annotate(layers, (4300, 330), (3850, 960), fontsize=6.5, ha="left", va="center", arrowprops={"arrowstyle": "-", "lw": 0.5})  # fmt: skip
    ax.set_xlim(-1500, 11000)
    ax.set_ylim(-430, 1600)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(
        "Разрез по подиуму и пандусу, с запада на восток, через люк",
        fontsize=9.5,
        weight="bold",
        loc="left",
    )


def along(ax: Any, zone: dict[str, Any]) -> None:
    """The ramp along its length, south to north, every body of it."""
    s, n = pc.RAMP_S, pc.RAMP_N
    rect(ax, (s - 900, -420, n + 1500, 0), fc="#ded5c0", ec="none")
    rect(ax, (n, 0, n + 1250, 500), fc="#d9b48f", ec=INK, lw=0.6)
    text(ax, n + 625, 250, "площадка\nсауны", fontsize=6.5)
    for p in zone["parts"]:
        if p.get("axis") == "x" and p["y0"] - pc.X0 < pc.RAMP_W + 150:
            if "стенки" in p["element"]:
                continue
            ax.add_patch(Polygon([(y - pc.Y0, z) for y, z in p["poly"]], closed=True, fc=FILL[p["mat"]], ec=INK, lw=0.4))  # fmt: skip
    mark(ax, s - 700, 0)
    mark(ax, n + 700, 500)
    dim(ax, s, n, -330, "x", 1)
    ax.plot([0, 0], [-100, 1300], color=RED, lw=1.0, ls="--")
    text(ax, -60, 1330, "край вашей зоны", fontsize=6.5, color=RED)
    text(ax, 2600, 1420, "поручни 900 и 650", fontsize=6.5)
    ax.set_xlim(s - 900, n + 1500)
    ax.set_ylim(-430, 1600)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Разрез по пандусу, с юга на север", fontsize=9.5, weight="bold", loc="left")


NOTES = """Что изменилось по вашему слову и что я допустил сам
1. Один подъём: либо широкий сход с газона (3 подъёма по 167 мм), либо пандус. Дальше веранда, подиум, терраса бассейна, сауна и кухня — на одном уровне, без ступеней.
2. Убраны: крыльцо у западной двери веранды, сход в нижний дворик, сам дворик и ступени у площадки сауны — на их месте поднимается пандус.
3. Угол между подиумом, верандой и сауной поднят до общего пола, как в вашем объёме зоны: иначе там оставалась огороженная яма. Поэтому западная половина ограждения сауны (3,2 м) снята: перепада за ней больше нет.
4. Дренажный колодец остаётся на месте под полом: над ним горловина и люк 700 × 700, закрытый тем же камнем. Лоток от водостока сауны до засыпки заменить трубой Ø110.
5. Западная дверь веранды теперь выходит к перепаду 0,5 м без ступеней. Её надо закрыть наглухо или поставить перед ней ограждение; веранду я не менял.
6. Пандус: уклон 1:12, длина 6,0 м, ширина в чистоте 1,0 м, бортики 100 мм, поручни с двух сторон на 900 и 650 мм. Приходит в проём, который уже есть в ограждении сауны, напротив двери хозблока. За вашу зону выходит к югу на 0,86 м; если уместить его в зону, уклон станет 1:10 — для пожилых круто.
7. Водосточная труба на углу дома стоит в 40 мм от стенки пандуса: её слив надо повернуть от пандуса, иначе зимой у начала подъёма будет лёд.
8. [ДОПУЩЕНИЕ] Плита 120 мм на уплотнённой засыпке, стенки пандуса 100 мм; основание и армирование подтверждает инженер. Дорожку к началу пандуса и свет не рисовал."""


def main() -> None:
    zone = pc.build()
    fig = plt.figure(figsize=(16.54, 11.69))
    fig.suptitle("Лестничный подиум · один подъём и пандус · второй черновик от 27.12.2026", x=0.03, ha="left", fontsize=14, fontweight="bold")  # fmt: skip
    plan(fig.add_axes((0.02, 0.34, 0.96, 0.59)), zone)
    section(fig.add_axes((0.02, 0.2, 0.5, 0.125)), zone)
    along(fig.add_axes((0.54, 0.2, 0.44, 0.125)), zone)
    notes = fig.add_axes((0.03, 0.01, 0.94, 0.18))
    notes.axis("off")
    notes.text(0, 1, NOTES, va="top", fontsize=8.0, linespacing=1.35, wrap=True)
    for target in sys.argv[1:]:
        fig.savefig(target, dpi=110)


if __name__ == "__main__":
    main()
