"""The sheets of the one standard: the materials and the doors of every building.

<cad python> standard_sheet.py <out.pdf> [<new house.ifc>]
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle
from water_sheet import GREY, INK, RED, page

STANDARD = Path(__file__).resolve().parents[1] / "material_standard.csv"
#: where, the opening or the leaf as it is, the leaf as it will be, what is done
ROOMS = [
    ("Старый дом", "Детская", "проём 900", "900", "проём 1000 × 2100, перегородка ещё не построена"),
    ("Старый дом", "Мастер-спальня", "проём 900", "900", "проём 1000 × 2100, перегородка ещё не построена"),
    ("Старый дом", "Ванная", "проём 700", "700", "проём 800 × 2100, сдвинут на 100 к ванне"),
    ("Старый дом", "Душевая/стирка", "проём 864 × 2230", "700", "проём есть: заложить 64 сбоку и 130 сверху"),
    ("Новый дом, 1 этаж", "Спальня №1", "674", "900", "проём 1000 × 2100"),
    ("Новый дом, 1 этаж", "Два санузла", "574", "700", "проём 800 × 2100"),
    ("Новый дом, мансарда", "Три двери: спальни и западный блок", "674", "900", "проём 1000 × 2100, два шкафа в проходе: глубина 500 вместо 600"),
    ("Новый дом, мансарда", "Два санузла, кладовая", "574", "700", "проём 800 × 2100"),
    ("Новый дом, мансарда", "Гардеробная", "674", "700", "900 не встаёт: рядом кровать с тумбой"),
    ("Сауна", "Санузел", "700 × 1940", "700", "заказать высотой 2000"),
]  # fmt: skip
OUTER = [
    ("Старый дом", "Главный вход", "проём 1225 × 2506", "створка 900 и узкая глухая часть сбоку"),
    ("Старый дом", "Кухня", "проём 859 × 2434", "одна створка, сверху глухое стекло"),
    ("Старый дом", "Котельная", "проём 846 × 2435", "одна створка, низ глухой 900"),
    ("Новый дом", "Главный вход", "проём 900 × 2050", "одна створка"),
    ("Новый дом", "Котельная", "проём 900 × 2100", "одна створка, низ глухой 900"),
    ("Новый дом", "Балкон", "проём 960 × 2100", "одна створка"),
]  # fmt: skip


def table(fig, x: list[float], y: float, head: list[str], rows: list, step: float) -> float:  # noqa: ANN001
    for at, t in zip(x, head, strict=True):
        fig.text(at, y, t, fontsize=8.5, color=GREY)
    for row in rows:
        y -= step
        for at, t in zip(x, row, strict=True):
            fig.text(at, y, t, fontsize=9.5, color=INK, va="center")
    return y


def materials(fig) -> None:  # noqa: ANN001
    with STANDARD.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter=";"))
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    y, group = 0.915, ""
    for r in rows:
        y -= 0.0258
        if r["группа"] != group:
            group = r["группа"]
            y -= 0.006
            ax.plot([0.03, 0.97], [y + 0.0165] * 2, color="#d5d8da", lw=0.6)
            ax.text(0.03, y, group, fontsize=10, weight="bold", color=INK, va="center")
        colour = tuple(int(v) / 255 for v in r["цвет"].split(","))
        ax.add_patch(Rectangle((0.15, y - 0.0095), 0.035, 0.019, fc=colour, ec="#9aa0a5", lw=0.5))
        ax.text(0.20, y, r["материал"], fontsize=10, color=INK, va="center")
        ax.text(0.52, y, r["где применять"], fontsize=9.5, color=INK, va="center")
    ax.text(0.03, 0.035, "Своё остаётся там, где нужно по делу: печной кирпич мангала, бронзовое стекло и камень в парной, мозаика бассейна, техника, ткани, растения.", fontsize=9, color=GREY)  # fmt: skip


def floors(fig, path: str) -> None:  # noqa: ANN001
    """Both floors of the new house cut 1200 above the floor, every door with its leaf and swing."""
    import ifcopenshell
    import ifcopenshell.geom
    import numpy as np
    from shapely import polygonize_full
    from shapely.geometry import LineString, MultiLineString
    from shapely.ops import unary_union

    f = ifcopenshell.open(path)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    solid = ("Наружные стены", "Стены мансарды", "Перегородки", "Колонны")
    things = ("Шкафы", "Диван", "Кровати", "Кухня", "Сантехника", "Тумбы", "Лестница на")
    swing = {  # the hinge end along the wall (0 or 1) and the side the leaf opens to
        "Дверь спальни №1": (1, 1), "Дверь санузла №5": (0, -1), "Дверь общего санузла": (1, -1),
        "Дверь восточной спальни": (0, 1), "Дверь западного блока": (1, 1),
        "Дверь западной спальни": (1, 1), "Дверь западного санузла": (0, -1),
        "Дверь кладовой": (1, -1), "Дверь гардеробной": (0, 1), "Дверь восточного санузла": (1, 1),
    }  # fmt: skip
    for n, (z, title) in enumerate(((1700.0, "1 этаж"), (4900.0, "Мансарда"))):
        ax = fig.add_axes((0.02 + n * 0.49, 0.03, 0.47, 0.88))
        ax.set_xlim(5700, 15000)
        ax.set_ylim(15000, 25100)
        ax.set_aspect("equal")
        ax.axis("off")
        ax.set_title(title, fontsize=12, color=INK)
        for e in f.by_type("IfcElement"):
            if not e.Representation:
                continue
            wall, low = e.Name.startswith(solid), e.Name.startswith(things)
            door = e.Name.startswith(("Дверь", "Входная"))
            if not (wall or low or door):
                continue
            g = ifcopenshell.geom.create_shape(settings, e).geometry
            v = np.array(g.verts).reshape(-1, 3) * 1000
            t = np.array(g.faces).reshape(-1, 3)
            if door:
                a, b = v.min(0), v.max(0)
                if not a[2] < z < b[2]:
                    continue
                k = 0 if b[0] - a[0] > b[1] - a[1] else 1
                wide, across = b[k] - a[k], (a[1 - k] + b[1 - k]) / 2
                inner = e.Name in swing
                colour = RED if inner else "#1f6fa8"
                if inner:
                    end, side = swing[e.Name]
                    pin = b[k] if end else a[k]
                    turn = np.linspace(0, np.pi / 2, 30)
                    u = pin + (-1 if end else 1) * wide * np.cos(turn)
                    w = across + side * wide * np.sin(turn)
                    path_ = (u, w) if k == 0 else (w, u)
                    ax.plot(*path_, color=colour, lw=0.7)
                    leaf = ([pin, pin], [across, across + side * wide])
                    ax.plot(*(leaf if k == 0 else leaf[::-1]), color=colour, lw=2)
                else:
                    line = ([a[k], b[k]], [across, across])
                    ax.plot(*(line if k == 0 else line[::-1]), color=colour, lw=3)
                name = {"Дверь на балкон": "балкон"}.get(e.Name, "вход" if "Вход" in e.Name else "котельная")  # fmt: skip
                label = ("900" if wide > 850 else "700") if inner else name
                at = [(a[k] + b[k]) / 2, across + (swing[e.Name][1] * wide * 0.42 if inner else -330 if k == 0 else -480)]  # fmt: skip
                if k == 1:
                    at = at[::-1]
                ax.text(*at, label, fontsize=9, weight="bold", color=colour, ha="center", va="center", zorder=9)  # fmt: skip
                continue
            if low:
                floor = 500.0 if z < 3000 else 3700.0
                near = (v[t][:, :, 2].max(1) > floor) & (
                    v[t][:, :, 2].min(1) < floor + (2300 if e.Name.startswith("Шкафы") else 1100)
                )
                shapes = [LineString(p[[0, 1, 2, 0], :2]) for p in v[t][near]]
                if shapes:
                    hull = unary_union([s.convex_hull for s in shapes if s.length > 1])
                    for p in getattr(hull, "geoms", [hull]):
                        if p.geom_type == "Polygon":
                            ax.fill(*p.exterior.xy, fc="#f0ece4", ec="#c9c2b4", lw=0.5, zorder=1)
                continue
            cuts = []
            for tri in v[t]:
                d = tri[:, 2] - z
                if d.min() < 0 < d.max():
                    ends = []
                    for i, j in ((0, 1), (1, 2), (2, 0)):
                        if d[i] * d[j] < 0:
                            ends.append(tri[i] + (tri[j] - tri[i]) * d[i] / (d[i] - d[j]))
                    if len(ends) == 2:
                        cuts.append([tuple(p[:2].round(1)) for p in ends])
            if cuts:
                lines = unary_union(MultiLineString(cuts))
                from shapely import make_valid

                area = make_valid(polygonize_full([lines])[0])
                for p in getattr(area, "geoms", [area]):
                    inside = p.representative_point()
                    hits = sum(
                        (y0 > inside.y) != (y1 > inside.y)
                        and inside.x < (x1 - x0) * (inside.y - y0) / (y1 - y0) + x0
                        for (x0, y0), (x1, y1) in cuts
                    )
                    if hits % 2 and p.geom_type == "Polygon":
                        ax.fill(*p.exterior.xy, fc="#6d7379", ec=INK, lw=0.4, zorder=2)
    fig.text(0.5, 0.025, "Красным межкомнатные двери: ширина полотна и ход створки. Синим наружные, алюминий со стеклопакетом. Сторона открывания [ДОПУЩЕНИЕ].", fontsize=9.5, color=INK, ha="center")  # fmt: skip


def main() -> None:
    with PdfPages(sys.argv[1]) as pdf:
        fig = page("Один набор материалов для двух домов и всех построек")
        materials(fig)
        pdf.savefig(fig)
        fig = page("Двери: один типоразмер на каждое назначение")
        fig.text(0.03, 0.915, "Межкомнатные: полотно 900 × 2000, в санузлы и кладовые 700 × 2000, одно влагостойкое полотно светлого цвета (мм)", fontsize=11, weight="bold")  # fmt: skip
        y = table(fig, [0.03, 0.19, 0.42, 0.56, 0.64], 0.885, ["дом", "дверь", "сейчас", "полотно", "что делается"], ROOMS, 0.027)  # fmt: skip
        y -= 0.06
        fig.text(0.03, y, "Наружные: одна система, алюминий с терморазрывом и стеклопакетом, графит RAL 7016", fontsize=11, weight="bold")  # fmt: skip
        y = table(fig, [0.03, 0.19, 0.42, 0.64], y - 0.03, ["дом", "дверь", "проём", "что ставится"], OUTER, 0.027)  # fmt: skip
        y -= 0.06
        fig.text(0.03, y, "[ДОПУЩЕНИЕ] — проверить", fontsize=11, weight="bold")
        for t in (
            "900 и 700 приняты как ширина полотна; проём в стене на 100 мм шире.",
            "Проёмы старого дома под наружные двери в кирпиче не трогаются: ширина створки идёт по проёму, система и цвет одни.",
            "Материал кровли старого дома не назван: если её будут менять, ставить тот же графитовый фальц.",
            "Цвет рам окон, которые уже стоят в старом доме, не назван.",
            "Для дверей обеих котельных требования к притоку воздуха и открыванию подтверждает газовая организация.",
        ):  # fmt: skip
            y -= 0.026
            fig.text(0.03, y, "· " + t, fontsize=9.5)
        pdf.savefig(fig)
        if len(sys.argv) > 2:
            fig = page("Новый дом: где какая дверь")
            floors(fig, sys.argv[2])
            pdf.savefig(fig)
        plt.close("all")


if __name__ == "__main__":
    main()
