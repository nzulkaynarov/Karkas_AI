"""Generate PKG_01_Electrical v1.1 phased artifacts for Yangibazar (KRK-001).

Generates:
  1. 02_WORK_IN_PROGRESS/D02_Electrical_Automation/PKG_01_Single_Line.drawio
  2. 03_DELIVERABLES/PKG_01_Electrical/01_TZ_and_RFQ.pdf
  3. 03_DELIVERABLES/PKG_01_Electrical/02_Drawings.pdf (1:50 world-coord plan from IFC +1200mm)
  4. 03_DELIVERABLES/PKG_01_Electrical/03_Schematics_Bindings.pdf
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

WIP_D02 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation"
DELIV_PKG01 = REPO_ROOT / "03_DELIVERABLES" / "PKG_01_Electrical"
ARCHIVE_PKG01 = REPO_ROOT / "99_ARCHIVE" / "PKG_01_Electrical"
PKG_VERSION = read_draft_version(DELIV_PKG01, "v1.1")
SUMMARY_PATH = WIP_D02 / "electrical_summary.json"
SECTION_PATH = WIP_D02 / "eh_section_1200.json"


def generate_drawio_xml(summary: dict[str, Any], out_path: Path) -> None:
    """Build a valid Draw.io (.drawio) single-line diagram XML for phased PKG_01_Electrical."""
    mxfile = ET.Element("mxfile", host="app.diagrams.net", type="device")
    diagram = ET.SubElement(
        mxfile, "diagram", id="pkg01-sld-v11", name="Однолинейная схема KRK-001 (Очередь 1+2)"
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

    def add_box(
        cell_id: str,
        label: str,
        x: int,
        y: int,
        w: int,
        h: int,
        style: str,
    ) -> None:
        cell = ET.SubElement(
            root,
            "mxCell",
            id=cell_id,
            value=label,
            style=style,
            vertex="1",
            parent="1",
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

    def add_edge(cell_id: str, src: str, dst: str, label: str, style: str = "") -> None:
        edge_style = (
            style
            or "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;"
            "jettySize=auto;html=1;strokeColor=#0f172a;strokeWidth=2;"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            id=cell_id,
            value=label,
            style=edge_style,
            edge="1",
            parent="1",
            source=src,
            target=dst,
        )
        ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})

    box_dark = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#0f172a;fontColor=#ffffff;"
        "strokeColor=#0f172a;fontStyle=1;fontSize=12;"
    )
    box_phase1 = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#ecfdf5;fontColor=#065f46;"
        "strokeColor=#059669;strokeWidth=2;fontStyle=1;fontSize=11;"
    )
    box_panel = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#eff6ff;fontColor=#1e3a8a;"
        "strokeColor=#1d4ed8;strokeWidth=2;fontStyle=1;fontSize=11;"
    )
    box_red = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#fef2f2;fontColor=#991b1b;"
        "strokeColor=#dc2626;strokeWidth=2;fontSize=10;"
    )
    box_circuit_p1 = (
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#f0fdf4;fontColor=#1c1917;"
        "strokeColor=#059669;align=left;spacingLeft=6;fontSize=10;"
    )
    box_circuit_p2 = (
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#ffffff;fontColor=#1c1917;"
        "strokeColor=#78716c;align=left;spacingLeft=6;fontSize=10;"
    )

    add_box(
        "res",
        "ОЧЕРЕДЬ 1: Ввод РЭС 3Ф 380/220В\nЩУЭ на границе въезда\n[ASSUMPTION: ТУ 15–25 кВт]",
        640,
        30,
        300,
        70,
        box_dark,
    )
    add_box(
        "vru",
        "ОЧЕРЕДЬ 1: ВРУ-Участок (пом. 5 EH, стена С6 вне котельной)\n"
        "Рубильник 63А 4P + C40A 4P + УЗИП Тип 1+2 + 3×РН-63А\n"
        "Контур заземления R <= 4 Ом [RED ZONE]",
        560,
        135,
        460,
        85,
        box_dark,
    )
    add_edge("e_res_vru", "res", "vru", "ВБШвнг(А)-LS 5×10 (25 м) в ПНД")

    add_box(
        "ses",
        "ОЧЕРЕДЬ 2 (ПЛАН): СЭС 3 кВт (кровля NH)\n7 панелей + инвертор + УЗИП DC/AC [RED ZONE]",
        1110,
        145,
        290,
        65,
        box_red,
    )
    add_edge(
        "e_ses_vru",
        "ses",
        "vru",
        "C16A 2P (двунапр.)",
        "edgeStyle=orthogonalEdgeStyle;strokeColor=#dc2626;strokeWidth=2;dashed=1;",
    )

    pt = summary["panel_totals"]
    p2_key = "ВРУ + ЩР-2 (EH, строит.)"
    p1_key = "ЩР-1 (Новый дом NH)"
    p3_key = "ЩР-3 (Сауна/Бассейн SB)"

    panels_cfg = [
        (
            "p2",
            f"ОЧЕРЕДЬ 1 (СТРОИТ.): {p2_key}\n"
            "Стена С6 в пом. 5 (вне пом. 6 Котельная) | ИБП 1.5 кВА\n"
            f"Р уст={pt[p2_key]['installed_kw']} кВт | Р расч={pt[p2_key]['design_kw']} кВт",
            60,
            box_phase1,
            "Внутренняя шина ВРУ (EH пом. 1–8)",
        ),
        (
            "p1",
            f"ОЧЕРЕДЬ 2 (ПЛАН): {p1_key}\n"
            "Тех. помещение 4.3 м² | Гильза ПНД Ø50 заложена сейчас\n"
            f"Р уст={pt[p1_key]['installed_kw']} кВт | Р расч={pt[p1_key]['design_kw']} кВт",
            580,
            box_panel,
            "Резерв C32A 4P | ВБШвнг-LS 5×6 (22 м)",
        ),
        (
            "p3",
            f"ОЧЕРЕДЬ 2 (ПЛАН): {p3_key}\n"
            "Хозблок 5.9 м² | Гильза ПНД Ø50 заложена сейчас\n"
            f"Р уст={pt[p3_key]['installed_kw']} кВт | Р расч={pt[p3_key]['design_kw']} кВт",
            1100,
            box_panel,
            "Резерв C32A 4P | ВБШвнг-LS 5×6 (28 м)",
        ),
    ]

    for pid, title, x_pos, style, feeder_lbl in panels_cfg:
        add_box(pid, title, x_pos, 285, 450, 82, style)
        edge_style = (
            "edgeStyle=orthogonalEdgeStyle;strokeColor=#059669;strokeWidth=2.5;"
            if pid == "p2"
            else "edgeStyle=orthogonalEdgeStyle;strokeColor=#1d4ed8;strokeWidth=2;dashed=1;"
        )
        add_edge(f"e_vru_{pid}", "vru", pid, feeder_lbl, edge_style)

    panel_prefix_map = {
        p2_key: ("p2", 60),
        p1_key: ("p1", 580),
        p3_key: ("p3", 1100),
    }

    y_counters = {"p2": 395, "p1": 395, "p3": 395}
    for idx, c in enumerate(summary["circuits"]):
        pid, base_x = panel_prefix_map[c["panel"]]
        cy = y_counters[pid]
        y_counters[pid] += 54
        stage_tag = "Оч.1" if "Очередь 1" in c["stage"] else "Оч.2"
        if c["red_zone"]:
            style = box_red
        elif pid == "p2":
            style = box_circuit_p1
        else:
            style = box_circuit_p2
        label = (
            f"[{stage_tag}] {c['cid']} [{c['phase']}] {c['name']} ({c['power_w']} Вт)\n"
            f"{c['breaker']} | {c['rcd']} | {c['cable']} ({c['length_m']} м)"
        )
        cid = f"c_{idx}"
        add_box(cid, label, base_x, cy, 450, 46, style)
        add_edge(f"ec_{idx}", pid, cid, "", "strokeColor=#94a3b8;strokeWidth=1;")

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
    """Convert a polygon with exterior ring and holes to an SVG path string (Y negated)."""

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


def build_eh_ifc_plan_svg() -> str:
    """Render true 1:50 world-coordinate EH plan SVG sliced from dream_home.ifc (+1200mm)."""
    section = json.loads(SECTION_PATH.read_text(encoding="utf-8"))
    wall_polys = section["wall_polys"]
    openings = section["openings"]
    rooms = section["rooms"]

    # World bounds in mm: EH spans X=13314..26314, Y=0..10300; North Veranda Y=10300..13800
    vx0, vy0, vw, vh = 10800.0, -14800.0, 18400.0, 17300.0

    # 1. Cut brick wall polygons with even-odd fill + hatch overlay
    wall_paths: list[str] = []
    for poly in wall_polys:
        d = _poly_to_path_d(poly)
        if not d:
            continue
        wall_paths.append(
            f'<path d="{d}" fill="url(#brickHatch)" fill-rule="evenodd" '
            'stroke="#1e293b" stroke-width="32" stroke-linejoin="miter" />'
        )

    # 2. Architectural opening symbols (windows & doors) expanded slightly for print clarity
    opening_svg: list[str] = []
    for op in openings:
        x0, y0, x1, y1 = op["bbox"]
        w = x1 - x0
        h = y1 - y0
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        draw_w = max(w, 240.0)
        draw_h = max(h, 240.0)
        sx = cx - draw_w / 2.0
        sy = -(cy + draw_h / 2.0)

        num = int(str(op["name"]).rsplit("_", 1)[-1])
        is_win = op["kind"] == "IfcWindow"
        mark = f"О{num}" if is_win else f"Д{num}"
        fill = "#bae6fd" if is_win else "#fef3c7"
        stroke = "#0284c7" if is_win else "#b45309"

        opening_svg.append(
            f'<rect x="{sx:.1f}" y="{sy:.1f}" width="{draw_w:.1f}" height="{draw_h:.1f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="24" />'
        )
        # Position mark subtly outward/clear of center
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
            f'font-family="DejaVu Sans" font-size="165" font-weight="bold" fill="{stroke}">'
            f"{html.escape(mark)}</text>"
        )

    # 3. Veranda north of wall +Y (17937..26314, Y=10300..13800)
    veranda_svg = (
        '<rect x="17937" y="-13800" width="8377" height="3500" '
        'fill="#f8fafc" fill-opacity="0.7" stroke="#64748b" stroke-width="35" '
        'stroke-dasharray="220,140" />'
        '<text x="20150" y="-12250" text-anchor="middle" font-family="DejaVu Sans" '
        'font-size="230" font-weight="bold" fill="#334155">Веранда 27.3 м² (8.38 × 3.50 м)</text>'
        '<text x="20150" y="-11830" text-anchor="middle" font-family="DejaVu Sans" '
        'font-size="180" fill="#475569">линия 2.08: свет и террасные розетки IP44</text>'
    )

    # 4. Decoded rooms пом. 1..8 with explicit label coordinates preventing any overlap
    room_meta: dict[int, tuple[str, str, tuple[float, float]]] = {
        1: ("Детская", "лин. 2.06 (свет/роз.)", (15950.0, -2450.0)),
        2: ("Ванная", "лин. 2.04 [УЗО 10мА]", (15380.0, -5420.0)),
        3: ("Мастер-спальня", "лин. 2.06 (свет/роз.)", (15950.0, -8260.0)),
        4: ("Холл", "лин. 2.07", (17480.0, -5600.0)),
        5: ("Гостиная-столовая", "лин. 2.07 (ТВ / розетки / свет)", (20550.0, -5950.0)),
        6: ("Котельная 28кВт", "лин. 2.01–2.02 [RED]", (24590.0, -1950.0)),
        7: ("Душевая", "лин. 2.04 [10мА]", (24320.0, -3780.0)),
        8: ("Кухня", "лин. 2.03, 2.05", (24590.0, -6850.0)),
    }

    rooms_svg: list[str] = []
    for rm in rooms:
        num = int(rm["num"])
        title, circ_note, (lx, ly) = room_meta[num]
        lx, ly = _shifted_label(num, lx, ly, rm["bounds"])
        area = rm["area_m2"]
        f_title = 170 if num in {4, 6, 7} else (205 if num == 8 else 240)
        f_sub = 132 if num in {4, 6, 7} else (148 if num == 8 else 180)
        rooms_svg.append(
            f'<text x="{lx:.0f}" y="{ly:.0f}" text-anchor="middle" '
            f'font-family="DejaVu Sans" font-size="{f_title}" font-weight="bold" fill="#0f172a">'
            f"пом. {num} · {html.escape(title)}</text>"
            f'<text x="{lx:.0f}" y="{ly + f_title + 40:.0f}" text-anchor="middle" '
            f'font-family="DejaVu Sans" font-size="{f_sub}" fill="#475569">'
            f"{area:.2f} м² · {html.escape(circ_note)}</text>"
        )

    # 5. Electrical equipment & cable trunks in world mm (Y negated for SVG)
    # Place ВРУ+ЩР-2 inside пом. 5 on dry brick partition wall С6 (X=22790, Y=3100 -> SVG y=-3100)
    routes_svg = [
        # Incoming underground cable from ЩУЭ (South entrance)
        (
            '<line x1="22790" y1="1250" x2="22790" y2="-3100" stroke="#dc2626" '
            'stroke-width="95" stroke-dasharray="220,120" />'
            '<rect x="21150" y="650" width="2950" height="440" rx="70" fill="#ffffff" '
            'stroke="#dc2626" stroke-width="25" />'
            '<text x="22625" y="945" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="185" font-weight="bold" fill="#dc2626">ВБШвнг 5×10 (25м) в ПНД</text>'
        ),
        # Outgoing Phase 2 West reserve sleeve (to NH ЩР-1)
        (
            '<polyline points="22420,-3100 12300,-3100" fill="none" stroke="#2563eb" '
            'stroke-width="85" stroke-dasharray="200,150" />'
            '<rect x="11050" y="-3850" width="2450" height="580" rx="80" fill="#eff6ff" '
            'stroke="#1d4ed8" stroke-width="35" />'
            '<text x="12275" y="-3600" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="185" font-weight="bold" fill="#1e3a8a">Оч.2: ЩР-1 (NH)</text>'
            '<text x="12275" y="-3380" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="155" fill="#1e3a8a">Гильза ПНД Ø50 (22м)</text>'
        ),
        # Outgoing Phase 2 North reserve sleeve (to SB ЩР-3)
        (
            '<polyline points="22790,-3350 22790,-10550 25550,-10550 25550,-13950" fill="none" '
            'stroke="#2563eb" stroke-width="85" stroke-dasharray="200,150" />'
            '<rect x="23450" y="-14550" width="3350" height="580" rx="80" fill="#eff6ff" '
            'stroke="#1d4ed8" stroke-width="35" />'
            '<text x="25125" y="-14300" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="185" font-weight="bold" fill="#1e3a8a">Оч.2: ЩР-3 (SB / Бассейн)</text>'
            '<text x="25125" y="-14080" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="155" fill="#1e3a8a">Гильза ПНД Ø50 (28м)</text>'
        ),
        # Feeder ВРУ -> Boiler 28kW + САКЗ inside пом. 6
        (
            '<polyline points="22780,-2900 22780,-950 24550,-950" fill="none" '
            'stroke="#dc2626" stroke-width="70" />'
        ),
        # Feeder ВРУ -> Wet Zone пом. 7
        ('<line x1="22780" y1="-3100" x2="25250" y2="-3100" stroke="#0284c7" stroke-width="65" />'),
        # Feeder ВРУ -> Kitchen пом. 8
        (
            '<polyline points="22790,-3300 22790,-8650 25300,-8650" fill="none" '
            'stroke="#059669" stroke-width="65" />'
        ),
        # Feeder ВРУ -> Veranda line 2.08 (along east Veranda bay, clear of text)
        (
            '<polyline points="25300,-8650 25300,-12050 23200,-12050" fill="none" '
            'stroke="#059669" stroke-width="55" stroke-dasharray="140,100" />'
        ),
    ]

    nodes_svg = [
        # ЩУЭ South
        (
            '<rect x="22320" y="1100" width="600" height="420" rx="60" fill="#0f172a" '
            'stroke="#ffffff" stroke-width="45" />'
            '<rect x="20620" y="1580" width="4000" height="500" rx="80" fill="#0f172a" />'
            '<text x="22790" y="1900" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="185" font-weight="bold" fill="#ffffff">'
            "ЩУЭ РЭС (граница въезда, юг)</text>"
        ),
        # ВРУ + ЩР-2 inside пом. 5 on wall С6 (strictly outside пом. 6)
        (
            '<rect x="22320" y="-3400" width="540" height="600" rx="60" fill="#059669" '
            'stroke="#ffffff" stroke-width="55" />'
            '<rect x="18620" y="-4260" width="4020" height="720" rx="80" fill="#065f46" />'
            '<text x="20630" y="-3940" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="185" font-weight="bold" fill="#ffffff">'
            "ВРУ + ЩР-2 (54 мод., Очередь 1)</text>"
            '<text x="20630" y="-3690" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="155" fill="#d1fae5">Стена С6 (пом. 5), вне котельной</text>'
        ),
        # ИБП + Котёл 28 кВт + САКЗ inside пом. 6
        (
            '<circle cx="24600" cy="-950" r="220" fill="#dc2626" stroke="#ffffff" stroke-width="45" />'
            '<rect x="23350" y="-690" width="2480" height="420" rx="60" fill="#fef2f2" '
            'stroke="#dc2626" stroke-width="28" />'
            '<text x="24590" y="-420" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="138" font-weight="bold" fill="#991b1b">ИБП 1.5 кВА + Котёл + САКЗ</text>'
        ),
        # Kitchen block in пом. 8
        (
            '<rect x="25080" y="-8920" width="560" height="560" rx="70" fill="#059669" '
            'stroke="#ffffff" stroke-width="45" />'
            '<rect x="23450" y="-9620" width="2360" height="540" rx="60" fill="#ecfdf5" '
            'stroke="#059669" stroke-width="25" />'
            '<text x="24630" y="-9380" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="165" font-weight="bold" fill="#065f46">Кухня: 2.03 + 2.05</text>'
            '<text x="24630" y="-9160" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="145" fill="#065f46">[О8/О9 замер высоты!]</text>'
        ),
        # Wet zones 10mA (пом. 7 & пом. 2)
        (
            '<circle cx="25350" cy="-3100" r="210" fill="#0284c7" stroke="#ffffff" stroke-width="45" />'
            '<circle cx="14300" cy="-6150" r="210" fill="#0284c7" stroke="#ffffff" stroke-width="45" />'
            '<rect x="13780" y="-6520" width="1280" height="310" rx="50" fill="#e0f2fe" '
            'stroke="#0284c7" stroke-width="22" />'
            '<text x="14420" y="-6315" text-anchor="middle" font-family="DejaVu Sans" '
            'font-size="150" font-weight="bold" fill="#0369a1">УЗО 10 мА</text>'
        ),
    ]

    # 6. Exterior dimension lines (13 000 mm x 10 300 mm)
    dims_svg = (
        # Horizontal 13000 mm at bottom
        '<line x1="13314" y1="620" x2="26175" y2="620" stroke="#334155" stroke-width="28" />'
        '<line x1="13314" y1="200" x2="13314" y2="780" stroke="#334155" stroke-width="24" />'
        '<line x1="26175" y1="200" x2="26175" y2="780" stroke="#334155" stroke-width="24" />'
        '<rect x="18400" y="390" width="2200" height="420" fill="#ffffff" />'
        '<text x="19500" y="680" text-anchor="middle" font-family="DejaVu Sans" '
        'font-size="220" font-weight="bold" fill="#0f172a">13 000 мм</text>'
        # Vertical 10300 mm on right side
        '<line x1="27150" y1="0" x2="27150" y2="-10368" stroke="#334155" stroke-width="28" />'
        '<line x1="26550" y1="0" x2="27350" y2="0" stroke="#334155" stroke-width="24" />'
        '<line x1="26550" y1="-10368" x2="27350" y2="-10368" stroke="#334155" stroke-width="24" />'
        '<text x="27520" y="-5150" text-anchor="middle" transform="rotate(-90 27520 -5150)" '
        'font-family="DejaVu Sans" font-size="220" font-weight="bold" fill="#0f172a">'
        "10 300 мм</text>"
    )

    defs = (
        "<defs>"
        '<pattern id="brickHatch" width="220" height="220" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)">'
        '<rect width="220" height="220" fill="#e2e8f0" />'
        '<line x1="0" y1="0" x2="0" y2="220" stroke="#94a3b8" stroke-width="24" />'
        "</pattern>"
        "</defs>"
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="{vx0:.1f} {vy0:.1f} {vw:.1f} {vh:.1f}" '
        'style="width:100%;height:212mm;border:1px solid #cbd5e1;background:#ffffff;">'
        + defs
        + veranda_svg
        + "".join(wall_paths)
        + "".join(opening_svg)
        + "".join(routes_svg)
        + "".join(rooms_svg)
        + "".join(nodes_svg)
        + dims_svg
        + "</svg>"
    )


def build_tz_and_rfq_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render phased 01_TZ_and_RFQ.pdf using WeasyPrint."""
    red_circuits = [c for c in summary["circuits"] if c["red_zone"]]
    red_rows = "".join(
        f"<tr><td>{html.escape(c['cid'])}</td><td>{html.escape(c['stage'])}</td>"
        f"<td>{html.escape(c['panel'])}</td><td>{html.escape(c['name'])}</td>"
        f"<td>{html.escape(c['note'])}</td></tr>"
        for c in red_circuits
    )

    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4 portrait; margin: 15mm 14mm 30mm 14mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 9.1pt; color: #1c1917; line-height: 1.4; }}
  h1 {{ font-size: 15pt; color: #0f172a; margin: 0 0 6px; }}
  h2 {{ font-size: 11pt; color: #0f172a; border-bottom: 1.5px solid #cbd5e1; padding-bottom: 3px; margin-top: 12px; }}
  .meta {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 9px 10px; margin-bottom: 10px; font-size: 8.6pt; }}
  .phase1 {{ background: #ecfdf5; border-left: 4px solid #059669; padding: 7px 10px; margin: 8px 0; font-size: 8.6pt; }}
  .phase2 {{ background: #eff6ff; border-left: 4px solid #1d4ed8; padding: 7px 10px; margin: 8px 0; font-size: 8.6pt; }}
  .alert {{ background: #fef2f2; border-left: 4px solid #dc2626; padding: 7px 10px; margin: 8px 0; font-size: 8.5pt; }}
  .assump {{ background: #fffbeb; border-left: 4px solid #d97706; padding: 7px 10px; margin: 8px 0; font-size: 8.5pt; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 8.1pt; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 4.5px 6px; text-align: left; vertical-align: top; }}
  th {{ background: #0f172a; color: #ffffff; font-weight: 700; }}
</style>
</head>
<body>
  <h1>ТЕХНИЧЕСКОЕ ЗАДАНИЕ И ЗАЯВКА НА КП (RFQ) · {PKG_VERSION}</h1>
  <div class="meta">
    <strong>Пакет:</strong> PKG_01_Electrical — Поэтапное электроснабжение усадьбы KRK-001<br/>
    <strong>Объект:</strong> {html.escape(summary["object_name"])} · Ташкент, пос. Янгибазар (участок 30.6 × 30.4 м)<br/>
    <strong>Старт (Очередь 1 · EH):</strong> {summary["eh_circuits_count"]} линий · P<sub>расч</sub> = {summary["eh_simultaneous_kw"]} кВт · Перекос фаз = {summary["eh_unbalance_pct"]}% · База материалов: <strong>${summary["bom_phase1_usd"]}</strong><br/>
    <strong>Полное развитие (Очередь 1 + 2):</strong> {summary["total_circuits"]} линий · P<sub>расч. участка</sub> = {summary["site_simultaneous_kw"]} кВт · Перекос = {summary["phase_unbalance_pct"]}% · План Оч.2: <strong>${summary["bom_phase2_usd"]}</strong>
  </div>

  <h2>1. Поэтапная архитектура (Очередь 1 — активный монтаж EH; Очередь 2 — план NH/SB)</h2>
  <div class="phase1">
    <strong>Очередь 1 — Старый дом EH (13 000 × 10 300 мм, пом. 1–8 + Веранда 27.3 м², строит. готовность):</strong>
    <ul>
      <li><strong>ЩУЭ на границе въезда:</strong> ввод 3Ф 380/220 В (TN-C-S), кабель ВБШвнг(А)-LS 5×10 (25 м) в ПНД к ВРУ.</li>
      <li><strong>ВРУ-Участок + ЩР-2 (54 мод.):</strong> монтируется на сухой кирпичной стене С6 в <strong>пом. 5 (Гостиная)</strong> строго вне газовой котельной (пом. 6). Питает линии <strong>2.01–2.08</strong>: котёл 28 кВт + САКЗ через ИБП 1.5 кВА, индукцию/духовку Кухни (пом. 8), мокрые зоны пом. 2 и пом. 7 через УЗО 10 мА, Детскую/Спальню (пом. 1/3), Веранду и привод ворот.</li>
      <li><strong>Закладные гильзы сейчас:</strong> уложить 2 трассы ПНД Ø50 (22 м на запад к NH и 28 м на север к SB) до заливки отмостки EH.</li>
    </ul>
  </div>

  <div class="phase2">
    <strong>Очередь 2 — Планируемые постройки (закупка щитов и кабелей на этапе коробки NH и SB):</strong>
    <ul>
      <li><strong>ЩР-1 (Новый дом NH, тех. помещение 4.3 м²):</strong> 7 линий (1.01–1.07), включая ТН 3Ф, индукцию, конвекторы 2-го этажа и СЭС 3 кВт (7 панелей, южный скат).</li>
      <li><strong>ЩР-3 (Хозблок 5.9 м² / Сауна / Бассейн / Барбекю):</strong> 5 линий (3.01–3.05), включая каменку 7.5 кВт (SiHF), бассейн 3.5×7.0 м (УЗО 10 мА + ДСУП) и барбекю 7.3×3.4 м.</li>
    </ul>
  </div>

  <div class="assump">
    <strong>Допущения и риски обмера ([ASSUMPTION]):</strong>
    1) Выделенная мощность РЭС принята 15 кВт (для полной Очереди 1+2 требуется запрос ТУ 25 кВт либо реле приоритета на каменку).
    2) Окна и подоконники <strong>пом. 8 Кухни (О8, О9)</strong> в модели <code>dream_home.ifc</code> имеют статус «из SketchUp / предварительно» — разметку фартука и розеток кухни (лин. 2.05) выполнять после натурного обмера по <code>PKG_04_General_Works</code>.
  </div>

  <div class="alert">
    <strong>КРАСНАЯ ЗОНА (обязательная приёмка лицензированным инженером):</strong>
    Проверка токов КЗ, селективности, сопротивления контура заземления (R &le; 4 Ом), ДСУП влажных зон и срабатывания клапана САКЗ в пом. 6 перед пуском напряжения.
  </div>

  <table>
    <thead><tr><th>Линия</th><th>Очередь</th><th>Щит</th><th>Узел Красной зоны</th><th>Требование</th></tr></thead>
    <tbody>{red_rows}</tbody>
  </table>

  <h2>2. Поэтапная заявка на КП (RFQ) для подрядчиков (привязка к <code>04_BOM_Spec.xlsx</code>)</h2>
  <table>
    <thead>
      <tr><th>№</th><th>Очередь / Этап работ</th><th>Ед.</th><th>Объём</th><th>Цена работ, USD</th><th>Срок, дн.</th></tr>
    </thead>
    <tbody>
      <tr><td>1</td><td><strong>[Оч. 1]</strong> Контур заземления ВРУ R &le; 4 Ом + ДСУП пом. 2/6/7 + протокол замера</td><td>компл</td><td>1</td><td></td><td></td></tr>
      <tr><td>2</td><td><strong>[Оч. 1]</strong> Траншея ввода 5×10 (25 м) + укладка закладных гильз ПНД Ø50 к NH и SB (50 м) + лента</td><td>м</td><td>75</td><td></td><td></td></tr>
      <tr><td>3</td><td><strong>[Оч. 1]</strong> Сборка ВРУ + ЩР-2 (54 мод., стена С6 пом. 5) + монтаж ИБП котельной 1.5 кВА</td><td>щит</td><td>1</td><td></td><td></td></tr>
      <tr><td>4</td><td><strong>[Оч. 1]</strong> Внутренний электромонтаж Старого дома EH (пом. 1–8 + Веранда + ворота, 8 линий 2.01–2.08)</td><td>линий</td><td>8</td><td></td><td></td></tr>
      <tr><td>5</td><td><strong>[Оч. 2 опц.]</strong> Ввод фидеров 5×6 в гильзы + щиты ЩР-1, ЩР-3 + монтаж NH/Сауна/Бассейн/Барбекю/СЭС</td><td>линий</td><td>12</td><td></td><td></td></tr>
    </tbody>
  </table>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def build_drawings_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render single-page A3 02_Drawings.pdf from true world-coordinate IFC +1200mm section."""
    svg_plan = build_eh_ifc_plan_svg()
    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A3 landscape; margin: 10mm 12mm 28mm 12mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; color: #0f172a; margin: 0; }}
  .header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px; border-bottom: 2px solid #0f172a; padding-bottom: 4px; }}
  .title {{ font-size: 12.5pt; font-weight: 700; }}
  .sub {{ font-size: 8.3pt; color: #475569; }}
  .legend {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 7.9pt; margin-top: 5px; padding: 5px 8px; background: #f8fafc; border: 1px solid #cbd5e1; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title">ЛИСТ ЭМ-1 ({PKG_VERSION}): План электроснабжения Старого дома EH (М 1:50, сечение IFC +1200 мм)</div>
      <div class="sub">{html.escape(summary["object_name"])} · Единицы: мм · База: 01_BASE_GEOMETRY/dream_home.ifc (пом. 1–8)</div>
    </div>
    <div class="sub"><strong>Пакет:</strong> PKG_01_Electrical · <strong>Очередь 1:</strong> габарит EH 13 000 × 10 300 мм</div>
  </div>
  {svg_plan}
  <div class="legend">
    <span><strong style="color:#059669;">■ ВРУ + ЩР-2:</strong> стена С6 в пом. 5 (вне котельной)</span>
    <span><strong style="color:#dc2626;">▬ Ввод 5×10 / Котёл + САКЗ [RED ZONE]:</strong> повышенная ответственность</span>
    <span><strong style="color:#0284c7;">● Мокрые зоны (пом. 2, 7):</strong> УЗО 10 мА + ДСУП</span>
    <span><strong style="color:#2563eb;">┈ Очередь 2 (NH / SB):</strong> закладные гильзы ПНД Ø50 до заливки отмостки</span>
    <span><strong>О1–О9 / Д1–Д7:</strong> проёмы по IFC (высоту О8/О9 кухни уточнить по обмеру)</span>
  </div>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def build_schematics_bindings_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render phased 03_Schematics_Bindings.pdf with block SLD SVG, schedule, and D01-D05 bindings."""
    rows_html = "".join(
        f'<tr class="{"red-row" if c["red_zone"] else ("p1-row" if "Очередь 1" in c["stage"] else "")}">'
        f"<td><strong>{html.escape(c['cid'])}</strong></td>"
        f"<td>{html.escape(c['stage'])}</td>"
        f"<td>{html.escape(c['panel'])}</td>"
        f"<td>{html.escape(c['zone'])}</td>"
        f"<td>{html.escape(c['name'])}</td>"
        f"<td>{html.escape(c['phase'])}</td>"
        f"<td>{c['power_w']}</td>"
        f"<td>{c['current_a']}</td>"
        f"<td>{html.escape(c['breaker'])}</td>"
        f"<td>{html.escape(c['rcd'])}</td>"
        f"<td>{html.escape(c['cable'])} ({c['length_m']}м)</td>"
        f"</tr>"
        for c in summary["circuits"]
    )
    ph_eh = summary["eh_phase_design_w"]
    ph_full = summary["phase_design_w"]
    pt = summary["panel_totals"]
    p2_t = pt["ВРУ + ЩР-2 (EH, строит.)"]
    p1_t = pt["ЩР-1 (Новый дом NH)"]
    p3_t = pt["ЩР-3 (Сауна/Бассейн SB)"]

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
  tr.p1-row {{ background: #f0fdf4; }}
  tr.red-row {{ background: #fef2f2; }}
  .kpi {{ display: flex; flex-wrap: wrap; gap: 10px; margin: 6px 0; }}
  .kpi div {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px; padding: 5px 8px; }}
</style>
</head>
<body>
  <h1>ПРИНЦИПИАЛЬНАЯ СХЕМА, КАБЕЛЬНЫЙ ЖУРНАЛ И СТЫКОВКА СМЕЖНИКОВ ({PKG_VERSION})</h1>
  <div class="kpi">
    <div><strong>Draw.io:</strong> <code>PKG_01_Single_Line.drawio</code></div>
    <div><strong>Очередь 1 (EH):</strong> L1={ph_eh["L1"]} / L2={ph_eh["L2"]} / L3={ph_eh["L3"]} Вт (перекос {summary["eh_unbalance_pct"]}%)</div>
    <div><strong>Очередь 1+2 (Полная):</strong> L1={ph_full["L1"]} / L2={ph_full["L2"]} / L3={ph_full["L3"]} Вт (перекос {summary["phase_unbalance_pct"]}%)</div>
  </div>

  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 175" style="width:100%;height:40mm;border:1px solid #cbd5e1;background:#ffffff;">
    <rect x="405" y="10" width="290" height="44" rx="6" fill="#0f172a"/>
    <text x="550" y="29" text-anchor="middle" fill="#fff" font-size="10.5" font-weight="bold" font-family="DejaVu Sans">ВРУ-Участок (пом. 5 EH, стена С6)</text>
    <text x="550" y="45" text-anchor="middle" fill="#cbd5e1" font-size="8.8" font-family="DejaVu Sans">Рубильник 63А + C40A 4P + УЗИП I+II + 3×РН | R<=4 Ом</text>

    <rect x="815" y="12" width="250" height="40" rx="6" fill="#fef2f2" stroke="#dc2626" stroke-width="2"/>
    <text x="940" y="29" text-anchor="middle" fill="#991b1b" font-size="9.5" font-weight="bold" font-family="DejaVu Sans">Оч.2: СЭС 3 кВт (кровля NH)</text>
    <text x="940" y="43" text-anchor="middle" fill="#991b1b" font-size="8.3" font-family="DejaVu Sans">C16A 2P двунапр. [RED ZONE]</text>
    <line x1="695" y1="32" x2="815" y2="32" stroke="#dc2626" stroke-width="2" stroke-dasharray="5,4"/>

    <line x1="550" y1="54" x2="550" y2="80" stroke="#0f172a" stroke-width="2"/>
    <line x1="175" y1="80" x2="925" y2="80" stroke="#0f172a" stroke-width="2"/>
    <line x1="175" y1="80" x2="175" y2="104" stroke="#059669" stroke-width="2.5"/>
    <line x1="550" y1="80" x2="550" y2="104" stroke="#1d4ed8" stroke-width="2" stroke-dasharray="5,4"/>
    <line x1="925" y1="80" x2="925" y2="104" stroke="#1d4ed8" stroke-width="2" stroke-dasharray="5,4"/>

    <rect x="30" y="104" width="290" height="58" rx="6" fill="#ecfdf5" stroke="#059669" stroke-width="2"/>
    <text x="175" y="121" text-anchor="middle" fill="#065f46" font-size="10" font-weight="bold" font-family="DejaVu Sans">ОЧЕРЕДЬ 1: ВРУ + ЩР-2 EH ({p2_t["circuits"]} лин.)</text>
    <text x="175" y="137" text-anchor="middle" fill="#065f46" font-size="8.6" font-family="DejaVu Sans">Р уст={p2_t["installed_kw"]} кВт | Р расч={p2_t["design_kw"]} кВт | пом. 1–8</text>
    <text x="175" y="152" text-anchor="middle" fill="#991b1b" font-size="8.2" font-family="DejaVu Sans">Котёл 28кВт + САКЗ (ИБП), Кухня, УЗО 10мА</text>

    <rect x="405" y="104" width="290" height="58" rx="6" fill="#eff6ff" stroke="#1d4ed8" stroke-width="2"/>
    <text x="550" y="121" text-anchor="middle" fill="#1e3a8a" font-size="10" font-weight="bold" font-family="DejaVu Sans">ОЧЕРЕДЬ 2: ЩР-1 NH ({p1_t["circuits"]} лин., ПЛАН)</text>
    <text x="550" y="137" text-anchor="middle" fill="#1e3a8a" font-size="8.6" font-family="DejaVu Sans">C32A 4P (резерв) | ПНД Ø50 -> 5×6 (22м)</text>
    <text x="550" y="152" text-anchor="middle" fill="#334155" font-size="8.2" font-family="DejaVu Sans">Р расч={p1_t["design_kw"]} кВт · ТН 3Ф, индукция, СЭС</text>

    <rect x="780" y="104" width="290" height="58" rx="6" fill="#eff6ff" stroke="#1d4ed8" stroke-width="2"/>
    <text x="925" y="121" text-anchor="middle" fill="#1e3a8a" font-size="10" font-weight="bold" font-family="DejaVu Sans">ОЧЕРЕДЬ 2: ЩР-3 SB ({p3_t["circuits"]} лин., ПЛАН)</text>
    <text x="925" y="137" text-anchor="middle" fill="#1e3a8a" font-size="8.6" font-family="DejaVu Sans">C32A 4P (резерв) | ПНД Ø50 -> 5×6 (28м)</text>
    <text x="925" y="152" text-anchor="middle" fill="#0369a1" font-size="8.2" font-family="DejaVu Sans">Р расч={p3_t["design_kw"]} кВт · Каменка 7.5кВт, Бассейн</text>
  </svg>

  <h2>Кабельный журнал и защита линий (Очередь 1 выделена зелёным)</h2>
  <table>
    <thead>
      <tr><th>№</th><th>Очередь</th><th>Щит</th><th>Помещение (EH / Оч.2)</th><th>Потребитель</th><th>Фаза</th><th>Р, Вт</th><th>I, А</th><th>Автомат</th><th>УЗО / Диф</th><th>Кабель и длина</th></tr>
    </thead>
    <tbody>{rows_html}</tbody>
  </table>

  <h2>Таблица стыковки со смежными разделами (D01–D05 и PKG_04_General_Works)</h2>
  <table>
    <thead><tr><th>Смежный домен</th><th>Точка стыковки</th><th>Требование до начала монтажа</th></tr></thead>
    <tbody>
      <tr><td><strong>D01 (Обмер EH / PKG_04)</strong></td><td>Стена С6 в пом. 5, проёмы О8/О9 Кухни (пом. 8), гильзы ПНД</td><td>Провести контрольный обмер по листам PKG_04 и заложить 2 гильзы ПНД Ø50 до отмостки</td></tr>
      <tr><td><strong>D03 (ОВ / ВК / Газ)</strong></td><td>Котельная пом. 6 (котёл 28 кВт + САКЗ), ТН 3Ф в NH, насосы бассейна</td><td>Разместить ИБП/САКЗ вне зоны конденсата, увязать клемму котла и клапана газа</td></tr>
      <tr><td><strong>D04 (Мебель / Кухня)</strong></td><td>Кухня EH (пом. 8: 2440×5379 мм (LiDAR)), шкафы в пом. 1 и пом. 3</td><td>Уточнить высоты розеток столешницы (линия 2.05) после сверки подоконников О8/О9</td></tr>
      <tr><td><strong>D05 (Двор / Ландшафт)</strong></td><td>Веранда 27.3 м² (линия 2.08), привод ворот 2.8 м, барбекю 7.3×3.4 м</td><td>Траншея 700 мм с сигнальной лентой до укладки брусчатки и бетонирования въезда</td></tr>
    </tbody>
  </table>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def main() -> None:
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    WIP_D02.mkdir(parents=True, exist_ok=True)
    DELIV_PKG01.mkdir(parents=True, exist_ok=True)

    meta_file = DELIV_PKG01 / "package_meta.json"
    saved_meta = meta_file.read_bytes() if meta_file.is_file() else None

    archive_existing_files(DELIV_PKG01, ARCHIVE_PKG01)

    if saved_meta is not None:
        meta_file.write_bytes(saved_meta)

    wip_bom = WIP_D02 / "04_BOM_Spec.xlsx"
    shutil.copy2(wip_bom, DELIV_PKG01 / "04_BOM_Spec.xlsx")

    drawio_path = WIP_D02 / "PKG_01_Single_Line.drawio"
    generate_drawio_xml(summary, drawio_path)

    build_tz_and_rfq_pdf(summary, DELIV_PKG01 / "01_TZ_and_RFQ.pdf")
    build_drawings_pdf(summary, DELIV_PKG01 / "02_Drawings.pdf")
    build_schematics_bindings_pdf(summary, DELIV_PKG01 / "03_Schematics_Bindings.pdf")
    print("[PKG_01 ARTIFACTS OK]", drawio_path.name, "-> 3 PDFs + XLSX ready for stamping")


if __name__ == "__main__":
    main()
