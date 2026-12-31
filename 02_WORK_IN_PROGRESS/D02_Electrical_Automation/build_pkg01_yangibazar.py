"""The contractor's package «Электрика»: the task and request for a price, the sheets, the scheme.

Everything is counted from the section's table of points (`eo_points.csv`) by
`calc_electrical_yangibazar.py`, which is run before this script:
  01_TZ_and_RFQ.pdf: what is to be done, how much, what the engineer signs;
  02_Drawings.pdf: the fitter's sheets ЭО (`services/electrical_sheets.py`);
  03_Schematics_Bindings.pdf: the one-line scheme, the cable journal, the ties with others.
"""

from __future__ import annotations

import html
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from weasyprint import HTML

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WIP_D02 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation"
for folder in (REPO_ROOT, WIP_D02):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from calc_electrical_yangibazar import (  # noqa: E402
    HOUSE_PANEL,
    LOW_PANEL,
    MAIN_PANEL,
    STAGE_1,
    read_section,
)

from karkas_ai.services import electrical, electrical_sheets  # noqa: E402
from scripts.build_deliverable import (  # noqa: E402
    archive_existing_files,
    read_draft_version,
)

DELIV_PKG01 = REPO_ROOT / "03_DELIVERABLES" / "PKG_01_Electrical"
ARCHIVE_PKG01 = REPO_ROOT / "99_ARCHIVE" / "PKG_01_Electrical"
PKG_VERSION = read_draft_version(DELIV_PKG01, "v1.1")
SUMMARY_PATH = WIP_D02 / "electrical_summary.json"
INK, LINE, RED = "#1b1a17", "#b8b4ab", "#b3261e"

CSS = f"""
@page {{ margin: 13mm 13mm 30mm }}
body {{ font: 9pt/1.4 "DejaVu Sans", sans-serif; color: {INK}; margin: 0 }}
h1 {{ font-size: 14pt; margin: 0 0 1mm }}
svg {{ display: block }}
h2 {{ font-size: 11pt; margin: 5mm 0 1.5mm; break-after: avoid }}
.sub {{ color: #55524b; margin: 0 0 3mm }}
table {{ border-collapse: collapse; width: 100% }}
tr {{ break-inside: avoid }}
td, th {{ border: .2mm solid {LINE}; padding: 1mm 1.6mm; text-align: left; vertical-align: top }}
th {{ background: #f0eee9 }}
.n {{ text-align: right; white-space: nowrap }}
.red {{ color: {RED} }}
ul {{ margin: 0; padding-left: 5mm }}
"""


def _e(text: object) -> str:
    return html.escape(str(text))


def _page(size: str, title: str, body: str) -> str:
    sub = f"Старый дом · версия {_e(PKG_VERSION)} · размеры в мм, длины кабеля в м"
    return (
        f'<!doctype html><html lang="ru"><meta charset="utf-8"><style>{CSS}'
        f"@page {{ size: {size} }}</style><h1>{_e(title)}</h1>"
        f'<p class="sub">{sub}</p>{body}</html>'
    )


def _list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{_e(x)}</li>" for x in items) + "</ul>"


def works(eo: electrical.Electrics, summary: dict[str, Any]) -> list[tuple[str, str, str]]:
    """What the contractor prices: the work, its unit, how much of it."""
    count = {
        kind: sum(p.kind == kind for p in eo.points)
        for kind in ("socket", "socket_wet", "switch", "light", "outlet", "sensor")
    }
    rules = electrical.rules()
    buttons = bool((rules.get("wiring") or {}).get("buttons"))
    bought = {name: n for name, _, n in electrical.materials(eo)}
    cables = {name: n for name, n in bought.items() if name.startswith("Кабель ")}
    power = sum(n for name, n in cables.items() if name.startswith("Кабель ВВГ"))
    low = sum(n for name, n in cables.items() if name.startswith("Кабель UTP"))
    control = sum(cables.values()) - power - low
    boxes = sum(n for name, n in bought.items() if name.startswith("Подрозетник"))
    feeders = {f["id"]: f for f in summary["feeders"]}
    pipes = feeders["F-02"]["length_m"] + feeders["F-03"]["length_m"]
    return [
        ("Разметка точек по листам ЭО-8, от угла и от чистого пола", "точек", f"{len(eo.points)}"),
        ("Прокладка силового кабеля по потолку и в стенах, со штробами", "м", f"{power:g}"),
        ("Прокладка витой пары: каждой точке своя, одной целой жилой", "м", f"{low:g}"),
        *([("Прокладка кабелей управления и датчиков", "м", f"{control:g}")] if control else []),
        ("Установка подрозетников", "шт", f"{boxes:g}"),
        ("Розетки", "шт", f"{count['socket'] + count['socket_wet']}"),
        (
            "Кнопки без фиксации и датчики на потолке" if buttons else "Выключатели и датчики",
            "шт",
            f"{count['switch'] + count['sensor']}",
        ),
        ("Светильники, треки и ленты", "шт", f"{count['light']}"),
        ("Выводы кабеля и слаботочные точки", "шт", f"{count['outlet']}"),
        (
            "Сборка и подключение: основной щит участка, щит дома, слаботочный щит",
            "шт",
            f"{sum(p.kind in electrical.BOXES for p in eo.points)}",
        ),
        ("Линия от основного щита участка до щита дома", "м", f"{feeders['F-01']['length_m']}"),
        ("ИБП котла и датчиков газа: установка и подключение", "компл", "1"),
        ("Заземление и уравнивание потенциалов, протокол замера", "компл", "1"),
        ("Трубы ПНД Ø50 к новому дому и сауне, до отмостки", "м", f"{pipes}"),
        *((str(w["name"]), str(w["unit"]), f"{w['amount']:g}") for w in rules.get("works", [])),
    ]


def _money(usd: float) -> str:
    return f"{usd:,.0f}".replace(",", "\u00a0")


def _buy(summary: dict[str, Any]) -> str:
    """When the materials are bought: the lots with their sums, and what is put off."""
    lots, later = summary.get("lots") or [], summary.get("later") or []
    if not lots:
        return ""
    total = sum(float(x["usd"]) for x in lots)
    rows = "".join(
        f'<tr><td>{_e(x["name"])}</td><td class="n">{_money(float(x["usd"]))}</td></tr>'
        for x in lots
    )
    put_off = "".join(
        f"<tr><td>{_e(x['name'])}</td><td>{_e(x['unit'])}</td>"
        f'<td class="n">{float(x["quantity"]):g}</td>'
        f'<td class="n">{_money(float(x["quantity"]) * float(x["price"]))}</td>'
        f"<td>{_e(x['note'])}</td></tr>"
        for x in later
    )
    return (
        "<h2>3. Материалы: что и когда покупать</h2>"
        "<p>Материалы без работы, цены — оценка для черновика, цену называет поставщик. "
        "В файле 04 у каждой строки названа её закупка.</p>"
        "<table><tr><th>Закупка</th><th>Сумма, USD</th></tr>"
        f'{rows}<tr><th>Всего по старому дому</th><th class="n">{_money(total)}</th></tr></table>'
        + (
            "<p>Позже, в сумму не входит:</p><table><tr><th>Что</th><th>Ед.</th><th>Кол-во</th>"
            f"<th>Оценка, USD</th><th>Примечание</th></tr>{put_off}</table>"
            if put_off
            else ""
        )
    )


def build_tz_and_rfq_pdf(eo: electrical.Electrics, summary: dict[str, Any], out: Path) -> None:
    rules = electrical.rules()
    checks = rules["checks"]
    red = [c for c in summary["circuits"] if c["red_zone"] and c["stage"] == STAGE_1]
    rows = "".join(
        f'<tr><td class="n">{n}</td><td>{_e(name)}</td><td>{unit}</td><td class="n">{amount}</td>'
        "<td></td><td></td></tr>"
        for n, (name, unit, amount) in enumerate(works(eo, summary), 1)
    )
    body = (
        "<h2>1. Что нужно сделать</h2>"
        f"<p>Электромонтаж в построенном старом доме: {summary['eh_points']} точек, "
        f"{summary['eh_circuits_count']} линий, один ввод, одна фаза 230 В. Места всех точек — в "
        "файле 02 (планы и лист на каждое помещение), линии и кабели — в файле 03, материалы с "
        "количеством — в файле 04.</p>"
        "<h2>2. Как устроено питание</h2>"
        + _list(
            [
                "Счётчик — снаружи, на фасадной стене у форточки котельной.",
                "Основной щит участка — в котельной за дверью. От него: щит дома, наружные "
                "розетки, ворота; места под линии нового дома и сауны. Линии каждого щита — в "
                "файле 03.",
                "Щит дома и слаботочный щит — в зале, справа от входа.",
                f"По линиям дома {summary['eh_installed_kw']:g} кВт, одновременно около "
                f"{summary['eh_simultaneous_kw']:g} кВт ({summary['eh_simultaneous_a']} А). "
                "Коэффициенты типовые. Выделенная мощность не названа: вводной автомат и кабель "
                "выбрать по ней.",
                "Высота выключателей 900 мм. У каждой точки высота своя — она на листе.",
                "Выключатели — кнопки без фиксации: к каждой витая пара от щита дома, 230 В в "
                "их коробки не заводится. Каждой группе света свой кабель от щита (лист ЭО-6)."
                if (rules.get("wiring") or {}).get("buttons")
                else "В каждой коробке выключателя — ноль и защитный провод, коробка от 60 мм: "
                "под умное реле.",
            ]
        )
        + _buy(summary)
        + "<h2>4. Заявка на цену</h2><table><tr><th>№</th><th>Работа</th><th>Ед.</th>"
        "<th>Объём</th><th>Цена работы, USD</th><th>Срок, дней</th></tr>"
        f"{rows}</table>"
        "<p>Длины кабеля посчитаны по потолку и вниз к точкам, с запасом 15 %. Материалы и "
        "светильники оцениваются отдельно, по файлу 04.</p>"
        '<h2 class="red">5. Проверяет и подписывает инженер-электрик</h2>'
        + _list(
            [f"Линия {c['cid']} — {c['name']}." for c in red]
            + [
                "Вводной автомат, сечения кабелей, защита от короткого замыкания.",
                "Заземление и уравнивание потенциалов, защита от перенапряжения.",
            ]
        )
        + "<h2>6. Сверить на месте до начала</h2>"
        + _list(
            list(checks["on_site"])
            + [f"Нет в чертежах, решить с заказчиком: {x}." for x in checks["not_in_model"]]
            + electrical.remarks(eo)
        )
        + "<h2>7. Что передать по окончании</h2>"
        + _list(
            [
                "Фотографии всех стен с кабелем до штукатурки, с рулеткой в кадре.",
                "Протокол замера изоляции, заземления и срабатывания УЗО.",
                "Щиты с подписанными линиями, номера — как в файле 03.",
                "Чертёж или таблицу точек с тем, что сделано иначе: номер точки и новое место.",
            ]
        )
    )
    HTML(string=_page("A4", "Электрика: задание и заявка на цену", body)).write_pdf(str(out))


def scheme_svg(summary: dict[str, Any]) -> str:
    """The one-line scheme: the meter, the main panel, the house panel, every line in a row."""
    # A line with no breaker carries no power (sensors, drives): it is in the journal only.
    by_panel = {
        panel: [
            c
            for c in summary["circuits"]
            if c["stage"] == STAGE_1 and c["panel"] == panel and c["breaker"] != "—"
        ]
        for panel in (MAIN_PANEL, HOUSE_PANEL)
    }
    f = {x["id"]: x for x in summary["feeders"]}
    step, out = 5.9, []

    def text(x: float, y: float, words: object, size: float = 2.9, extra: str = "") -> None:
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" {extra}>{_e(words)}</text>')

    def line(d: str, colour: str = INK, width: float = 0.35) -> None:
        out.append(f'<path d="{d}" stroke="{colour}" stroke-width="{width}" fill="none"/>')

    def switch(x: float, y: float, colour: str) -> None:
        line(f"M{x} {y}h3M{x + 9} {y}h3M{x + 3} {y}l5.4 -2.6", colour)
        line(f"M{x + 8.2} {y - 1}l1.6 2M{x + 9.8} {y - 1}l-1.6 2", colour, 0.25)

    def box(x: float, y: float, w: float, h: float, title: str) -> None:
        out.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#faf9f6" stroke="{INK}" '
            'stroke-width=".3" stroke-dasharray="2 1.2"/>'
        )
        text(x + 2, y + 4.5, title, 3.3, 'font-weight="bold"')

    def branch(bus: float, y: float, c: dict[str, Any], name: str = "") -> None:
        colour = RED if c.get("red_zone") else INK
        line(f"M{bus} {y}h6", colour)
        switch(bus + 6, y, colour)
        line(f"M{bus + 18} {y}h136", colour)
        text(bus + 8, y + 3.2, c["breaker"], 2.5)
        text(bus + 22, y - 1, c.get("cid", ""), 2.9, 'font-weight="bold" fill="#0f4c81"')
        text(bus + 33, y - 1, c["rcd"], 2.7)
        text(bus + 87, y - 1, f"{c['cable']}, {c['length_m']:g} м", 2.7)
        watts = f", {c['power_w']:g} Вт" if c.get("power_w") else ""
        text(bus + 157, y + 1, (name or c["name"].split(" — ")[0]) + watts, 2.8, f'fill="{colour}"')

    main_rows = by_panel[MAIN_PANEL]
    top, bus = 14.0, 16.0
    main_h = 11 + step * (len(main_rows) + 3)
    box(10, top, 90, main_h, MAIN_PANEL)
    text(10, 5, f"Счётчик на фасаде → кабель {f['F-00']['cable']}, {f['F-00']['length_m']} м", 2.9)
    line(f"M{bus} 7V{top + main_h - 4}", width=0.7)
    text(bus + 3, top + 10, "Вводной автомат 2P, УЗИП, реле напряжения", 2.7)
    y = top + 18
    for c in main_rows:
        branch(bus, y, c)
        y += step
    branch(bus, y, {**f["F-01"], "rcd": ""}, "Щит дома, ниже")
    y += step
    text(bus + 3, y + 1, "Места: ворота, калитка, свет участка, новый дом, сауна", 2.6)
    house = by_panel[HOUSE_PANEL]
    top = top + main_h + 6
    house_h = 12 + step * len(house)
    box(10, top, 90, house_h, HOUSE_PANEL)
    line(f"M{bus} {top + 7}V{top + 13 + step * (len(house) - 1)}", width=0.7)
    y = top + 13
    for c in house:
        branch(bus, y, c)
        y += step
    height = top + house_h + 4
    # Drawn to its own size; a long panel is scaled down to stay on the sheet with the title.
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="271mm" height="{min(height, 150):.0f}mm" '
        f'viewBox="0 0 271 {height:.0f}" font-family="DejaVu Sans">{"".join(out)}</svg>'
    )


def build_schematics_bindings_pdf(summary: dict[str, Any], out: Path) -> None:
    house = [c for c in summary["circuits"] if c["stage"] == STAGE_1]
    journal = "".join(
        f"<tr><td>{c['cid']}</td><td>{_e(c['panel'])}</td><td>{_e(c['name'])}"
        + ('<div class="red">Проверяет инженер</div>' if c["red_zone"] else "")
        + f"</td><td>{_e(c['zone'])}</td>"
        f'<td class="n">{c["power_w"]:g}</td><td class="n">{c["current_a"]:g}</td>'
        f"<td>{_e(c['breaker'])}</td><td>{_e(c['rcd'])}</td><td>{_e(c['cable'])}</td>"
        f'<td class="n">{c["length_m"]:g}</td></tr>'
        for c in house
    )
    between = "".join(
        f"<tr><td>{f['id']}</td><td>{_e(f['from'])}</td><td>{_e(f['to'])}</td>"
        f'<td>{_e(f["cable"])}</td><td class="n">{f["length_m"]:g}</td><td>{_e(f["breaker"])}</td>'
        "</tr>"
        for f in summary["feeders"]
    )
    ties = "".join(
        f"<tr><td>{who}</td><td>{where}</td><td>{what}</td></tr>"
        for who, where, what in (
            (
                "Отопление и газ",
                "Котельная: котёл, датчики газа, клапан",
                "Места котла и клапана — до прокладки линий; щит и розетки не ближе 0,5 м к "
                "газовой трубе и счётчику",
            ),
            (
                "Вода и канализация",
                "Кухня, санузлы, котельная",
                "Розетки машин — в соседнем шкафу, не за машиной; датчики протечки и кран с "
                "приводом",
            ),
            (
                "Потолки",
                "Треки, ниши лент, точечные светильники",
                "Размеры ниш и глубина потолка — до каркаса; трек ставится вместе с каркасом",
            ),
            (
                "Кухня и мебель",
                "Фартук кухни, прикроватные розетки",
                "Высоты сверить с чертежом мебели до штроб",
            ),
            (
                "Двор",
                "Ворота, калитка, трубы к новому дому и сауне",
                "Трубы и кабель в траншее — до отмостки и мощения",
            ),
        )
    )
    body = (
        scheme_svg(summary)
        + f'<p class="red">Красные линии, ввод и заземление проверяет инженер-электрик. '
        f"{LOW_PANEL} и линии без автомата (датчики, приводы) на схеме не показаны: они в "
        "журнале ниже и на листах ЭО-7.</p>"
        "<h2>Кабельный журнал</h2><table><tr><th>Линия</th><th>Щит</th><th>Что питает</th>"
        "<th>Где</th><th>Вт</th><th>А</th><th>Автомат</th><th>Защита</th><th>Кабель</th>"
        f"<th>м</th></tr>{journal}</table>"
        "<h2>Линии между щитами</h2><table><tr><th>№</th><th>Откуда</th><th>Куда</th>"
        f"<th>Кабель</th><th>м</th><th>Защита</th></tr>{between}</table>"
        "<h2>Что согласовать с другими работами</h2><table><tr><th>Работа</th><th>Где</th>"
        f"<th>Что</th></tr>{ties}</table>"
    )
    page = _page("A4 landscape", "Электрика: схема щитов и кабельный журнал", body)
    HTML(string=page).write_pdf(str(out))


def main() -> None:
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    eo = read_section()
    DELIV_PKG01.mkdir(parents=True, exist_ok=True)

    meta_file = DELIV_PKG01 / "package_meta.json"
    saved_meta = meta_file.read_bytes() if meta_file.is_file() else None
    archive_existing_files(DELIV_PKG01, ARCHIVE_PKG01)
    if saved_meta is not None:
        meta_file.write_bytes(saved_meta)

    shutil.copy2(WIP_D02 / "04_BOM_Spec.xlsx", DELIV_PKG01 / "04_BOM_Spec.xlsx")
    build_tz_and_rfq_pdf(eo, summary, DELIV_PKG01 / "01_TZ_and_RFQ.pdf")
    (DELIV_PKG01 / "02_Drawings.pdf").write_bytes(
        electrical_sheets.sheets_pdf(eo, "Старый дом", PKG_VERSION)
    )
    build_schematics_bindings_pdf(summary, DELIV_PKG01 / "03_Schematics_Bindings.pdf")
    print("[PKG_01 ARTIFACTS OK] 3 PDFs + XLSX ready for stamping")


if __name__ == "__main__":
    main()
