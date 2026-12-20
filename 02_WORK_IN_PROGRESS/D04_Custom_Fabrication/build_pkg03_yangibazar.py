"""Generate PKG_03_Fabrication v1.0 deliverables for Yangibazar (KRK-001).

Generates:
  1. 02_WORK_IN_PROGRESS/D04_Custom_Fabrication/PKG_03_Kitchen_Interfaces.drawio
  2. 03_DELIVERABLES/PKG_03_Fabrication/01_TZ_and_RFQ.pdf (A4 portrait, 3-lot RFQ)
  3. 03_DELIVERABLES/PKG_03_Fabrication/02_Drawings.pdf (A3 landscape: plan 1:50 + KH-1 elevation + 4 views)
  4. 03_DELIVERABLES/PKG_03_Fabrication/03_Schematics_Bindings.pdf (A4 landscape: openings + CAD passport)
  5. Copies 04_BOM_Spec.xlsx into 03_DELIVERABLES/PKG_03_Fabrication/
"""

from __future__ import annotations

import base64
import html
import json
import shutil
import subprocess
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

WIP_D04 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D04_Custom_Fabrication"
WIP_D02 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation"
DELIV_PKG03 = REPO_ROOT / "03_DELIVERABLES" / "PKG_03_Fabrication"
ARCHIVE_PKG03 = REPO_ROOT / "99_ARCHIVE" / "PKG_03_Fabrication"
PKG_VERSION = read_draft_version(DELIV_PKG03, "v1.0")
SUMMARY_PATH = WIP_D04 / "fabrication_summary.json"
CAD_VER_PATH = WIP_D04 / "cad" / "cad_verification.json"
SECTION_PATH = WIP_D02 / "eh_section_1200.json"


def _png_data_uri(path: Path) -> str:
    if not path.is_file():
        return ""
    raw = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{raw}"


def generate_interfaces_drawio(summary: dict[str, Any], out_path: Path) -> None:
    """Create Draw.io XML showing D04 fabrication bindings to D01, D02, and D03."""
    mxfile = ET.Element("mxfile", host="app.diagrams.net", type="device")
    diagram = ET.SubElement(
        mxfile, "diagram", id="pkg03-interfaces", name="Стыки D04 Кухня и Проёмы (KRK-001)"
    )
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        dx="1280",
        dy="720",
        grid="1",
        gridSize="10",
        guides="1",
        tooltips="1",
        connect="1",
        arrows="1",
        fold="1",
        page="1",
        pageScale="1",
        pageWidth="1169",
        pageHeight="827",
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

    def add_edge(cid: str, src: str, dst: str, label: str, color: str = "#0f172a") -> None:
        style = (
            f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeColor={color};"
            "strokeWidth=2;fontSize=10;"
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

    dark = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#0f172a;fontColor=#ffffff;"
        "strokeColor=#0f172a;fontStyle=1;fontSize=11;"
    )
    blue = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#eff6ff;fontColor=#1e3a8a;"
        "strokeColor=#1d4ed8;strokeWidth=2;fontSize=10;"
    )
    amber = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#fffbeb;fontColor=#92400e;"
        "strokeColor=#d97706;strokeWidth=2;fontSize=10;"
    )
    red = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#fef2f2;fontColor=#991b1b;"
        "strokeColor=#dc2626;strokeWidth=2;fontSize=10;"
    )
    green = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#f0fdf4;fontColor=#166534;"
        "strokeColor=#16a34a;strokeWidth=2;fontSize=10;"
    )

    add_box(
        "d04",
        f"D04 · PKG_03_Fabrication\nКухня КХ-1 ({summary['kitchen_length_mm']}×600×2220)\n"
        f"Окна {summary['window_marks']} ({summary['windows_area_m2']} м²) · Кожух КМ-1",
        380,
        240,
        360,
        100,
        dark,
    )
    add_box(
        "d01",
        "D01 · Архитектура (eh_table.csv)\nПом. 8 (2440×5379 мм (LiDAR)), проёмы О8/О9\n"
        "Poka-Yoke: статус → «замер»",
        60,
        90,
        270,
        85,
        amber,
    )
    add_box(
        "d02",
        "D02 · Электрика (PKG_01)\nЛиния 2.03 (варка/духовка)\nЛиния 2.04 (розетки H=1100)\n"
        "Линия 2.05 (ПММ / холодильник)",
        790,
        90,
        270,
        95,
        blue,
    )
    add_box(
        "d03",
        "D03 · ОВ / ВК (PKG_02)\nОтступ ТП-9: 600 мм под КХ-1\nВК-11 (мойка), ВК-12 (ПММ)\n"
        "ШК-1 закрывается кожухом КМ-1",
        60,
        400,
        270,
        95,
        green,
    )
    add_box(
        "red",
        "Котельная пом. 6 [RED ZONE]\nДверь Д3 (900×2100 мм)\n"
        "Решётка притока ≥250 см²\nСогласование газовой службы",
        790,
        400,
        270,
        95,
        red,
    )
    add_edge("e1", "d01", "d04", "Геометрия / замер", "#d97706")
    add_edge("e2", "d02", "d04", "Силовые выводы", "#1d4ed8")
    add_edge("e3", "d03", "d04", "Вода / К1 / ТП-9", "#16a34a")
    add_edge("e4", "d04", "red", "Спецификация Д3", "#dc2626")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(mxfile).write(out_path, encoding="utf-8", xml_declaration=True)


def _render_plan_svg(section: dict[str, Any], summary: dict[str, Any]) -> str:
    """Render world-coordinate 1:50 SVG plan of EH highlighting openings and D04 items."""
    bx0, by0, bx1, by1 = [float(v) for v in section["bounds_mm"]]
    # Invert Y so +Y (Veranda / North) is at top
    pad_x, pad_top, pad_bot = 1500.0, 3400.0, 1700.0
    vx = bx0 - pad_x
    vy = -(by1 + pad_top)
    vw = (bx1 - bx0) + pad_x * 2
    vh = (by1 - by0) + pad_top + pad_bot

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vx:.1f} {vy:.1f} {vw:.1f} {vh:.1f}" '
        'width="100%" height="100%" style="background:#ffffff;display:block;">'
    ]

    # Veranda rectangle along +Y edge (13314..26314 x 10300..12400)
    parts.append(
        f'<rect x="{bx0:.1f}" y="{-(by1 + 2600):.1f}" width="{bx1 - bx0:.1f}" height="2600" '
        'fill="#f0f9ff" stroke="#0284c7" stroke-width="50" stroke-dasharray="180,100"/>'
    )
    parts.append(
        f'<text x="{(bx0 + bx1) / 2:.1f}" y="{-(by1 + 1450):.1f}" '
        'font-family="DejaVu Sans,sans-serif" font-size="330" font-weight="700" '
        'fill="#0369a1" text-anchor="middle">Веранда 27.3 м² · ВГ-1 (раздвижное остекление)</text>'
    )
    parts.append(
        f'<text x="{(bx0 + bx1) / 2:.1f}" y="{-(by1 + 980):.1f}" '
        'font-family="DejaVu Sans,sans-serif" font-size="220" fill="#0c4a6e" '
        f'text-anchor="middle">[ASSUMPTION: обмер проёмов · {summary["veranda_glazing_m2"]} м²]</text>'
    )

    # Rooms subtle fills
    room_fills = {
        1: "#fafafa",
        2: "#ecfeff",
        3: "#fafafa",
        4: "#f5f5f4",
        5: "#fafaf9",
        6: "#fef2f2",
        7: "#f0fdfa",
        8: "#fffbeb",
    }
    for r in section["rooms"]:
        rx0, ry0, rx1, ry1 = [float(v) for v in r["bounds"]]
        fill = room_fills.get(int(r["num"]), "#fafafa")
        parts.append(
            f'<rect x="{rx0:.1f}" y="{-ry1:.1f}" width="{rx1 - rx0:.1f}" '
            f'height="{ry1 - ry0:.1f}" fill="{fill}"/>'
        )

    # Walls from IFC slice
    for wp in section["wall_polys"]:
        pts = " ".join(f"{p[0]:.1f},{-p[1]:.1f}" for p in wp["ext"])
        parts.append(f'<polygon points="{pts}" fill="#cbd5e1" stroke="#0f172a" stroke-width="35"/>')

    # Kitchen KH-1 footprint along west wall of пом. 8 (x=23285.5, width=600, length=kitchen_L)
    k_len = float(summary["kitchen_length_mm"])
    ky_top = 9600.0
    ky_bot = ky_top - k_len
    parts.append(
        f'<rect x="23285.5" y="{-ky_top:.1f}" width="600" height="{k_len:.1f}" '
        'fill="#fde68a" stroke="#b45309" stroke-width="45"/>'
    )
    parts.append(
        f'<text x="23585" y="{-(ky_bot + k_len / 2):.1f}" font-family="DejaVu Sans,sans-serif" '
        'font-size="220" font-weight="700" fill="#78350f" text-anchor="middle" '
        f'transform="rotate(-90 23585 {-(ky_bot + k_len / 2):.1f})">'
        f"КХ-1 ({int(k_len)}×600)</text>"
    )

    # Vanity MV-1 in пом. 2 (west-south area)
    parts.append(
        '<rect x="13760" y="-6480" width="920" height="480" '
        'fill="#bae6fd" stroke="#0369a1" stroke-width="35"/>'
    )
    parts.append(
        '<text x="14220" y="-6170" font-family="DejaVu Sans,sans-serif" font-size="185" '
        'font-weight="700" fill="#0c4a6e" text-anchor="middle">МВ-1</text>'
    )

    # Steel shroud KM-1 over ШК-1 in пом. 7 (south wall)
    parts.append(
        '<rect x="23740" y="-3040" width="1100" height="260" '
        'fill="#334155" stroke="#0f172a" stroke-width="30"/>'
    )
    parts.append(
        '<text x="24290" y="-2865" font-family="DejaVu Sans,sans-serif" font-size="135" '
        'font-weight="700" fill="#f8fafc" text-anchor="middle">КМ-1 (ШК-1)</text>'
    )

    # Color-code openings by status / Red Zone
    op_map = {o["element_name"]: o for o in summary["openings"] if o["element_name"]}
    for op in section["openings"]:
        ox0, oy0, ox1, oy1 = [float(v) for v in op["bbox"]]
        meta = op_map.get(op["name"], {})
        mark = meta.get("mark", "")
        st = meta.get("status", "sketchup")
        if mark == "Д3":
            col, bg = "#dc2626", "#fecaca"
        elif st == "замер":
            col, bg = "#15803d", "#bbf7d0"
        else:
            col, bg = "#d97706", "#fef3c7"

        w = max(ox1 - ox0, 120.0)
        h = max(oy1 - oy0, 120.0)
        cx = (ox0 + ox1) / 2.0
        cy = (oy0 + oy1) / 2.0
        parts.append(
            f'<rect x="{cx - w / 2:.1f}" y="{-(cy + h / 2):.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'fill="{bg}" stroke="{col}" stroke-width="45"/>'
        )
        # Offset label slightly outside exterior walls
        lx, ly = cx, -cy
        if abs(cy - 210) < 250:
            ly = 380
        elif abs(cy - 10090) < 250:
            ly = -10580
        elif abs(cx - 13524) < 250:
            lx = 12860
        elif abs(cx - 26104) < 250:
            lx = 26780
        parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" font-family="DejaVu Sans,sans-serif" '
            f'font-size="240" font-weight="700" fill="{col}" text-anchor="middle" '
            f'dominant-baseline="middle">{html.escape(mark)}</text>'
        )

    # Concise non-overlapping room labels
    labels = [
        (1, 15950, -2490, "пом. 1 · Детская", "18.39 м²", 280, 210),
        (2, 15250, -5400, "пом. 2 · Ванная", "5.38 м² · МВ-1", 220, 175),
        (3, 15950, -8260, "пом. 3 · Спальня", "14.37 м²", 270, 210),
        (4, 17480, -5600, "пом. 4", "2.50 м²", 190, 160),
        (5, 20725, -5150, "пом. 5 · Гостиная-столовая", "40.49 м²", 285, 215),
        (6, 24590, -1430, "пом. 6 · Котельная", "5.41 м² · Д3 [RED]", 205, 165),
        (7, 24590, -3720, "пом. 7 · Душевая", "4.54 м²", 205, 165),
        (8, 24960, -7220, "пом. 8 · Кухня", "13.89 м²", 220, 175),
    ]
    for _num, lx, ly, title, sub, fs1, fs2 in labels:
        parts.append(
            f'<text x="{lx}" y="{ly - 110}" font-family="DejaVu Sans,sans-serif" '
            f'font-size="{fs1}" font-weight="700" fill="#0f172a" text-anchor="middle">'
            f"{html.escape(title)}</text>"
        )
        parts.append(
            f'<text x="{lx}" y="{ly + 165}" font-family="DejaVu Sans,sans-serif" '
            f'font-size="{fs2}" fill="#475569" text-anchor="middle">{html.escape(sub)}</text>'
        )

    # Outer dimension chains
    parts.append(
        f'<line x1="{bx0:.1f}" y1="900" x2="{bx1:.1f}" y2="900" stroke="#0f172a" stroke-width="32"/>'
        f'<text x="{(bx0 + bx1) / 2:.1f}" y="1280" font-family="DejaVu Sans,sans-serif" '
        'font-size="290" font-weight="700" fill="#0f172a" text-anchor="middle">13 000 мм</text>'
    )
    parts.append(
        f'<line x1="{bx1 + 1050:.1f}" y1="{-by0:.1f}" x2="{bx1 + 1050:.1f}" y2="{-by1:.1f}" '
        'stroke="#0f172a" stroke-width="32"/>'
        f'<text x="{bx1 + 1350:.1f}" y="{-(by0 + by1) / 2:.1f}" '
        'font-family="DejaVu Sans,sans-serif" font-size="290" font-weight="700" '
        f'fill="#0f172a" text-anchor="middle" transform="rotate(-90 {bx1 + 1350:.1f} {-(by0 + by1) / 2:.1f})">'
        "10 300 мм</text>"
    )

    parts.append("</svg>")
    return "\n".join(parts)


def _render_kitchen_elevation_svg(summary: dict[str, Any]) -> str:
    """Render vector front elevation of Kitchen KH-1 along Wall_06 in пом. 8."""
    k_len = int(summary["kitchen_length_mm"])
    top_h = int(summary["countertop_height_mm"])
    o8_sill = int(summary["o8_sill_mm"])
    cargo_w = max(200, k_len - 3200)
    run_len = k_len - 600
    upper_y = top_h + 500
    upper_h = 820
    ceiling_h = 2700

    # Coordinate transform: Y inverted (floor = 0 at y=0, ceiling = -2700)
    vw = k_len + 1000
    vh = ceiling_h + 750
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-420 {-ceiling_h - 320} {vw} {vh}" '
        'width="100%" height="360px" style="background:#ffffff;display:block;">'
    ]
    # Floor & Ceiling lines
    parts.append(
        f'<line x1="-180" y1="0" x2="{k_len + 260}" y2="0" stroke="#0f172a" stroke-width="18"/>'
        f'<line x1="-180" y1="{-ceiling_h}" x2="{k_len + 260}" y2="{-ceiling_h}" '
        'stroke="#94a3b8" stroke-width="10" stroke-dasharray="70,40"/>'
        f'<text x="{k_len + 270}" y="{-ceiling_h + 30}" font-family="DejaVu Sans,sans-serif" '
        'font-size="85" fill="#475569">Потолок 2700</text>'
    )
    # Reference O8 sill dashed line across elevation
    parts.append(
        f'<line x1="600" y1="{-o8_sill}" x2="{k_len + 260}" y2="{-o8_sill}" '
        'stroke="#d97706" stroke-width="8" stroke-dasharray="50,35"/>'
        f'<text x="{k_len + 270}" y="{-o8_sill + 30}" font-family="DejaVu Sans,sans-serif" '
        f'font-size="82" font-weight="700" fill="#b45309">Низ О8: {o8_sill}</text>'
    )

    # Plinth 100 mm
    parts.append(
        f'<rect x="0" y="-100" width="{k_len}" height="100" fill="#334155" stroke="#0f172a" stroke-width="6"/>'
    )
    # Tall column 600 x 2220
    parts.append(
        '<rect x="0" y="-2220" width="600" height="2220" fill="#e2e8f0" stroke="#0f172a" stroke-width="10"/>'
        '<text x="300" y="-1140" font-family="DejaVu Sans,sans-serif" font-size="88" font-weight="700" '
        'fill="#0f172a" text-anchor="middle">Пенал</text>'
        '<text x="300" y="-1020" font-family="DejaVu Sans,sans-serif" font-size="72" '
        'fill="#334155" text-anchor="middle">600</text>'
    )

    # Lower cabinets
    modules = [
        (600, 800, "Мойка", "ВК-11", "#dbeafe"),
        (1400, 600, "ПММ", "ВК-12", "#e0f2fe"),
        (2000, 600, "Ящики", "Blum", "#f1f5f9"),
        (2600, 600, "Духовка", "2.03", "#fef3c7"),
        (3200, cargo_w, "Добор", f"{cargo_w}", "#f8fafc"),
    ]
    for mx, mw, label, sub, fill in modules:
        parts.append(
            f'<rect x="{mx}" y="{-(top_h - 38)}" width="{mw}" height="{top_h - 138}" '
            f'fill="{fill}" stroke="#0f172a" stroke-width="8"/>'
            f'<text x="{mx + mw / 2:.1f}" y="{-top_h / 2 - 20:.1f}" '
            'font-family="DejaVu Sans,sans-serif" font-size="78" font-weight="700" '
            f'fill="#0f172a" text-anchor="middle">{html.escape(label)}</text>'
            f'<text x="{mx + mw / 2:.1f}" y="{-top_h / 2 + 85:.1f}" '
            'font-family="DejaVu Sans,sans-serif" font-size="68" fill="#475569" '
            f'text-anchor="middle">{html.escape(sub)}</text>'
        )

    # Countertop 38 mm
    parts.append(
        f'<rect x="600" y="{-top_h}" width="{run_len}" height="38" '
        'fill="#0f172a" stroke="#0f172a" stroke-width="4"/>'
    )

    # Apron sockets H=1100 mm
    for sx in (1550, 2250, 2380):
        if sx < k_len - 100:
            parts.append(
                f'<circle cx="{sx}" cy="-1100" r="34" fill="#ffffff" stroke="#1d4ed8" stroke-width="8"/>'
                f'<text x="{sx}" y="-1165" font-family="DejaVu Sans,sans-serif" font-size="58" '
                'fill="#1d4ed8" text-anchor="middle">2.04</text>'
            )

    # Upper wall cabinets
    parts.append(
        f'<rect x="600" y="{-(upper_y + upper_h)}" width="{run_len}" height="{upper_h}" '
        'fill="#f1f5f9" stroke="#0f172a" stroke-width="10"/>'
        f'<text x="{600 + run_len / 2:.1f}" y="{-(upper_y + upper_h / 2):.1f}" '
        'font-family="DejaVu Sans,sans-serif" font-size="88" font-weight="700" '
        f'fill="#0f172a" text-anchor="middle">Верхние шкафы ({run_len}×340×{upper_h})</text>'
    )
    # Hood outlet H=2050 above hob
    parts.append(
        '<circle cx="2900" cy="-2050" r="45" fill="#fee2e2" stroke="#dc2626" stroke-width="8"/>'
        '<text x="2900" y="-2280" font-family="DejaVu Sans,sans-serif" font-size="68" '
        'font-weight="700" fill="#dc2626" text-anchor="middle">Вытяжка H=2050</text>'
    )

    # Bottom width dimension line
    parts.append(
        f'<line x1="0" y1="150" x2="{k_len}" y2="150" stroke="#0f172a" stroke-width="10"/>'
        f'<text x="{k_len / 2:.1f}" y="275" font-family="DejaVu Sans,sans-serif" '
        f'font-size="95" font-weight="700" fill="#0f172a" text-anchor="middle">L = {k_len} мм</text>'
    )
    # Left height dimension line
    parts.append(
        '<line x1="-150" y1="0" x2="-150" y2="-2220" stroke="#0f172a" stroke-width="10"/>'
        '<text x="-230" y="-1110" font-family="DejaVu Sans,sans-serif" font-size="85" '
        'font-weight="700" fill="#0f172a" text-anchor="middle" transform="rotate(-90 -230 -1110)">'
        "2220 мм</text>"
    )
    parts.append("</svg>")
    return "\n".join(parts)


def build_tz_pdf(summary: dict[str, Any], cad_ver: dict[str, Any], out_path: Path) -> None:
    o8_note = (
        f'<div class="warn">{html.escape(summary["o8_warning"])}</div>'
        if summary["o8_warning"]
        else ""
    )
    html_doc = f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8"/>
<style>
  @page {{ size: A4 portrait; margin: 14mm 14mm 28mm 14mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 9pt; color: #0f172a; line-height: 1.38; }}
  h1 {{ font-size: 13.5pt; margin: 0 0 3px; }}
  h2 {{ font-size: 10pt; margin: 10px 0 4px; border-bottom: 1.5px solid #0f172a; padding-bottom: 2px; }}
  .sub {{ font-size: 8pt; color: #475569; margin-bottom: 8px; }}
  .box {{ border: 1px solid #cbd5e1; border-radius: 5px; padding: 7px 9px; background: #f8fafc; margin-bottom: 7px; }}
  .red {{ border-left: 4px solid #dc2626; background: #fef2f2; color: #7f1d1d; padding: 6px 9px; margin: 6px 0; font-size: 8.3pt; }}
  .warn {{ border-left: 4px solid #d97706; background: #fffbeb; color: #78350f; padding: 6px 9px; margin: 6px 0; font-size: 8.3pt; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 4px; font-size: 8.2pt; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 4px 6px; vertical-align: top; }}
  th {{ background: #0f172a; color: #ffffff; text-align: left; }}
  .r {{ text-align: right; }}
</style></head><body>
  <h1>ТЗ И ЗАПРОС КОММЕРЧЕСКОГО ПРЕДЛОЖЕНИЯ (RFQ) · PKG_03_Fabrication</h1>
  <div class="sub">Объект: {html.escape(summary["object_name"])} · Очередь 1: Старый дом EH · Версия {PKG_VERSION} · Единицы: мм / м² / USD</div>

  <div class="box">
    <strong>Правило допуска в цех (Poka-Yoke):</strong> запрещено запускать раскрой, гибку и изготовление окон/дверей до перевода проёмов в <code>eh_table.csv</code> в статус <strong>«замер»</strong>. Текущий статус: измерено <strong>{summary["openings_measured"]}</strong> из <strong>{summary["openings_total"]}</strong> (требуют обмера: <strong>{summary["openings_assumption"]}</strong> [ASSUMPTION]).
  </div>
  {o8_note}
  <div class="red">
    <strong>[RED ZONE — Котельная пом. 6]:</strong> наружная дверь <strong>Д3 (900×2100 мм)</strong> обязана иметь нижнюю вентиляционную решётку притока воздуха для горения (свободное сечение ≥250 см² / 0.025 м²) и доводчик. Требуется подтверждение службы газоснабжения.
  </div>

  <h2>1. Состав запроса КП (3 независимых лота)</h2>
  <table>
    <thead><tr><th>Лот</th><th>Состав поставки и работ</th><th>Исходные файлы</th><th class="r">Оценка, USD</th></tr></thead>
    <tbody>
      <tr>
        <td><strong>Лот А</strong></td>
        <td>Окна {summary["window_marks"]} ({summary["windows_area_m2"]} м², алюминий RAL 7024 с терморазрывом, 2-кам. Low-E), входные двери Д1+Д2 ({summary["ext_glass_doors_area_m2"]} м²), межкомнатные Д4–Д7 (4 шт.), раздвижное остекление веранды ВГ-1 ({summary["veranda_glazing_m2"]} м² [ASSUMPTION]), подоконники/отливы.</td>
        <td><code>02_Drawings.pdf</code><br/><code>04_BOM_Spec.xlsx</code></td>
        <td class="r">по RFQ</td>
      </tr>
      <tr>
        <td><strong>Лот Б</strong></td>
        <td>Кухонный гарнитур <strong>КХ-1</strong> ({summary["kitchen_length_mm"]}×600×2220 мм, МДФ эмаль / Egger E1, Blum), столешница кварц/HPL ({summary["countertop_length_mm"]}×600×38 мм) с ЧПУ-вырезами под ВК-11 и 2.03; тумба и зеркало <strong>МВ-1</strong> (пом. 2).</td>
        <td><code>KH1_Kitchen_Assembly.step</code><br/><code>KH1_Countertop_Cutouts_1to1.dxf</code></td>
        <td class="r">по RFQ</td>
      </tr>
      <tr>
        <td><strong>Лот В</strong></td>
        <td>Техническая стальная дверь котельной <strong>Д3</strong> [RED ZONE] и защитный стальной кожух коллектора ШК-1 <strong>КМ-1</strong> ({cad_ver["km1_bbox_mm"]["x"]:.0f}×{cad_ver["km1_bbox_mm"]["y"]:.0f}×{cad_ver["km1_bbox_mm"]["z"]:.0f} мм, лист S=2.0 мм, лазер + гиб + RAL 7024).</td>
        <td><code>KM1_Collector_Shroud.step</code><br/><code>KM1_FlatPattern_1to1.dxf</code></td>
        <td class="r">по RFQ</td>
      </tr>
    </tbody>
  </table>

  <h2>2. Допуски изготовления и критерии приёмки</h2>
  <table>
    <thead><tr><th>Параметр / Узел</th><th>Требование / Допуск</th><th>Метод контроля</th></tr></thead>
    <tbody>
      <tr><td>Лазерный раскрой и ЧПУ столешницы (DXF 1:1)</td><td>±1.0 мм по внешнему контуру и вырезам</td><td>Рулетка / штангенциркуль, AutoCAD R2018 ($INSUNITS=4 мм)</td></tr>
      <tr><td>Монтаж окон и дверей ({summary["window_marks"]}; {summary["door_marks"]})</td><td>±2.0 мм по уровню и диагоналям; паро-/гидроленты</td><td>Лазерный нивелир, акт скрытых работ монтажного шва</td></tr>
      <tr><td>Стыки кухни КХ-1 с инженерными сетями</td><td>Отступ ТП-9 = 600 мм; ВК-11 / ВК-12 / линии 2.03–2.05</td><td>Сверка по КД-2 перед навеской и заказом столешницы</td></tr>
    </tbody>
  </table>

  <h2>3. Сводная оценка бюджета пакета (по 04_BOM_Spec.xlsx)</h2>
  <table>
    <thead><tr><th>Контур</th><th class="r">Сумма, USD</th><th>Примечание</th></tr></thead>
    <tbody>
      <tr><td>Очередь 1 (Старый дом EH: Лоты А + Б + В)</td><td class="r"><strong>${summary["bom_phase1_usd"]:,.2f}</strong></td><td>Оценка материалов/изделий без монтажа и НДС</td></tr>
      <tr><td>Очередь 2 (План SB: закладные пластины остекления)</td><td class="r"><strong>${summary["bom_phase2_usd"]:,.2f}</strong></td><td>[ASSUMPTION: резерв под сауну/террасу]</td></tr>
      <tr><td><strong>ИТОГО ПО PKG_03_Fabrication</strong></td><td class="r"><strong>${summary["bom_estimated_usd"]:,.2f}</strong></td><td>Подлежит актуализации по КП поставщиков</td></tr>
    </tbody>
  </table>
</body></html>"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html_doc).write_pdf(str(out_path))


def build_drawings_pdf(
    section: dict[str, Any],
    summary: dict[str, Any],
    cad_ver: dict[str, Any],
    out_path: Path,
) -> None:
    plan_svg = _render_plan_svg(section, summary)
    elev_svg = _render_kitchen_elevation_svg(summary)
    views_dir = WIP_D04 / "cad" / "views"
    img_front = _png_data_uri(views_dir / "front.png")
    img_top = _png_data_uri(views_dir / "top.png")
    img_side = _png_data_uri(views_dir / "side.png")
    img_iso = _png_data_uri(views_dir / "iso.png")

    html_doc = f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8"/>
<style>
  @page {{ size: A3 landscape; margin: 10mm 12mm 28mm 12mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; color: #0f172a; margin: 0; font-size: 8.2pt; }}
  .sheet {{ page-break-after: always; }}
  .sheet:last-child {{ page-break-after: auto; }}
  .hdr {{ display: flex; justify-content: space-between; align-items: baseline; border-bottom: 2px solid #0f172a; padding-bottom: 4px; margin-bottom: 6px; }}
  .hdr h1 {{ font-size: 13pt; margin: 0; }}
  .hdr .meta {{ font-size: 7.8pt; color: #475569; }}
  .frame {{ border: 1.5px solid #0f172a; padding: 6px; background: #fff; }}
  .legend {{ display: flex; gap: 16px; margin-top: 6px; font-size: 7.6pt; color: #334155; flex-wrap: wrap; }}
  .sw {{ display: inline-block; width: 10px; height: 10px; border: 1px solid #0f172a; margin-right: 4px; vertical-align: middle; }}
  .views-grid {{ display: table; width: 100%; border-collapse: separate; border-spacing: 6px; margin-top: 6px; }}
  .views-row {{ display: table-row; }}
  .view-cell {{ display: table-cell; width: 25%; border: 1px solid #cbd5e1; padding: 4px; background: #f8fafc; text-align: center; vertical-align: top; }}
  .view-cell img {{ width: 100%; height: 155px; object-fit: contain; filter: contrast(1.85) brightness(0.95); background: #d4d4d8; }}
  .cap {{ font-size: 7.3pt; font-weight: 700; color: #334155; margin-top: 3px; }}
  .kpis {{ margin-top: 6px; font-size: 7.8pt; border: 1px solid #cbd5e1; padding: 6px 8px; background: #f8fafc; }}
</style></head><body>
  <div class="sheet">
    <div class="hdr">
      <h1>ЛИСТ КД-1 ({PKG_VERSION}): План проёмов {summary["window_marks"]}; {summary["door_marks"]} и размещения изделий КХ-1, МВ-1, КМ-1, ВГ-1 (М 1:50)</h1>
      <div class="meta">PKG_03_Fabrication · KRK-001 · База: 01_BASE_GEOMETRY/dream_home.ifc (+1200 мм)</div>
    </div>
    <div class="frame" style="height: 205mm; overflow: hidden;">
      {plan_svg}
    </div>
    <div class="legend">
      <span><i class="sw" style="background:#bbf7d0;border-color:#15803d;"></i>Замер подтверждён (eh_table: замер)</span>
      <span><i class="sw" style="background:#fef3c7;border-color:#d97706;"></i>Требуется натурный обмер [ASSUMPTION]</span>
      <span><i class="sw" style="background:#fecaca;border-color:#dc2626;"></i>Д3 Котельная [RED ZONE] (решётка ≥250 см²)</span>
      <span><i class="sw" style="background:#fde68a;border-color:#b45309;"></i>КХ-1 Кухня ({summary["kitchen_length_mm"]}×600 мм, отступ ТП-9)</span>
      <span><i class="sw" style="background:#bae6fd;border-color:#0369a1;"></i>МВ-1 Ванная (пом. 2)</span>
      <span><i class="sw" style="background:#334155;"></i>КМ-1 Кожух ШК-1 (S=2.0 мм, DXF 1:1)</span>
    </div>
  </div>

  <div class="sheet">
    <div class="hdr">
      <h1>ЛИСТ КД-2 ({PKG_VERSION}): Развёртка кухни КХ-1 (пом. 8), привязки ОВ/ВК/ЭО и Closed-Loop 3D-виды (FreeCAD/Blender)</h1>
      <div class="meta">KH1_Kitchen_Assembly.step ({cad_ver["kh1_bbox_mm"]["x"]:.0f}×{cad_ver["kh1_bbox_mm"]["y"]:.0f}×{cad_ver["kh1_bbox_mm"]["z"]:.0f} мм) · DXF R2018 1:1</div>
    </div>
    <div class="frame">
      {elev_svg}
    </div>
    <div class="views-grid">
      <div class="views-row">
        <div class="view-cell"><img src="{img_front}"/><div class="cap">Front (фасад КХ-1)</div></div>
        <div class="view-cell"><img src="{img_top}"/><div class="cap">Top (вырезы мойки и варки)</div></div>
        <div class="view-cell"><img src="{img_side}"/><div class="cap">Side (вынос верхних шкафов 340)</div></div>
        <div class="view-cell"><img src="{img_iso}"/><div class="cap">Isometric (сборка B-rep STEP)</div></div>
      </div>
    </div>
    <div class="kpis">
      <strong>Проверка Closed-Loop (FreeCAD 26.3):</strong>
      КХ-1 габарит = <strong>{cad_ver["kh1_bbox_mm"]["x"]:.0f} × {cad_ver["kh1_bbox_mm"]["y"]:.0f} × {cad_ver["kh1_bbox_mm"]["z"]:.0f} мм</strong>
      (объём {cad_ver["kh1_volume_m3"]} м³, помещается в пом. 8: {"OK" if cad_ver["room8_clearance_ok"] else "ПРОВЕРИТЬ!"}) ·
      Кожух КМ-1 = <strong>{cad_ver["km1_bbox_mm"]["x"]:.0f} × {cad_ver["km1_bbox_mm"]["y"]:.0f} × {cad_ver["km1_bbox_mm"]["z"]:.0f} мм</strong>
      (лист S=2.0 мм, объём металла {cad_ver["km1_volume_cm3"]} см³) ·
      ЧПУ DXF 1:1: <code>KM1_FlatPattern_1to1.dxf</code>, <code>KH1_Countertop_Cutouts_1to1.dxf</code> (слои <code>CUT_OUTER</code>, <code>CUT_INNER</code>, <code>BEND_LINES</code>, без рамок и текста).
    </div>
  </div>
</body></html>"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html_doc).write_pdf(str(out_path))


def build_schematics_pdf(summary: dict[str, Any], cad_ver: dict[str, Any], out_path: Path) -> None:
    op_rows = "\n".join(
        f"<tr>"
        f"<td><strong>{html.escape(o['mark'])}</strong></td>"
        f"<td>{html.escape(o['element_name'] or '')}</td>"
        f"<td>{html.escape(o['rooms'])}</td>"
        f"<td>{html.escape(o['fill_kind'])}</td>"
        f"<td class='r'>{o['width_mm']} × {o['height_mm']}</td>"
        f"<td class='r'>{o['sill_mm']}</td>"
        f"<td class='r'>{o['area_m2']:.2f}</td>"
        f"<td>{html.escape(o['status'])}</td>"
        f"<td>{html.escape(o['gate_label'])}</td>"
        f"</tr>"
        for o in summary["openings"]
    )
    mod_rows = "\n".join(
        f"<tr>"
        f"<td><strong>{html.escape(m['code'])}</strong></td>"
        f"<td>{html.escape(m['name'])}</td>"
        f"<td class='r'>{m['width_mm']} × {m['depth_mm']} × {m['height_mm']}</td>"
        f"<td class='r'>{m['qty']}</td>"
        f"<td class='r'>{m['mass_kg']}</td>"
        f"<td>{html.escape(m['binding'])}</td>"
        f"</tr>"
        for m in summary["kitchen_modules"]
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8"/>
<style>
  @page {{ size: A4 landscape; margin: 12mm 12mm 28mm 12mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 7.7pt; color: #0f172a; margin: 0; }}
  .page {{ page-break-after: always; }}
  .page:last-child {{ page-break-after: auto; }}
  h1 {{ font-size: 11.5pt; margin: 0 0 6px; border-bottom: 1.5px solid #0f172a; padding-bottom: 3px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 5px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 3.5px 5px; }}
  th {{ background: #0f172a; color: #fff; text-align: left; font-size: 7.3pt; }}
  .r {{ text-align: right; }}
  .note {{ margin-top: 8px; padding: 6px 8px; border: 1px solid #cbd5e1; background: #f8fafc; font-size: 7.6pt; }}
</style></head><body>
  <div class="page">
    <h1>Спецификация проёмов Старого дома EH ({summary["window_marks"]}; {summary["door_marks"]}) и допуски в производство</h1>
    <table>
      <thead><tr><th>Марка</th><th>Элемент IFC</th><th>Помещения</th><th>Тип</th><th class="r">Ш × В, мм</th><th class="r">Низ, мм</th><th class="r">S, м²</th><th>Статус</th><th>Контроль Poka-Yoke</th></tr></thead>
      <tbody>{op_rows}</tbody>
    </table>
    <div class="note">
      <strong>Итого окон {summary["window_marks"]}:</strong> {summary["windows_area_m2"]} м² · <strong>Входные термодвери Д1+Д2:</strong> {summary["ext_glass_doors_area_m2"]} м² · <strong>Исходник:</strong> <code>02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/scripts/freecad/eh_table.csv</code>.
      Позиции со статусом <code>sketchup</code>/<code>предварительно</code> запрещено отдавать в нарезку до фактического замера (iPhone LiDAR RoomPlan или рулетка).
    </div>
  </div>

  <div class="page">
    <h1>Производственный паспорт CAD/CNC (STEP + DXF 1:1) и модульная ведомость КХ-1 / КМ-1</h1>
    <table>
      <thead><tr><th>Код</th><th>Наименование изделия / модуля</th><th class="r">Ш × Г × В, мм</th><th class="r">Кол-во</th><th class="r">Масса, кг</th><th>Междоменная привязка D01/D02/D03</th></tr></thead>
      <tbody>{mod_rows}</tbody>
    </table>
    <table style="margin-top:9px;">
      <thead><tr><th>Файл изготовления (D04/cad/)</th><th>Формат / Стандарт</th><th>Габарит / Параметры</th><th>Назначение</th></tr></thead>
      <tbody>
        <tr><td><code>KH1_Kitchen_Assembly.step</code></td><td>STEP AP214 (FreeCAD 26.3 B-rep)</td><td>{cad_ver["kh1_bbox_mm"]["x"]:.0f}×{cad_ver["kh1_bbox_mm"]["y"]:.0f}×{cad_ver["kh1_bbox_mm"]["z"]:.0f} мм · {cad_ver["kh1_volume_m3"]} м³</td><td>Мастер-сборка кухни пом. 8 для цеха</td></tr>
        <tr><td><code>KM1_Collector_Shroud.step</code></td><td>STEP AP214 (FreeCAD 26.3 B-rep)</td><td>{cad_ver["km1_bbox_mm"]["x"]:.0f}×{cad_ver["km1_bbox_mm"]["y"]:.0f}×{cad_ver["km1_bbox_mm"]["z"]:.0f} мм · S=2.0 мм</td><td>Кожух ШК-1 для листогибочного участка</td></tr>
        <tr><td><code>KM1_FlatPattern_1to1.dxf</code></td><td>AutoCAD R2018 ($INSUNITS=4 мм, 1:1)</td><td>Развёртка 1040×1000 мм, CUT_OUTER/CUT_INNER/BEND_LINES</td><td>Лазерная резка + гибка (без текста/рамок)</td></tr>
        <tr><td><code>KH1_Countertop_Cutouts_1to1.dxf</code></td><td>AutoCAD R2018 ($INSUNITS=4 мм, 1:1)</td><td>Столешница {summary["countertop_length_mm"]}×600 мм, мойка 720×440, варка 560×490, Ø35</td><td>ЧПУ-раскрой кварц / compact-HPL</td></tr>
      </tbody>
    </table>
    <div class="note">
      <strong>Стыки со смежниками:</strong> схема связей сохранена в <code>02_WORK_IN_PROGRESS/D04_Custom_Fabrication/PKG_03_Kitchen_Interfaces.drawio</code>.
      Отклонение уровня низа окна О8 от столешницы: <strong>{summary["countertop_vs_o8_delta_mm"]} мм</strong> ({html.escape(summary["o8_warning"] or "в норме")}).
    </div>
  </div>
</body></html>"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html_doc).write_pdf(str(out_path))


def main() -> int:
    if not SUMMARY_PATH.is_file():
        subprocess.run(
            [sys.executable, str(WIP_D04 / "calc_fabrication_yangibazar.py")],
            cwd=str(REPO_ROOT),
            check=True,
        )
    if not CAD_VER_PATH.is_file():
        subprocess.run(
            [sys.executable, str(WIP_D04 / "build_cad_pkg03.py")],
            cwd=str(REPO_ROOT),
            check=True,
        )

    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    cad_ver = json.loads(CAD_VER_PATH.read_text(encoding="utf-8"))
    section = json.loads(SECTION_PATH.read_text(encoding="utf-8"))

    generate_interfaces_drawio(summary, WIP_D04 / "PKG_03_Kitchen_Interfaces.drawio")

    # Preserve package_meta.json while archiving previous deliverables
    DELIV_PKG03.mkdir(parents=True, exist_ok=True)
    meta_path = DELIV_PKG03 / "package_meta.json"
    saved_meta = meta_path.read_text(encoding="utf-8") if meta_path.is_file() else None
    archive_existing_files(DELIV_PKG03, ARCHIVE_PKG03)
    if saved_meta is not None:
        meta_path.write_text(saved_meta, encoding="utf-8")

    build_tz_pdf(summary, cad_ver, DELIV_PKG03 / "01_TZ_and_RFQ.pdf")
    build_drawings_pdf(section, summary, cad_ver, DELIV_PKG03 / "02_Drawings.pdf")
    build_schematics_pdf(summary, cad_ver, DELIV_PKG03 / "03_Schematics_Bindings.pdf")
    shutil.copy2(WIP_D04 / "04_BOM_Spec.xlsx", DELIV_PKG03 / "04_BOM_Spec.xlsx")

    print("[PKG_03 ARTIFACTS OK] PDFs + BOM + Draw.io generated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
