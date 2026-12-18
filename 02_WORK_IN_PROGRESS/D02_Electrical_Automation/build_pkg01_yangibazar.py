"""Generate PKG_01_Electrical v1.0 artifacts for Yangibazar (KRK-001).

Generates:
  1. 02_WORK_IN_PROGRESS/D02_Electrical_Automation/PKG_01_Single_Line.drawio
  2. 03_DELIVERABLES/PKG_01_Electrical/01_TZ_and_RFQ.pdf
  3. 03_DELIVERABLES/PKG_01_Electrical/02_Drawings.pdf (vector DXF overlay, A3 landscape)
  4. 03_DELIVERABLES/PKG_01_Electrical/03_Schematics_Bindings.pdf
"""

from __future__ import annotations

import html
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import ezdxf
from weasyprint import HTML

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WIP_D02 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation"
DELIV_PKG01 = REPO_ROOT / "03_DELIVERABLES" / "PKG_01_Electrical"
DXF_PATH = REPO_ROOT / "00_MASTER_CONTEXT" / "inputs_measurements" / "План дома - янгибазар.dxf"
SUMMARY_PATH = WIP_D02 / "electrical_summary.json"


def generate_drawio_xml(summary: dict[str, Any], out_path: Path) -> None:
    """Build a valid Draw.io (.drawio) single-line diagram XML for PKG_01_Electrical."""
    mxfile = ET.Element("mxfile", host="app.diagrams.net", type="device")
    diagram = ET.SubElement(mxfile, "diagram", id="pkg01-sld", name="Однолинейная схема KRK-001")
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
    box_panel = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#eff6ff;fontColor=#1e3a8a;"
        "strokeColor=#1d4ed8;strokeWidth=2;fontStyle=1;fontSize=11;"
    )
    box_red = (
        "rounded=1;whiteSpace=wrap;html=1;fillColor=#fef2f2;fontColor=#991b1b;"
        "strokeColor=#dc2626;strokeWidth=2;fontSize=10;"
    )
    box_circuit = (
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#ffffff;fontColor=#1c1917;"
        "strokeColor=#78716c;align=left;spacingLeft=6;fontSize=10;"
    )

    add_box(
        "res",
        "Ввод РЭС 3Ф 380/220В\nЩУЭ на границе\n[ASSUMPTION: ТУ 15–25 кВт]",
        640,
        30,
        280,
        70,
        box_dark,
    )
    add_box(
        "vru",
        "ВРУ-Участок (Холл Старого дома)\nВвод C40A 4P + УЗИП Тип 1+2 + 3×РН-63А\n"
        "Контур заземления R <= 4 Ом [RED ZONE]",
        580,
        140,
        400,
        85,
        box_dark,
    )
    add_edge("e_res_vru", "res", "vru", "ВБШвнг(А)-LS 5×10 (25 м)")

    add_box(
        "ses",
        "СЭС 3 кВт (7 панелей, Новый дом)\nИнвертор + УЗИП DC/AC [RED ZONE]",
        1120,
        150,
        260,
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

    panels_cfg = [
        (
            "p1",
            "ЩР-1 (Новый дом, 2 эт.)\nТех. помещение 4.3 м²\nР уст=34.0 кВт | Р расч=23.4 кВт",
            60,
            "C32A 4P | ВВГнг-LS 5×6 (18 м)",
        ),
        (
            "p2",
            "ЩР-2 (Старый дом + Котельная)\nХолл (вне газовой котельной)\nР уст=14.2 кВт | Р расч=9.3 кВт",
            580,
            "C25A 4P | ВБШвнг-LS 5×6 (24 м)",
        ),
        (
            "p3",
            "ЩР-3 (Сауна / Бассейн / Двор)\nХозблок 5.9 м²\nР уст=18.3 кВт | Р расч=14.5 кВт",
            1100,
            "C32A 4P | ВБШвнг-LS 5×6 (32 м)",
        ),
    ]

    for pid, title, x_pos, feeder_lbl in panels_cfg:
        add_box(pid, title, x_pos, 290, 440, 80, box_panel)
        add_edge(f"e_vru_{pid}", "vru", pid, feeder_lbl)

    panel_prefix_map = {
        "ЩР-1 (Новый дом)": ("p1", 60),
        "ЩР-2 (Старый дом)": ("p2", 580),
        "ЩР-3 (Сауна/Бассейн)": ("p3", 1100),
    }

    y_counters = {"p1": 400, "p2": 400, "p3": 400}
    for idx, c in enumerate(summary["circuits"]):
        pid, base_x = panel_prefix_map[c["panel"]]
        cy = y_counters[pid]
        y_counters[pid] += 54
        style = box_red if c["red_zone"] else box_circuit
        label = (
            f"{c['cid']} [{c['phase']}] {c['name']} ({c['power_w']} Вт)\n"
            f"{c['breaker']} | {c['rcd']} | {c['cable']} ({c['length_m']} м)"
        )
        cid = f"c_{idx}"
        add_box(cid, label, base_x, cy, 440, 46, style)
        add_edge(f"ec_{idx}", pid, cid, "", "strokeColor=#94a3b8;strokeWidth=1;")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(mxfile)
    ET.indent(tree, space="  ")
    tree.write(out_path, encoding="utf-8", xml_declaration=True)


def build_dxf_overlay_svg() -> str:
    """Convert DXF lines to crisp SVG and overlay KRK-001 electrical panels and trenches."""
    doc = ezdxf.readfile(DXF_PATH)
    msp = doc.modelspace()

    segments: list[tuple[float, float, float, float, str]] = []
    xs: list[float] = []
    ys: list[float] = []

    for ent in msp.query("LINE"):
        s = ent.dxf.start
        e = ent.dxf.end
        layer = ent.dxf.layer
        segments.append((s.x, s.y, e.x, e.y, layer))
        xs.extend([s.x, e.x])
        ys.extend([s.y, e.y])

    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    pad = 1200.0
    vx0 = xmin - pad
    vy0 = -ymax - pad
    vw = (xmax - xmin) + 2 * pad
    vh = (ymax - ymin) + 2 * pad

    # Note: DXF Y goes up, SVG Y goes down -> negate Y coordinates
    line_parts: list[str] = []
    # Keep vector output fast and sharp in WeasyPrint
    for x1, y1, x2, y2, layer in segments:
        if math.hypot(x2 - x1, y2 - y1) < 25.0:
            continue
        stroke = "#475569" if layer == "SECTIONCUTEDGES" else "#94a3b8"
        sw = "26" if layer == "SECTIONCUTEDGES" else "14"
        line_parts.append(
            f'<line x1="{x1:.1f}" y1="{-y1:.1f}" x2="{x2:.1f}" y2="{-y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{sw}" />'
        )

    # Exact DXF coordinates from room labels (negate Y for SVG!)
    pts = {
        "SHUE": (500.0, -22500.0, "ЩУЭ (Ввод РЭС)", "#0f172a"),
        "VRU": (6824.0, -15328.0, "ВРУ + ЩР-2 (Холл)", "#1d4ed8"),
        "BOILER": (15860.0, -20320.0, "Котельная 28кВт [RED]", "#dc2626"),
        "SHR1": (-3579.0, 3052.0, "ЩР-1 (Тех. 4.3м²)", "#1d4ed8"),
        "SOLAR": (-4200.0, -1400.0, "СЭС 3 кВт (крыша)", "#d97706"),
        "SHR3": (16260.0, -3886.0, "ЩР-3 (Хозблок 5.9м²)", "#1d4ed8"),
        "SAUNA": (14965.0, 2525.0, "Каменка 7.5кВт", "#dc2626"),
        "POOL": (9754.0, -250.0, "Бассейн УЗО 10мА", "#0284c7"),
        "BBQ": (10368.0, 4697.0, "Барбекю 7.3×3.4м", "#059669"),
    }

    def sx(x: float) -> float:
        return x

    def sy(y: float) -> float:
        return -y

    trenches = [
        ("SHUE", "VRU", "#dc2626", "ВБШвнг 5×10 (25м)", "220,140"),
        ("VRU", "SHR1", "#2563eb", "ВВГнг/ВБШвнг 5×6 (18м)", ""),
        ("VRU", "SHR3", "#2563eb", "ВБШвнг 5×6 (32м)", "220,140"),
        ("VRU", "BOILER", "#dc2626", "ИБП + САКЗ (12м)", ""),
        ("SHR1", "SOLAR", "#d97706", "СЭС 3кВт -> ВРУ", "160,120"),
        ("SHR3", "SAUNA", "#dc2626", "SiHF 5×2.5", ""),
        ("SHR3", "POOL", "#0284c7", "10мА УЗО", ""),
        ("SHR3", "BBQ", "#059669", "ВБШвнг 3×2.5", "180,120"),
    ]

    trench_svg: list[str] = []
    for k1, k2, color, lbl, dash in trenches:
        x1, y1, _, _ = pts[k1]
        x2, y2, _, _ = pts[k2]
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        trench_svg.append(
            f'<line x1="{sx(x1):.0f}" y1="{sy(y1):.0f}" x2="{sx(x2):.0f}" y2="{sy(y2):.0f}" '
            f'stroke="{color}" stroke-width="110" stroke-linecap="round"{dash_attr} opacity="0.88" />'
        )
        mx = (x1 + x2) / 2.0
        my = -(y1 + y2) / 2.0
        if k1 == "SHR1" and k2 == "SOLAR":
            continue
        lbl_w = max(2900, len(lbl) * 210 + 400)
        trench_svg.append(
            f'<rect x="{mx - lbl_w / 2:.0f}" y="{my - 340:.0f}" width="{lbl_w:.0f}" height="540" '
            'rx="90" fill="#ffffff" fill-opacity="0.94" stroke="#cbd5e1" stroke-width="25" />'
            f'<text x="{mx:.0f}" y="{my + 40:.0f}" text-anchor="middle" '
            f'font-family="DejaVu Sans" font-size="310" font-weight="bold" fill="{color}">'
            f"{html.escape(lbl)}</text>"
        )

    markers_svg: list[str] = []
    for key, (px, py, label, color) in pts.items():
        if not label:
            continue
        is_panel = key in {"SHUE", "VRU", "SHR1", "SHR3"}
        box_w = max(4300, len(label) * 230 + 500)
        if is_panel:
            markers_svg.append(
                f'<rect x="{px - 320:.0f}" y="{-py - 320:.0f}" width="640" height="640" '
                f'rx="80" fill="{color}" stroke="#ffffff" stroke-width="70" />'
            )
        else:
            markers_svg.append(
                f'<circle cx="{px:.0f}" cy="{-py:.0f}" r="260" fill="{color}" '
                'stroke="#ffffff" stroke-width="60" />'
            )
        markers_svg.append(
            f'<rect x="{px - box_w / 2:.0f}" y="{-py - 920:.0f}" width="{box_w:.0f}" '
            'height="520" rx="80" fill="#0f172a" fill-opacity="0.9" />'
            f'<text x="{px:.0f}" y="{-py - 560:.0f}" text-anchor="middle" '
            'font-family="DejaVu Sans" font-size="320" font-weight="bold" fill="#ffffff">'
            f"{html.escape(label)}</text>"
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="{vx0:.1f} {vy0:.1f} {vw:.1f} {vh:.1f}" '
        'style="width:100%;height:195mm;border:1px solid #cbd5e1;background:#ffffff;">'
        + "".join(line_parts)
        + "".join(trench_svg)
        + "".join(markers_svg)
        + "</svg>"
    )


def build_tz_and_rfq_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render 01_TZ_and_RFQ.pdf using WeasyPrint."""
    red_circuits = [c for c in summary["circuits"] if c["red_zone"]]
    red_rows = "".join(
        f"<tr><td>{html.escape(c['cid'])}</td><td>{html.escape(c['panel'])}</td>"
        f"<td>{html.escape(c['name'])}</td><td>{html.escape(c['note'])}</td></tr>"
        for c in red_circuits
    )

    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4 portrait; margin: 16mm 14mm 27mm 14mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 9.5pt; color: #1c1917; line-height: 1.45; }}
  h1 {{ font-size: 16pt; color: #0f172a; margin: 0 0 4px; }}
  h2 {{ font-size: 11.5pt; color: #0f172a; border-bottom: 1.5px solid #cbd5e1; padding-bottom: 3px; margin-top: 14px; }}
  .meta {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 10px; margin-bottom: 12px; font-size: 8.8pt; }}
  .alert {{ background: #fef2f2; border-left: 4px solid #dc2626; padding: 8px 10px; margin: 10px 0; font-size: 8.8pt; }}
  .assump {{ background: #fffbeb; border-left: 4px solid #d97706; padding: 8px 10px; margin: 10px 0; font-size: 8.8pt; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 8.4pt; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 5px 6px; text-align: left; vertical-align: top; }}
  th {{ background: #0f172a; color: #ffffff; font-weight: 700; }}
</style>
</head>
<body>
  <h1>ТЕХНИЧЕСКОЕ ЗАДАНИЕ И ЗАЯВКА НА КП (RFQ)</h1>
  <div class="meta">
    <strong>Пакет:</strong> PKG_01_Electrical — Электроснабжение и автоматика участка<br/>
    <strong>Объект:</strong> {html.escape(summary["object_name"])} · Ташкент, пос. Янгибазар<br/>
    <strong>Заказчик / ГИП:</strong> Нурбек · <strong>PM:</strong> Камилла<br/>
    <strong>Расчётные итоги:</strong> {summary["total_circuits"]} линий ·
    P<sub>уст</sub> = {summary["total_installed_kw"]} кВт ·
    P<sub>расч. участка</sub> = {summary["site_simultaneous_kw"]} кВт ·
    Перекос фаз = {summary["phase_unbalance_pct"]}%
  </div>

  <h2>1. Состав объекта и архитектура электроснабжения</h2>
  <p>Электроснабжение комплекса на участке 30.6 × 30.4 м строится по схеме 3Ф 380/220 В (TN-C-S, разделение PEN во ВРУ):</p>
  <ul>
    <li><strong>ЩУЭ на границе въезда:</strong> коммерческий узел учёта РЭС и вводной кабель ВБШвнг(А)-LS 5×10 мм².</li>
    <li><strong>ВРУ-Участок + ЩР-2 (Холл Старого дома, сухая зона вне газовой котельной):</strong> вводной автомат, УЗИП Тип 1+2, 3-фазные реле напряжения, распределительные фидеры и линии Старого дома + Котельной 28 кВт (через ИБП 1.5 кВА) + Веранды 27.3 м².</li>
    <li><strong>ЩР-1 (Новый дом 2 эт., тех. помещение 4.3 м²):</strong> тепловой насос воздух-вода (3Ф), СЭС 3 кВт (7 панелей на южном скате), кухня (индукция 7.2 кВт + духовка), санузлы и этажи.</li>
    <li><strong>ЩР-3 (Хозблок сауны 5.9 м²):</strong> электрокаменка парной 7.5 кВт (термостойкий кабель SiHF/РКГМ), оборудование и ролета бассейна 3.5×7.0 м (УЗО 10 мА), резерв ТН бассейна, барбекю-павильон 7.3×3.4 м, привод ворот 2.8 м и уличное освещение.</li>
  </ul>

  <div class="assump">
    <strong>Допущения, требующие уточнения ([ASSUMPTION]):</strong>
    1) Принята выделенная мощность РЭС 15 кВт (рекомендуется запрос ТУ до 25 кВт или установка реле приоритета нагрузки на каменку/ТН бассейна).
    2) Модели теплового насоса, инвертора СЭС 3 кВт и оборудования бассейна уточняются по PDF-паспортам в <code>00_MASTER_CONTEXT/equipment_datasheets/</code>.
  </div>

  <div class="alert">
    <strong>КРАСНАЯ ЗОНА (обязательная приёмка лицензированным инженером):</strong>
    ИИ-пакет не заменяет инструментальные испытания. Перед подачей рабочего напряжения сертифицированный электромонтажник обязан проверить токи КЗ, фактическую селективность, сопротивление контура заземления (R &le; 4 Ом), ДСУП бассейна/сауны и увязку САКЗ котельной 28 кВт.
  </div>

  <table>
    <thead><tr><th>Линия</th><th>Щит</th><th>Узел Красной зоны</th><th>Требование</th></tr></thead>
    <tbody>{red_rows}</tbody>
  </table>

  <h2>2. Стандартизированная форма заявки на КП (RFQ) для подрядчиков</h2>
  <p>Просим предоставить коммерческое предложение строго в привязке к <code>04_BOM_Spec.xlsx</code> (ориент. база материалов: <strong>${summary["bom_estimated_usd"]}</strong>):</p>
  <table>
    <thead>
      <tr><th>№</th><th>Этап работ (подрядчик заполняет цену и срок)</th><th>Ед.</th><th>Объём</th><th>Цена работ, USD</th><th>Срок, дн.</th></tr>
    </thead>
    <tbody>
      <tr><td>1</td><td>Монтаж контура заземления R &le; 4 Ом (2 зоны) + ДСУП бассейна и сауны + акт замера</td><td>компл</td><td>2</td><td></td><td></td></tr>
      <tr><td>2</td><td>Земляные работы и прокладка бронированных магистралей в ПНД с сигнальной лентой</td><td>м</td><td>175</td><td></td><td></td></tr>
      <tr><td>3</td><td>Сборка и расключение 4 щитов (ВРУ, ЩР-1, ЩР-2, ЩР-3) с маркировкой и схемой на дверце</td><td>щит</td><td>4</td><td></td><td></td></tr>
      <tr><td>4</td><td>Внутренний электромонтаж (Новый дом, Старый дом, Сауна, Барбекю, Двор) по ведомости</td><td>линий</td><td>24</td><td></td><td></td></tr>
      <tr><td>5</td><td>Пусконаладка ИБП котельной, линий УЗО 10 мА бассейна, увязка СЭС 3 кВт + протокол</td><td>компл</td><td>1</td><td></td><td></td></tr>
    </tbody>
  </table>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def build_drawings_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render 02_Drawings.pdf with vector DXF site/building plan and panel/trench overlay."""
    svg_plan = build_dxf_overlay_svg()
    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A3 landscape; margin: 10mm 10mm 14mm 10mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; color: #0f172a; margin: 0; }}
  .header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; border-bottom: 2px solid #0f172a; padding-bottom: 4px; }}
  .title {{ font-size: 13pt; font-weight: 700; }}
  .sub {{ font-size: 8.5pt; color: #475569; }}
  .legend {{ display: flex; gap: 16px; font-size: 8.2pt; margin-top: 6px; padding: 6px 8px; background: #f8fafc; border: 1px solid #cbd5e1; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title">ЛИСТ ЭМ-1: Схема расположения щитов и магистральных кабельных трасс (DXF)</div>
      <div class="sub">{html.escape(summary["object_name"])} · Единицы: мм · База: План дома - янгибазар.dxf</div>
    </div>
    <div class="sub"><strong>Пакет:</strong> PKG_01_Electrical · <strong>Масштаб:</strong> Схема (габарит 30.6×30.4 м)</div>
  </div>
  {svg_plan}
  <div class="legend">
    <span><strong>■ ВРУ + ЩР-1..3:</strong> распределительные щиты (ЩР-2 вынесен в Холл вне газовой котельной)</span>
    <span><strong style="color:#dc2626;">▬ Ввод / Котельная / Каменка [RED ZONE]:</strong> линии повышенной ответственности</span>
    <span><strong style="color:#2563eb;">▬ Магистрали 5×6:</strong> межблочные фидеры в ПНД</span>
    <span><strong style="color:#d97706;">▬ СЭС 3 кВт:</strong> ввод инвертора в ВРУ</span>
    <span><strong style="color:#0284c7;">▬ Бассейн:</strong> строго УЗО 10 мА + ДСУП</span>
  </div>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def build_schematics_bindings_pdf(summary: dict[str, Any], out_pdf: Path) -> None:
    """Render 03_Schematics_Bindings.pdf with single-line block SVG, cable schedule, and D01-D05 bindings."""
    rows_html = "".join(
        f'<tr class="{"red-row" if c["red_zone"] else ""}">'
        f"<td><strong>{html.escape(c['cid'])}</strong></td>"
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
    ph_d = summary["phase_design_w"]
    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4 landscape; margin: 12mm 12mm 26mm 12mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 8.2pt; color: #1c1917; }}
  h1 {{ font-size: 14pt; color: #0f172a; margin: 0 0 4px; }}
  h2 {{ font-size: 10.5pt; color: #0f172a; margin: 12px 0 4px; border-bottom: 1px solid #cbd5e1; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 4px 5px; text-align: left; }}
  th {{ background: #0f172a; color: #ffffff; }}
  tr.red-row {{ background: #fef2f2; }}
  .kpi {{ display: flex; gap: 12px; margin: 8px 0; }}
  .kpi div {{ background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 6px 10px; }}
</style>
</head>
<body>
  <h1>ПРИНЦИПИАЛЬНАЯ СХЕМА, КАБЕЛЬНЫЙ ЖУРНАЛ И СТЫКОВКА СМЕЖНИКОВ</h1>
  <div class="kpi">
    <div><strong>Источник Draw.io:</strong> <code>PKG_01_Single_Line.drawio</code></div>
    <div><strong>Фаза L1 (расч.):</strong> {ph_d["L1"]} Вт</div>
    <div><strong>Фаза L2 (расч.):</strong> {ph_d["L2"]} Вт</div>
    <div><strong>Фаза L3 (расч.):</strong> {ph_d["L3"]} Вт</div>
    <div><strong>Перекос фаз:</strong> {summary["phase_unbalance_pct"]}% (&lt;15% норма)</div>
  </div>

  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 175" style="width:100%;height:42mm;border:1px solid #cbd5e1;background:#ffffff;">
    <rect x="420" y="10" width="260" height="44" rx="6" fill="#0f172a"/>
    <text x="550" y="29" text-anchor="middle" fill="#fff" font-size="11" font-weight="bold" font-family="DejaVu Sans">ВРУ-Участок (3Ф 380/220В)</text>
    <text x="550" y="45" text-anchor="middle" fill="#cbd5e1" font-size="9" font-family="DejaVu Sans">C40A 4P + УЗИП I+II + 3×РН-63А | R<=4 Ом</text>

    <rect x="810" y="12" width="250" height="40" rx="6" fill="#fef2f2" stroke="#dc2626" stroke-width="2"/>
    <text x="935" y="30" text-anchor="middle" fill="#991b1b" font-size="10" font-weight="bold" font-family="DejaVu Sans">СЭС 3 кВт (7 панелей)</text>
    <text x="935" y="44" text-anchor="middle" fill="#991b1b" font-size="8.5" font-family="DejaVu Sans">C16A 2P двунапр. [RED ZONE]</text>
    <line x1="680" y1="32" x2="810" y2="32" stroke="#dc2626" stroke-width="2" stroke-dasharray="5,4"/>

    <line x1="550" y1="54" x2="550" y2="82" stroke="#0f172a" stroke-width="2"/>
    <line x1="175" y1="82" x2="925" y2="82" stroke="#0f172a" stroke-width="2"/>
    <line x1="175" y1="82" x2="175" y2="104" stroke="#1d4ed8" stroke-width="2"/>
    <line x1="550" y1="82" x2="550" y2="104" stroke="#1d4ed8" stroke-width="2"/>
    <line x1="925" y1="82" x2="925" y2="104" stroke="#1d4ed8" stroke-width="2"/>

    <rect x="35" y="104" width="280" height="56" rx="6" fill="#eff6ff" stroke="#1d4ed8" stroke-width="2"/>
    <text x="175" y="122" text-anchor="middle" fill="#1e3a8a" font-size="10.5" font-weight="bold" font-family="DejaVu Sans">ЩР-1 Новый дом (11 линий)</text>
    <text x="175" y="138" text-anchor="middle" fill="#1e3a8a" font-size="9" font-family="DejaVu Sans">C32A 4P | ВВГнг-LS 5×6 (18м)</text>
    <text x="175" y="152" text-anchor="middle" fill="#334155" font-size="8.5" font-family="DejaVu Sans">ТН 3Ф, индукция 7.2кВт, 1-2 эт., СЭС</text>

    <rect x="410" y="104" width="280" height="56" rx="6" fill="#eff6ff" stroke="#1d4ed8" stroke-width="2"/>
    <text x="550" y="122" text-anchor="middle" fill="#1e3a8a" font-size="10.5" font-weight="bold" font-family="DejaVu Sans">ЩР-2 Старый дом + Котельная (7 линий)</text>
    <text x="550" y="138" text-anchor="middle" fill="#1e3a8a" font-size="9" font-family="DejaVu Sans">C25A 4P | ВБШвнг-LS 5×6 (24м)</text>
    <text x="550" y="152" text-anchor="middle" fill="#991b1b" font-size="8.5" font-family="DejaVu Sans">Котёл 28кВт + САКЗ через ИБП 1.5 кВА</text>

    <rect x="785" y="104" width="280" height="56" rx="6" fill="#eff6ff" stroke="#1d4ed8" stroke-width="2"/>
    <text x="925" y="122" text-anchor="middle" fill="#1e3a8a" font-size="10.5" font-weight="bold" font-family="DejaVu Sans">ЩР-3 Сауна / Бассейн / Двор (6 линий)</text>
    <text x="925" y="138" text-anchor="middle" fill="#1e3a8a" font-size="9" font-family="DejaVu Sans">C32A 4P | ВБШвнг-LS 5×6 (32м)</text>
    <text x="925" y="152" text-anchor="middle" fill="#0369a1" font-size="8.5" font-family="DejaVu Sans">Каменка 7.5кВт, Бассейн УЗО 10мА, Ворота</text>
  </svg>

  <h2>Кабельный журнал и защита линий</h2>
  <table>
    <thead>
      <tr><th>№</th><th>Щит</th><th>Зона</th><th>Нагрузка</th><th>Фаза</th><th>Р, Вт</th><th>I, А</th><th>Автомат</th><th>УЗО / Диф</th><th>Кабель и длина</th></tr>
    </thead>
    <tbody>{rows_html}</tbody>
  </table>

  <h2>Таблица стыковки со смежными разделами (D01–D05)</h2>
  <table>
    <thead><tr><th>Смежный домен</th><th>Точка стыковки</th><th>Требование до начала монтажа</th></tr></thead>
    <tbody>
      <tr><td><strong>D01 (Архитектура)</strong></td><td>Вводы 5×6 в плитах +0.30, штробы несущих стен</td><td>Закладные гильзы ПНД Ø50 до заливки отмостки/дорожек</td></tr>
      <tr><td><strong>D03 (ОВ / ВК / Газ)</strong></td><td>ТН 3Ф, котельная 28 кВт, САКЗ, насосы бассейна</td><td>Согласовать клеммную коробку ТН и точку клапана газа</td></tr>
      <tr><td><strong>D04 (Мебель / Кухни)</strong></td><td>Кухни обоих домов, колонны СВЧ/духовки, полуостров</td><td>Точные высоты выводов (300/1100/2200 мм) по раскладке фасадов</td></tr>
      <tr><td><strong>D05 (Двор / Ландшафт)</strong></td><td>Трассы к воротам 2.8м, барбекю 7.3×3.4м, садовые столбики</td><td>Глубина траншей 700 мм + сигнальная лента до укладки брусчатки</td></tr>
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

    drawio_path = WIP_D02 / "PKG_01_Single_Line.drawio"
    generate_drawio_xml(summary, drawio_path)

    build_tz_and_rfq_pdf(summary, DELIV_PKG01 / "01_TZ_and_RFQ.pdf")
    build_drawings_pdf(summary, DELIV_PKG01 / "02_Drawings.pdf")
    build_schematics_bindings_pdf(summary, DELIV_PKG01 / "03_Schematics_Bindings.pdf")
    print("[PKG_01 ARTIFACTS OK]", drawio_path.name, "-> 3 PDFs + XLSX ready for stamping")


if __name__ == "__main__":
    main()
