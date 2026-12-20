"""Generate PKG_02_MEP_HVAC v1.0 artifacts for Yangibazar (KRK-001).

Generates:
  1. 02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing/PKG_02_Boiler_PID.drawio
  2. 03_DELIVERABLES/PKG_02_MEP_HVAC/01_TZ_and_RFQ.pdf
  3. 03_DELIVERABLES/PKG_02_MEP_HVAC/02_Drawings.pdf (1:50 UFH/rad/plumbing plan, A3 landscape)
  4. 03_DELIVERABLES/PKG_02_MEP_HVAC/03_Schematics_Bindings.pdf
"""

from __future__ import annotations

import html
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from weasyprint import HTML

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.build_deliverable import (  # noqa: E402
    archive_existing_files,
    read_draft_version,
)

WIP_D03 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D03_MEP_HVAC_Plumbing"
WIP_D02 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation"
DELIV_PKG02 = REPO_ROOT / "03_DELIVERABLES" / "PKG_02_MEP_HVAC"
ARCHIVE_PKG02 = REPO_ROOT / "99_ARCHIVE" / "PKG_02_MEP_HVAC"
PKG_VERSION = read_draft_version(DELIV_PKG02, "v1.0")
SUMMARY_PATH = WIP_D03 / "mep_summary.json"
SECTION_PATH = WIP_D02 / "eh_section_1200.json"


def generate_pid_drawio(summary: dict[str, Any], out_path: Path) -> None:
    """Build a valid Draw.io P&ID schematic XML for the пом. 6 gas boiler room."""
    mxfile = ET.Element("mxfile", host="app.diagrams.net", type="device")
    diagram = ET.SubElement(
        mxfile, "diagram", id="pkg02-pid", name="P&ID Котельная KRK-001 (пом. 6)"
    )
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        dx="1420",
        dy="820",
        grid="1",
        gridSize="10",
        guides="1",
        tooltips="1",
        connect="1",
        arrows="1",
        fold="1",
        page="1",
        pageScale="1",
        pageWidth="1654",
        pageHeight="1169",
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")

    def add_box(cid: str, label: str, x: int, y: int, w: int, h: int, style: str) -> None:
        cell = ET.SubElement(
            root, "mxCell", id=cid, value=label, style=style, vertex="1", parent="1"
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            x=str(x),
            y=str(y),
            width=str(w),
            height=str(h),
            **{"as": "geometry"},
        )

    def add_edge(
        cid: str, src: str, dst: str, label: str, color: str = "#0f172a", dashed: bool = False
    ) -> None:
        d = "dashed=1;" if dashed else ""
        style = (
            f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeColor={color};"
            f"strokeWidth=2;{d}fontSize=10;"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            id=cid,
            value=label,
            style=style,
            edge="1",
            parent="1",
            source=src,
            target=dst,
        )
        ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})

    box_red = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#fef2f2;fontColor=#991b1b;"
        "strokeColor=#dc2626;strokeWidth=2;fontStyle=1;fontSize=11;"
    )
    box_dark = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#0f172a;fontColor=#ffffff;"
        "strokeColor=#0f172a;fontStyle=1;fontSize=11;"
    )
    box_blue = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#eff6ff;fontColor=#1e3a8a;"
        "strokeColor=#1d4ed8;strokeWidth=2;fontSize=10;"
    )
    box_amber = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#fffbeb;fontColor=#92400e;"
        "strokeColor=#d97706;strokeWidth=2;fontSize=10;"
    )

    boiler_kw = summary["boiler_kw"]
    bkn_l = summary["bkn_liters"]

    add_box(
        "gas",
        "Ввод газа + Клапан-отсекатель САКЗ\nДатчики CH4 / CO [RED ZONE]\nПитание от линии 2.02 (ИБП)",
        80,
        60,
        290,
        80,
        box_red,
    )
    add_box(
        "boiler",
        f"Котёл газовый {boiler_kw:g} кВт (пом. 6)\nКоаксиальный дымоход + Группа 3 бар\n"
        "Вентиляция Ø150 + приток [RED ZONE]",
        440,
        55,
        340,
        90,
        box_red,
    )
    add_edge("e_gas_blr", "gas", "boiler", "Газ DN20", "#dc2626")

    add_box(
        "ups",
        "ИБП онлайн 1.5 кВА + АКБ 100 А·ч\nЛиния 2.01 (ВРУ пом. 5, стена С6)",
        870,
        65,
        270,
        70,
        box_dark,
    )
    add_edge("e_ups_blr", "ups", "boiler", "230 В (резерв >=4 ч)", "#059669", dashed=True)

    add_box(
        "sep",
        "Гидрострелка + Распределительный коллектор\nРасш. бак 24 л · Грязевик · Подпитка с редуктором",
        410,
        215,
        400,
        75,
        box_dark,
    )
    add_edge("e_blr_sep", "boiler", "sep", "Подача/обратка DN32", "#dc2626")

    add_box(
        "bkn",
        f"БКН {bkn_l} л (приоритет ГВС)\nБак ГВС 18 л · Рециркуляция ПС-1/ПС-2\n14 точек ХВС/ГВС (пом. 2, 7, 8)",
        60,
        365,
        300,
        90,
        box_blue,
    )
    add_box(
        "rad",
        f"Контур 1: Радиаторы ({summary['rad_supply_return_c']} °C)\n"
        f"Р-1..Р-5 ({summary['total_radiators_kw']} кВт с ПС) · Т22 нижнее",
        410,
        365,
        290,
        90,
        box_amber,
    )
    add_box(
        "ufh",
        f"Контур 2: Смесит. узел ТП ({summary['ufh_supply_return_c']} °C)\n"
        f"ШК-1 (пом. 7): {summary['total_ufh_loops']} петель · {summary['total_ufh_pipe_m']} м\n"
        f"Расход {summary['total_ufh_flow_l_min']} л/мин · Опрессовка 6 бар",
        745,
        365,
        315,
        90,
        box_amber,
    )
    add_box(
        "sb",
        f"Очередь 2 (План SB): Теплотрасса\nРезерв ~{summary['sb_thermal_reserve_kw']} кВт\nГильза Ø110 + PEX 2×25 (28 м)",
        1110,
        365,
        280,
        90,
        box_blue,
    )

    add_edge("e_blr_bkn", "boiler", "bkn", "Змеевик БКН", "#0284c7")
    add_edge("e_sep_rad", "sep", "rad", "Прямой насос", "#d97706")
    add_edge("e_sep_ufh", "sep", "ufh", "3-ходовой клапан", "#d97706")
    add_edge("e_sep_sb", "sep", "sb", "Кран/заглушка Оч.2", "#1d4ed8", dashed=True)

    add_box(
        "wtr",
        "Ввод ХВС ПНД Ø32 (глубина ≥1.0 м)\nСчётчик → Фильтр 10BB → Редуктор 3 бар",
        60,
        525,
        320,
        70,
        box_blue,
    )
    add_edge("e_wtr_bkn", "wtr", "bkn", "ХВС", "#0284c7")

    add_box(
        "sew",
        "Канализация К1 (Ø110, i=0.02)\nпом. 2 → пом. 7 → трап пом. 6 → септик (юг)",
        480,
        525,
        420,
        70,
        box_dark,
    )
    add_edge("e_bkn_sew", "bkn", "sew", "Сбросной трап", "#475569", dashed=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(mxfile)
    ET.indent(tree, space="  ")
    tree.write(out_path, encoding="utf-8", xml_declaration=True)


# Room bounds (mm) used when the hand-placed labels below were authored (SketchUp-era plan);
# labels are shifted by the delta to the live LiDAR-based room centres.
_OLD_ROOM_BOUNDS: dict[int, tuple[float, float, float, float]] = {
    1: (13734, 420, 18165.5, 4569),
    2: (13734, 4689, 16679, 6517),
    3: (13734, 6637, 18165.5, 9880),
    4: (16799, 4689, 18165.5, 6517),
    5: (18585.5, 420, 22865.5, 9880),
    6: (23285.5, 420, 25894, 2495),
    7: (23285.5, 2655, 25894, 4395),
    8: (23285.5, 4555, 25894, 9880),
}


def _shifted_label(num: int, lx: float, ly: float, bounds: list[float]) -> tuple[float, float]:
    ox0, oy0, ox1, oy1 = _OLD_ROOM_BOUNDS[num]
    nx0, ny0, nx1, ny1 = bounds
    return lx + ((nx0 + nx1) - (ox0 + ox1)) / 2.0, ly - ((ny0 + ny1) - (oy0 + oy1)) / 2.0


def _poly_to_path_d(poly: dict[str, Any]) -> str:
    def ring_d(pts: list[list[float]]) -> str:
        if not pts:
            return ""
        head = f"M {pts[0][0]:.1f} {-pts[0][1]:.1f}"
        rest = " ".join(f"L {p[0]:.1f} {-p[1]:.1f}" for p in pts[1:])
        return f"{head} {rest} Z"

    parts = [ring_d(poly["ext"])]
    for hole in poly.get("holes", []):
        parts.append(ring_d(hole))
    return " ".join(p for p in parts if p)


def build_eh_mep_plan_svg(summary: dict[str, Any]) -> str:
    """Render 1:50 world-coord MEP floor plan SVG sliced from dream_home.ifc (+1200mm)."""
    section = json.loads(SECTION_PATH.read_text(encoding="utf-8"))
    wall_polys = section["wall_polys"]
    openings = section["openings"]
    rooms = section["rooms"]

    vx0, vy0, vw, vh = 10800.0, -14800.0, 18400.0, 17300.0

    # Warm translucent UFH coverage zones (leave пом. 6 unheated and 600mm cabinet strip in пом. 8)
    ufh_parts: list[str] = []
    for rm in rooms:
        if int(rm["num"]) == 6:  # boiler room: no loop under equipment
            continue
        x0, y0, x1, y1 = rm["bounds"]
        inset = 120.0
        extra = ""
        ufh_parts.append(
            f'<rect x="{x0 + inset:.0f}" y="{-(y1 - inset):.0f}" width="{x1 - x0 - 2 * inset:.0f}" '
            f'height="{y1 - y0 - 2 * inset:.0f}" rx="100" fill="#ffedd5" fill-opacity="0.55" '
            f'stroke="#ea580c" stroke-width="18" stroke-dasharray="150,100"{extra} />'
        )
        if int(rm["num"]) == 8:  # 600 mm cabinet strip along the east wall (no loops)
            ufh_parts.append(
                f'<rect x="{x1 - 600:.0f}" y="{-(y1 - inset):.0f}" width="480" '
                f'height="{y1 - y0 - 2 * inset:.0f}" fill="#e2e8f0" fill-opacity="0.7" '
                'stroke="#64748b" stroke-width="14" stroke-dasharray="90,80" />'
            )
    ufh_zones_svg = "".join(ufh_parts)

    wall_paths = [
        f'<path d="{_poly_to_path_d(p)}" fill="url(#brickHatch)" fill-rule="evenodd" '
        'stroke="#1e293b" stroke-width="30" stroke-linejoin="miter" />'
        for p in wall_polys
        if _poly_to_path_d(p)
    ]

    opening_svg: list[str] = []
    for op in openings:
        x0, y0, x1, y1 = op["bbox"]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        dw, dh = max(x1 - x0, 240.0), max(y1 - y0, 240.0)
        num = int(str(op["name"]).rsplit("_", 1)[-1])
        is_win = op["kind"] == "IfcWindow"
        mark = f"О{num}" if is_win else f"Д{num}"
        fill = "#bae6fd" if is_win else "#fef3c7"
        stroke = "#0284c7" if is_win else "#b45309"
        opening_svg.append(
            f'<rect x="{cx - dw / 2:.1f}" y="{-(cy + dh / 2):.1f}" width="{dw:.1f}" height="{dh:.1f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="24" />'
        )
        lx, ly = cx, -cy
        if cy < 400:
            ly = -cy + 340
        elif cy > 9900:
            ly = -cy - 220
        elif cx < 13700:
            lx = cx - 340
        elif cx > 25950:
            lx = cx + 380
        else:
            ly = -cy + 55
        opening_svg.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" '
            f'font-family="DejaVu Sans" font-size="160" font-weight="bold" fill="{stroke}">'
            f"{html.escape(mark)}</text>"
        )

    veranda_svg = (
        '<rect x="17937" y="-13800" width="8377" height="3500" '
        'fill="#f8fafc" fill-opacity="0.7" stroke="#64748b" stroke-width="35" '
        'stroke-dasharray="220,140" />'
        '<text x="20500" y="-12250" text-anchor="middle" font-family="DejaVu Sans" '
        'font-size="225" font-weight="bold" fill="#334155">Веранда 27.3 м²</text>'
        '<text x="20500" y="-11850" text-anchor="middle" font-family="DejaVu Sans" '
        'font-size="175" fill="#475569">ВК-13: уличный морозостойкий кран</text>'
    )

    # Room labels placed clear of radiators, boiler, manifold, and sewer lines
    room_meta: dict[int, tuple[str, str, tuple[float, float]]] = {
        1: ("Детская", "ТП-1, ТП-2 (126 м) · 2080 Вт", (15950.0, -2550.0)),
        2: ("Ванная", "ТП-3 (38м) · ВК-01..04", (15320.0, -5620.0)),
        3: ("Мастер-спальня", "ТП-4 (78 м) · 1720 Вт", (15950.0, -8250.0)),
        4: ("Холл", "транзит ТП", (17480.0, -5600.0)),
        5: ("Гостиная-столовая", "ТП-5..7 (228 м) · 3860 Вт", (20720.0, -5300.0)),
        6: (f"Котельная {summary['boiler_kw']:g}кВт", "БКН + Вентил. Ø150", (24590.0, -2060.0)),
        7: ("Душевая", "ТП-8 (34м) · ПС-2", (24450.0, -3560.0)),
        8: ("Кухня", "ТП-9 · ВК-11/12", (24320.0, -7000.0)),
    }

    rooms_svg: list[str] = []
    for rm in rooms:
        num = int(rm["num"])
        title, note, (lx, ly) = room_meta[num]
        lx, ly = _shifted_label(num, lx, ly, rm["bounds"])
        area = rm["area_m2"]
        f_title = 148 if num in {4, 6, 7} else (188 if num in {2, 8} else 235)
        f_sub = 112 if num in {4, 6, 7} else (122 if num in {2, 8} else 172)
        rooms_svg.append(
            f'<text x="{lx:.0f}" y="{ly:.0f}" text-anchor="middle" '
            f'font-family="DejaVu Sans" font-size="{f_title}" font-weight="bold" fill="#0f172a">'
            f"пом. {num} · {html.escape(title)}</text>"
            f'<text x="{lx:.0f}" y="{ly + f_title + 38:.0f}" text-anchor="middle" '
            f'font-family="DejaVu Sans" font-size="{f_sub}" fill="#475569">'
            f"{area:.2f} м² · {html.escape(note)}</text>"
        )

    # Radiators (amber bars) and Towel warmers (sky bars)
    rads_svg = (
        # Р-1 under О1 (пом. 1)
        '<rect x="15400" y="-760" width="1200" height="220" rx="30" fill="#f59e0b" stroke="#92400e" stroke-width="22" />'
        '<text x="16000" y="-920" text-anchor="middle" font-family="DejaVu Sans" font-size="160" font-weight="bold" fill="#92400e">Р-1 (1.2 кВт)</text>'
        # Р-2 under О4 (пом. 3)
        '<rect x="15400" y="-9740" width="1200" height="220" rx="30" fill="#f59e0b" stroke="#92400e" stroke-width="22" />'
        '<text x="16000" y="-9240" text-anchor="middle" font-family="DejaVu Sans" font-size="160" font-weight="bold" fill="#92400e">Р-2 (1.2 кВт)</text>'
        # Р-3 under О2 (пом. 5)
        '<rect x="20050" y="-760" width="1400" height="220" rx="30" fill="#f59e0b" stroke="#92400e" stroke-width="22" />'
        '<text x="20750" y="-920" text-anchor="middle" font-family="DejaVu Sans" font-size="160" font-weight="bold" fill="#92400e">Р-3 (1.4 кВт)</text>'
        # Р-4 near О5 (пом. 5 north)
        '<rect x="21460" y="-9740" width="1000" height="220" rx="30" fill="#f59e0b" stroke="#92400e" stroke-width="22" />'
        '<text x="21960" y="-9240" text-anchor="middle" font-family="DejaVu Sans" font-size="155" font-weight="bold" fill="#92400e">Р-4 (1.0 кВт)</text>'
        # Р-5 under О8 (пом. 8 east)
        '<rect x="25540" y="-5850" width="220" height="800" rx="30" fill="#f59e0b" stroke="#92400e" stroke-width="22" />'
        '<text x="24900" y="-5420" text-anchor="middle" font-family="DejaVu Sans" font-size="145" font-weight="bold" fill="#92400e">Р-5 [О8]</text>'
        # ПС-1 (пом. 2) & ПС-2 (пом. 7)
        '<rect x="13920" y="-5600" width="180" height="650" rx="30" fill="#0ea5e9" stroke="#0369a1" stroke-width="20" />'
        '<text x="14560" y="-5000" text-anchor="middle" font-family="DejaVu Sans" font-size="140" font-weight="bold" fill="#0369a1">ПС-1</text>'
        '<rect x="25600" y="-3900" width="180" height="600" rx="30" fill="#0ea5e9" stroke="#0369a1" stroke-width="20" />'
    )

    # Pipes: Sewer К1 Ø110 (brown), Cold Water ХВС Ø32 (blue), Phase 2 Thermal Sleeve (red/blue dashed)
    pipes_svg = (
        # Sewer trunk К1 Ø110 (south outlet to septic)
        '<polyline points="15400,-4850 24100,-4850 24100,-2900 24100,1150" fill="none" stroke="#78350f" stroke-width="65" stroke-dasharray="200,90" />'
        '<rect x="20500" y="720" width="3350" height="420" rx="60" fill="#fef3c7" stroke="#78350f" stroke-width="22" />'
        '<text x="22175" y="990" text-anchor="middle" font-family="DejaVu Sans" font-size="165" font-weight="bold" fill="#78350f">К1 Ø110 → Септик (i=0.02)</text>'
        # Cold water inlet ПНД Ø32 (from south-east)
        '<polyline points="25250,1200 25250,-1100" fill="none" stroke="#0284c7" stroke-width="70" />'
        '<rect x="24150" y="1280" width="2800" height="420" rx="60" fill="#e0f2fe" stroke="#0284c7" stroke-width="22" />'
        '<text x="25550" y="1550" text-anchor="middle" font-family="DejaVu Sans" font-size="160" font-weight="bold" fill="#0369a1">ХВС ПНД Ø32 (h≥1.0 м)</text>'
        # Phase 2 reserve sleeve north to SB
        '<polyline points="25600,-1200 25600,-13950" fill="none" stroke="#dc2626" stroke-width="65" stroke-dasharray="180,140" />'
        '<rect x="23420" y="-14550" width="3880" height="580" rx="75" fill="#fef2f2" stroke="#dc2626" stroke-width="30" />'
        '<text x="25360" y="-14300" text-anchor="middle" font-family="DejaVu Sans" font-size="172" font-weight="bold" fill="#991b1b">Оч.2: Теплотрасса 2×25 + ХВС Ø32</text>'
        '<text x="25360" y="-14080" text-anchor="middle" font-family="DejaVu Sans" font-size="145" fill="#991b1b">Гильза Ø110 → Сауна/Бассейн (SB)</text>'
    )

    nodes_svg = (
        # Boiler + BKN inside пом. 6
        '<rect x="24280" y="-1340" width="1180" height="720" rx="60" fill="#dc2626" stroke="#ffffff" stroke-width="45" />'
        '<text x="24870" y="-1020" text-anchor="middle" font-family="DejaVu Sans" font-size="155" font-weight="bold" fill="#ffffff">Котёл</text>'
        f'<text x="24870" y="-810" text-anchor="middle" font-family="DejaVu Sans" font-size="145" fill="#fee2e2">{summary["boiler_kw"]:g}кВт+БКН</text>'
        # UFH Manifold cabinet ШК-1 at П1 in пом. 7
        '<rect x="23380" y="-2940" width="1420" height="360" rx="50" fill="#0f172a" stroke="#ffffff" stroke-width="30" />'
        '<text x="24090" y="-2705" text-anchor="middle" font-family="DejaVu Sans" font-size="145" font-weight="bold" fill="#ffffff">ШК-1 (9 пет. ТП)</text>'
    )

    dims_svg = (
        '<line x1="13314" y1="600" x2="26175" y2="600" stroke="#334155" stroke-width="26" />'
        '<line x1="13314" y1="200" x2="13314" y2="760" stroke="#334155" stroke-width="22" />'
        '<line x1="26175" y1="200" x2="26175" y2="760" stroke="#334155" stroke-width="22" />'
        '<rect x="17900" y="380" width="2200" height="400" fill="#ffffff" />'
        '<text x="19000" y="660" text-anchor="middle" font-family="DejaVu Sans" font-size="210" font-weight="bold" fill="#0f172a">13 000 мм</text>'
        '<line x1="27250" y1="0" x2="27250" y2="-10368" stroke="#334155" stroke-width="26" />'
        '<line x1="26650" y1="0" x2="27450" y2="0" stroke="#334155" stroke-width="22" />'
        '<line x1="26650" y1="-10368" x2="27450" y2="-10368" stroke="#334155" stroke-width="22" />'
        '<text x="27620" y="-5150" text-anchor="middle" transform="rotate(-90 27620 -5150)" '
        'font-family="DejaVu Sans" font-size="210" font-weight="bold" fill="#0f172a">10 300 мм</text>'
    )

    defs = (
        "<defs>"
        '<pattern id="brickHatch" width="220" height="220" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<rect width="220" height="220" fill="#e2e8f0" />'
        '<line x1="0" y1="0" x2="0" y2="220" stroke="#94a3b8" stroke-width="24" />'
        "</pattern>"
        "</defs>"
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx0:.1f} {vy0:.1f} {vw:.1f} {vh:.1f}" '
        'style="width:100%;height:210mm;border:1px solid #cbd5e1;background:#ffffff;">'
        + defs
        + veranda_svg
        + ufh_zones_svg
        + "".join(wall_paths)
        + "".join(opening_svg)
        + pipes_svg
        + rads_svg
        + "".join(rooms_svg)
        + nodes_svg
        + dims_svg
        + "</svg>"
    )


def build_tz_and_rfq_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render 01_TZ_and_RFQ.pdf for PKG_02_MEP_HVAC."""
    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4 portrait; margin: 15mm 14mm 30mm 14mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 9.0pt; color: #1c1917; line-height: 1.4; }}
  h1 {{ font-size: 14.8pt; color: #0f172a; margin: 0 0 6px; }}
  h2 {{ font-size: 10.8pt; color: #0f172a; border-bottom: 1.5px solid #cbd5e1; padding-bottom: 3px; margin-top: 12px; }}
  .meta {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 9px 10px; margin-bottom: 10px; font-size: 8.5pt; }}
  .phase1 {{ background: #ecfdf5; border-left: 4px solid #059669; padding: 7px 10px; margin: 8px 0; font-size: 8.5pt; }}
  .phase2 {{ background: #eff6ff; border-left: 4px solid #1d4ed8; padding: 7px 10px; margin: 8px 0; font-size: 8.5pt; }}
  .alert {{ background: #fef2f2; border-left: 4px solid #dc2626; padding: 7px 10px; margin: 8px 0; font-size: 8.4pt; }}
  .assump {{ background: #fffbeb; border-left: 4px solid #d97706; padding: 7px 10px; margin: 8px 0; font-size: 8.4pt; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 8.1pt; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 4.5px 6px; text-align: left; vertical-align: top; }}
  th {{ background: #0f172a; color: #ffffff; font-weight: 700; }}
</style>
</head>
<body>
  <h1>ТЕХНИЧЕСКОЕ ЗАДАНИЕ И ЗАЯВКА НА КП (RFQ) · ОВ / ВК / КОТЕЛЬНАЯ</h1>
  <div class="meta">
    <strong>Пакет:</strong> PKG_02_MEP_HVAC ({PKG_VERSION}) · <strong>Объект:</strong> {html.escape(summary["object_name"])}<br/>
    <strong>Очередь 1 (EH, {summary["total_area_m2"]} м²):</strong> Теплопотери Q<sub>расч</sub> = {summary["total_heat_loss_kw"]} кВт · Котёл <strong>{summary["boiler_kw"]:g} кВт</strong> + БКН <strong>{summary["bkn_liters"]} л</strong> ·
    {summary["total_ufh_loops"]} петель ТП ({summary["total_ufh_pipe_m"]} м) · {summary["water_sewer_points_count"]} точек ВК/К1<br/>
    <strong>Ориент. база материалов:</strong> Оч.1 = <strong>${summary["bom_phase1_usd"]}</strong> · Закладные Оч.2 (SB) = <strong>${summary["bom_phase2_usd"]}</strong>
  </div>

  <div class="phase1">
    <strong>Очередь 1 — Старый дом EH (активный этап до заливки чистовой стяжки):</strong>
    <ul>
      <li><strong>Котельная пом. 6:</strong> одноконтурный газовый котёл {summary["boiler_kw"]:g} кВт, БКН {summary["bkn_liters"]} л, гидрострелка на 3 контура, расширительные баки (24 л + 18 л), естественная вытяжка Ø150 и подпитка через редуктор 3 бар.</li>
      <li><strong>Отопление ({summary["ufh_supply_return_c"]} °C ТП / {summary["rad_supply_return_c"]} °C Рад.):</strong> 9 петель ТП PE-Xa 16×2.0 от шкафа ШК-1 (пом. 7) по ЭППС 50 мм + 5 стальных панельных радиаторов Т22 под окнами О1, О4, О2, О5, О8 + 2 водяных полотенцесушителя.</li>
      <li><strong>ХВС / ГВС / К1:</strong> ввод ПНД Ø32 (глубина ≥1.0 м), 14 точек водоразбора/слива с рециркуляцией ГВС, магистраль К1 Ø110 с уклоном i=0.02 к южному септику.</li>
    </ul>
  </div>

  <div class="phase2">
    <strong>Очередь 2 — Закладные трассы под Сауну/Бассейн (SB):</strong>
    заложить утеплённую теплотрассу <strong>PEX 2×25 мм в гильзе Ø110 (28 м)</strong> и ввод <strong>ХВС ПНД Ø32 (30 м)</strong> на север до бетонирования отмостки EH. Резерв мощности котла под SB: <strong>~{summary["sb_thermal_reserve_kw"]} кВт</strong>. Новый дом NH проектируется от собственного ТН воздух-вода.
  </div>

  <div class="assump">
    <strong>Допущения ([ASSUMPTION]), подлежащие проверке до закупки:</strong>
    1) Расчётная зимняя температура t<sub>нар</sub> = −14 °C (Ташкентская обл.).
    2) Давление в сети ХВС принято 2.8–3.5 бар; требуется фактический замер на вводе и выбор места септика/ЛОС.
    3) Высота радиатора Р-5 под окном кухни <strong>О8</strong> проверяется после обмера проёма (LiDAR / PKG_04).
  </div>

  <div class="alert">
    <strong>КРАСНАЯ ЗОНА (обязательная приёмка лицензированными инженерами):</strong>
    Газоснабжение и дымоход котла {summary["boiler_kw"]:g} кВт в пом. 6 (проект газовой службы, клапан САКЗ, 3-кратная естественная вытяжка и приток, проверка площади остекления О3), а также <strong>акт гидравлической опрессовки петель ТП давлением 6 бар (24 ч)</strong> строго до заливки стяжки.
  </div>

  <h2>Стандартизированная форма заявки на КП (RFQ) для подрядчиков ОВ/ВК</h2>
  <table>
    <thead>
      <tr><th>№</th><th>Очередь / Этап работ</th><th>Ед.</th><th>Объём</th><th>Цена работ, USD</th><th>Срок, дн.</th></tr>
    </thead>
    <tbody>
      <tr><td>1</td><td><strong>[Оч. 1]</strong> Укладка ЭППС 50 мм + 9 петель ТП ({summary["total_ufh_pipe_m"]} м) + шкаф ШК-1 + акт опрессовки 6 бар</td><td>м²</td><td>102</td><td></td><td></td></tr>
      <tr><td>2</td><td><strong>[Оч. 1]</strong> Разводка ХВС/ГВС (PEX) и канализации К1 (Ø110/50/40) — 14 точек + уличный кран</td><td>точек</td><td>14</td><td></td><td></td></tr>
      <tr><td>3</td><td><strong>[Оч. 1]</strong> Монтаж 5 радиаторов Т22 и 2 полотенцесушителей с термоголовками и опрессовкой</td><td>шт</td><td>7</td><td></td><td></td></tr>
      <tr><td>4</td><td><strong>[Оч. 1]</strong> Обвязка котельной пом. 6 (котёл {summary["boiler_kw"]:g} кВт, БКН {summary["bkn_liters"]} л, гидрострелка, дымоход, вентиляция Ø150)</td><td>компл</td><td>1</td><td></td><td></td></tr>
      <tr><td>5</td><td><strong>[Оч. 2 закл.]</strong> Закладные гильзы теплотрассы 2×25 и ХВС ПНД Ø32 на север к SB до отмостки</td><td>м</td><td>30</td><td></td><td></td></tr>
    </tbody>
  </table>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def build_drawings_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render single-page A3 02_Drawings.pdf for PKG_02_MEP_HVAC."""
    svg_plan = build_eh_mep_plan_svg(summary)
    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A3 landscape; margin: 10mm 12mm 28mm 12mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; color: #0f172a; margin: 0; }}
  .header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px; border-bottom: 2px solid #0f172a; padding-bottom: 4px; }}
  .title {{ font-size: 12.5pt; font-weight: 700; }}
  .sub {{ font-size: 8.2pt; color: #475569; }}
  .legend {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 7.8pt; margin-top: 5px; padding: 5px 8px; background: #f8fafc; border: 1px solid #cbd5e1; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title">ЛИСТ ОВ/ВК-1 ({PKG_VERSION}): План тёплого пола, радиаторов, ХВС/ГВС и К1 Старого дома EH (М 1:50)</div>
      <div class="sub">{html.escape(summary["object_name"])} · Единицы: мм · База: 01_BASE_GEOMETRY/dream_home.ifc (+1200 мм)</div>
    </div>
    <div class="sub"><strong>Пакет:</strong> PKG_02_MEP_HVAC · Котёл {summary["boiler_kw"]:g} кВт · {summary["total_ufh_loops"]} петель ТП</div>
  </div>
  {svg_plan}
  <div class="legend">
    <span><strong style="color:#ea580c;">■ Зоны ТП-1..ТП-9:</strong> PE-Xa 16×2.0 ({summary["total_ufh_pipe_m"]} м, отступ 600 мм под кухней)</span>
    <span><strong style="color:#b45309;">■ Р-1..Р-5:</strong> радиаторы Т22 (сверить низ О8 кухни)</span>
    <span><strong style="color:#0284c7;">▬ ХВС Ø32 / ПС-1..2:</strong> ввод ниже промерзания</span>
    <span><strong style="color:#78350f;">┈ К1 Ø110:</strong> канализация к септику (i=0.02)</span>
    <span><strong style="color:#dc2626;">■ Котельная [RED] / Гильза Оч.2 SB:</strong> газ, дымоход, резерв теплотрассы</span>
  </div>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def build_schematics_bindings_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render 03_Schematics_Bindings.pdf with boiler P&ID SVG, hydraulics, and D01-D05 bindings."""
    loop_rows = "".join(
        f"<tr><td><strong>{html.escape(lp['loop_id'])}</strong></td>"
        f"<td>{html.escape(lp['zone'])}</td><td>{html.escape(lp['pitch_mm'])}</td>"
        f"<td>{lp['area_m2']}</td><td>{lp['length_m']}</td><td>{lp['power_w']}</td>"
        f"<td>{lp['flow_l_min']}</td><td>{lp['pressure_drop_pa']}</td></tr>"
        for lp in summary["ufh_loops"]
    )
    rad_rows = "".join(
        f"<tr><td><strong>{html.escape(rd['rad_id'])}</strong></td>"
        f"<td>пом. {rd['room_num']}</td><td>{html.escape(rd['location'])}</td>"
        f"<td>{html.escape(rd['kind'])}</td><td>{rd['power_w']}</td>"
        f"<td>{html.escape(rd['connection'])}</td></tr>"
        for rd in summary["radiators"]
    )

    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4 landscape; margin: 12mm 12mm 30mm 12mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 8.0pt; color: #1c1917; }}
  h1 {{ font-size: 13.5pt; color: #0f172a; margin: 0 0 4px; }}
  h2 {{ font-size: 10pt; color: #0f172a; margin: 10px 0 4px; border-bottom: 1px solid #cbd5e1; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 3.5px 5px; text-align: left; vertical-align: top; }}
  th {{ background: #0f172a; color: #ffffff; }}
  .kpi {{ display: flex; flex-wrap: wrap; gap: 10px; margin: 6px 0; }}
  .kpi div {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px; padding: 5px 8px; }}
</style>
</head>
<body>
  <h1>ПРИНЦИПИАЛЬНАЯ СХЕМА КОТЕЛЬНОЙ (P&amp;ID), ГИДРАВЛИКА ТП И СТЫКОВКА СМЕЖНИКОВ</h1>
  <div class="kpi">
    <div><strong>Draw.io:</strong> <code>PKG_02_Boiler_PID.drawio</code></div>
    <div><strong>Теплопотери EH:</strong> {summary["total_heat_loss_kw"]} кВт (t<sub>нар</sub> = {summary["design_t_out_c"]:g} °C)</div>
    <div><strong>Котёл / БКН:</strong> {summary["boiler_kw"]:g} кВт / {summary["bkn_liters"]} л</div>
    <div><strong>ТП (PE-Xa 16×2):</strong> {summary["total_ufh_loops"]} пет., {summary["total_ufh_pipe_m"]} м, {summary["total_ufh_flow_l_min"]} л/мин</div>
    <div><strong>Резерв на SB:</strong> ~{summary["sb_thermal_reserve_kw"]} кВт</div>
  </div>

  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 180" style="width:100%;height:41mm;border:1px solid #cbd5e1;background:#ffffff;">
    <rect x="20" y="14" width="215" height="48" rx="6" fill="#fef2f2" stroke="#dc2626" stroke-width="2"/>
    <text x="127" y="34" text-anchor="middle" fill="#991b1b" font-size="9.5" font-weight="bold" font-family="DejaVu Sans">Газ + Клапан САКЗ [RED]</text>
    <text x="127" y="50" text-anchor="middle" fill="#991b1b" font-size="8.2" font-family="DejaVu Sans">Датчики CH4/CO · линия 2.02</text>
    <line x1="235" y1="38" x2="295" y2="38" stroke="#dc2626" stroke-width="2.5"/>

    <rect x="295" y="10" width="290" height="54" rx="6" fill="#dc2626"/>
    <text x="440" y="31" text-anchor="middle" fill="#fff" font-size="10.5" font-weight="bold" font-family="DejaVu Sans">Котёл {summary["boiler_kw"]:g} кВт (пом. 6)</text>
    <text x="440" y="48" text-anchor="middle" fill="#fee2e2" font-size="8.5" font-family="DejaVu Sans">Группа 3 бар · Дымоход · Вытяжка Ø150</text>

    <rect x="650" y="14" width="225" height="46" rx="6" fill="#0f172a"/>
    <text x="762" y="33" text-anchor="middle" fill="#fff" font-size="9.5" font-weight="bold" font-family="DejaVu Sans">Гидрострелка / Коллектор</text>
    <text x="762" y="49" text-anchor="middle" fill="#cbd5e1" font-size="8.2" font-family="DejaVu Sans">Расш. бак 24 л · Подпитка</text>
    <line x1="585" y1="37" x2="650" y2="37" stroke="#dc2626" stroke-width="2.5"/>

    <rect x="915" y="14" width="185" height="46" rx="6" fill="#ecfdf5" stroke="#059669" stroke-width="2"/>
    <text x="1007" y="33" text-anchor="middle" fill="#065f46" font-size="9.2" font-weight="bold" font-family="DejaVu Sans">ИБП 1.5 кВА (2.01)</text>
    <text x="1007" y="49" text-anchor="middle" fill="#065f46" font-size="8.0" font-family="DejaVu Sans">Стена С6, пом. 5</text>

    <line x1="762" y1="60" x2="762" y2="86" stroke="#0f172a" stroke-width="2"/>
    <line x1="150" y1="86" x2="970" y2="86" stroke="#0f172a" stroke-width="2"/>
    <line x1="150" y1="86" x2="150" y2="108" stroke="#0284c7" stroke-width="2"/>
    <line x1="425" y1="86" x2="425" y2="108" stroke="#d97706" stroke-width="2"/>
    <line x1="700" y1="86" x2="700" y2="108" stroke="#ea580c" stroke-width="2"/>
    <line x1="970" y1="86" x2="970" y2="108" stroke="#1d4ed8" stroke-width="2" stroke-dasharray="5,4"/>

    <rect x="25" y="108" width="250" height="58" rx="6" fill="#e0f2fe" stroke="#0284c7" stroke-width="2"/>
    <text x="150" y="126" text-anchor="middle" fill="#0369a1" font-size="9.6" font-weight="bold" font-family="DejaVu Sans">БКН {summary["bkn_liters"]} л (ГВС)</text>
    <text x="150" y="142" text-anchor="middle" fill="#0369a1" font-size="8.2" font-family="DejaVu Sans">Рециркуляция ПС-1/ПС-2</text>
    <text x="150" y="156" text-anchor="middle" fill="#334155" font-size="8.0" font-family="DejaVu Sans">Бак ГВС 18 л · 14 точек ВК</text>

    <rect x="300" y="108" width="250" height="58" rx="6" fill="#fffbeb" stroke="#d97706" stroke-width="2"/>
    <text x="425" y="126" text-anchor="middle" fill="#92400e" font-size="9.6" font-weight="bold" font-family="DejaVu Sans">Радиаторы ({summary["rad_supply_return_c"]} °C)</text>
    <text x="425" y="142" text-anchor="middle" fill="#92400e" font-size="8.2" font-family="DejaVu Sans">Р-1..Р-5 ({summary["total_radiators_kw"]} кВт с ПС)</text>
    <text x="425" y="156" text-anchor="middle" fill="#334155" font-size="8.0" font-family="DejaVu Sans">Стальные панельные Т22</text>

    <rect x="575" y="108" width="250" height="58" rx="6" fill="#ffedd5" stroke="#ea580c" stroke-width="2"/>
    <text x="700" y="126" text-anchor="middle" fill="#9a3412" font-size="9.6" font-weight="bold" font-family="DejaVu Sans">Тёплый пол ({summary["ufh_supply_return_c"]} °C)</text>
    <text x="700" y="142" text-anchor="middle" fill="#9a3412" font-size="8.2" font-family="DejaVu Sans">ШК-1: {summary["total_ufh_loops"]} пет. · {summary["total_ufh_pipe_m"]} м</text>
    <text x="700" y="156" text-anchor="middle" fill="#334155" font-size="8.0" font-family="DejaVu Sans">Опрессовка 6 бар до стяжки</text>

    <rect x="850" y="108" width="245" height="58" rx="6" fill="#eff6ff" stroke="#1d4ed8" stroke-width="2"/>
    <text x="972" y="126" text-anchor="middle" fill="#1e3a8a" font-size="9.6" font-weight="bold" font-family="DejaVu Sans">Оч.2: Теплотрасса SB</text>
    <text x="972" y="142" text-anchor="middle" fill="#1e3a8a" font-size="8.2" font-family="DejaVu Sans">PEX 2×25 + ХВС Ø32 (28 м)</text>
    <text x="972" y="156" text-anchor="middle" fill="#334155" font-size="8.0" font-family="DejaVu Sans">Резерв ~{summary["sb_thermal_reserve_kw"]} кВт</text>
  </svg>

  <h2>Гидравлическая таблица петель тёплого пола (ΔT = 7 K, макс. ΔP = {summary["max_loop_dp_pa"]} Па)</h2>
  <table>
    <thead>
      <tr><th>Петля</th><th>Зона</th><th>Шаг, мм</th><th>Площадь, м²</th><th>Длина, м</th><th>Q, Вт</th><th>Расход, л/мин</th><th>ΔP, Па</th></tr>
    </thead>
    <tbody>{loop_rows}</tbody>
  </table>

  <h2>Ведомость радиаторов и полотенцесушителей</h2>
  <table>
    <thead>
      <tr><th>Марка</th><th>Помещение</th><th>Привязка</th><th>Тип / габарит</th><th>Мощность, Вт</th><th>Подключение</th></tr>
    </thead>
    <tbody>{rad_rows}</tbody>
  </table>

  <h2>Стыковка со смежными разделами (D01–D05)</h2>
  <table>
    <thead><tr><th>Смежный домен</th><th>Точка стыковки</th><th>Требование до начала работ</th></tr></thead>
    <tbody>
      <tr><td><strong>D01 (Обмер EH / PKG_04)</strong></td><td>Отметка чистого пола, перепад пола пом. 6 (-750?), проёмы О8/О9</td><td>Согласовать высоту стяжки над ЭППС 50 мм и размер окна О8 под радиатор Р-5</td></tr>
      <tr><td><strong>D02 (Электрика / PKG_01)</strong></td><td>Линии 2.01 (котёл/насосы через ИБП) и 2.02 (САКЗ), УЗО 10 мА</td><td>Не заводить трубы под щитом ВРУ (стена С6); розетки ИБП в сухой зоне пом. 6</td></tr>
      <tr><td><strong>D04 (Мебель / Кухня)</strong></td><td>пом. 8 Кухня: зона без петель ТП (600 мм), вывод мойки/ПММ ВК-11/12</td><td>Подтвердить расположение гарнитура до укладки петли ТП-9</td></tr>
      <tr><td><strong>D05 (Двор / Ландшафт)</strong></td><td>Выпуск К1 Ø110 к септику, ввод ХВС Ø32, гильза Оч.2 к SB</td><td>Уложить все подземные гильзы до заливки отмостки и брусчатки</td></tr>
    </tbody>
  </table>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def main() -> None:
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    WIP_D03.mkdir(parents=True, exist_ok=True)
    DELIV_PKG02.mkdir(parents=True, exist_ok=True)

    meta_file = DELIV_PKG02 / "package_meta.json"
    saved_meta = meta_file.read_bytes() if meta_file.is_file() else None
    archive_existing_files(DELIV_PKG02, ARCHIVE_PKG02)
    if saved_meta is not None:
        meta_file.write_bytes(saved_meta)

    shutil.copy2(WIP_D03 / "04_BOM_Spec.xlsx", DELIV_PKG02 / "04_BOM_Spec.xlsx")

    pid_path = WIP_D03 / "PKG_02_Boiler_PID.drawio"
    generate_pid_drawio(summary, pid_path)

    build_tz_and_rfq_pdf(summary, DELIV_PKG02 / "01_TZ_and_RFQ.pdf")
    build_drawings_pdf(summary, DELIV_PKG02 / "02_Drawings.pdf")
    build_schematics_bindings_pdf(summary, DELIV_PKG02 / "03_Schematics_Bindings.pdf")
    print("[PKG_02 ARTIFACTS OK]", pid_path.name, "-> 3 PDFs + XLSX ready for stamping")


if __name__ == "__main__":
    main()
