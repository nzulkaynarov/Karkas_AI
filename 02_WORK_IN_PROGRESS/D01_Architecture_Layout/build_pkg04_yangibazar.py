"""Build PKG_04_General_Works v1.0 (Survey Sheet + 1:50 Architectural Plan for EH).

Reads generated outputs from dh_engine:
  - 02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/out/sheets/plan_e1.pdf
  - 02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/out/survey/survey_eh.pdf
  - 02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/out/survey/survey_eh.csv
  - 01_BASE_GEOMETRY/dream_home.ifc (via geometry summary / FreeCAD Python)
"""

from __future__ import annotations

import csv
import html
import json
import subprocess
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pypdf import PdfReader, PdfWriter
from weasyprint import HTML

from scripts.build_deliverable import archive_existing_files
from scripts.run_dh_engine import resolve_freecad_python, run_dh_pipeline

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WIP_D01 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout"
DH_ENGINE = WIP_D01 / "dh_engine"
DELIV_PKG04 = REPO_ROOT / "03_DELIVERABLES" / "PKG_04_General_Works"
ARCHIVE_PKG04 = REPO_ROOT / "99_ARCHIVE" / "PKG_04_General_Works"

EH_ROOMS: list[dict[str, Any]] = [
    {
        "num": "пом. 1",
        "name": "Детская (3 кровати)",
        "size_mm": "4432 × 4149",
        "area_m2": 18.4,
        "diag_mm": 6071,
    },
    {
        "num": "пом. 2",
        "name": "Ванная комната",
        "size_mm": "2945 × 1828",
        "area_m2": 5.4,
        "diag_mm": 3466,
    },
    {
        "num": "пом. 3",
        "name": "Мастер-спальня",
        "size_mm": "4432 × 3243",
        "area_m2": 14.4,
        "diag_mm": 5491,
    },
    {
        "num": "пом. 4",
        "name": "Холл при спальне",
        "size_mm": "1367 × 1828",
        "area_m2": 2.5,
        "diag_mm": 2282,
    },
    {
        "num": "пом. 5",
        "name": "Гостиная-столовая",
        "size_mm": "4280 × 9460",
        "area_m2": 40.5,
        "diag_mm": 10383,
    },
    {
        "num": "пом. 6",
        "name": "Котельная 28 кВт [RED ZONE]",
        "size_mm": "2608 × 2075",
        "area_m2": 5.4,
        "diag_mm": 3333,
    },
    {
        "num": "пом. 7",
        "name": "Душевая и стирка",
        "size_mm": "2608 × 1740",
        "area_m2": 4.5,
        "diag_mm": 3136,
    },
    {"num": "пом. 8", "name": "Кухня", "size_mm": "2608 × 5325", "area_m2": 13.9, "diag_mm": 5930},
]

EH_OPENINGS: list[dict[str, Any]] = [
    {
        "mark": "ДВ-1",
        "kind": "Входная группа (термо-стеклопакет)",
        "w": 1400,
        "h": 2100,
        "qty": 1,
        "elements": "Д1 (стена С2, низ 0)",
        "status": "sketchup/предварительно",
    },
    {
        "mark": "ДВ-2",
        "kind": "Входная группа (термо-стеклопакет)",
        "w": 900,
        "h": 2100,
        "qty": 1,
        "elements": "Д2 (стена С2, низ 0)",
        "status": "sketchup/предварительно",
    },
    {
        "mark": "ДВ-3",
        "kind": "Дверь наружная (котельная)",
        "w": 900,
        "h": 2100,
        "qty": 1,
        "elements": "Д3 (стена С4, низ 0)",
        "status": "sketchup/предварительно",
    },
    {
        "mark": "ДВ-4",
        "kind": "Дверь межкомнатная",
        "w": 700,
        "h": 2100,
        "qty": 1,
        "elements": "Д4 (перегородка П2, низ 0)",
        "status": "sketchup/предварительно",
    },
    {
        "mark": "ДВ-5",
        "kind": "Дверь межкомнатная",
        "w": 900,
        "h": 2100,
        "qty": 2,
        "elements": "Д5 (П3), Д7 (П4), низ 0",
        "status": "sketchup/предварительно",
    },
    {
        "mark": "ДВ-6",
        "kind": "Дверь межкомнатная",
        "w": 800,
        "h": 2100,
        "qty": 1,
        "elements": "Д6 (перегородка П4, низ 0)",
        "status": "sketchup/предварительно",
    },
    {
        "mark": "ОК-1",
        "kind": "Окно (на глаз — ЗАМЕРИТЬ)",
        "w": 2400,
        "h": 1700,
        "qty": 3,
        "elements": "О1, О2 (С1), О4 (С2), низ 500",
        "status": "sketchup [ЗАМЕРИТЬ]",
    },
    {
        "mark": "ОК-2",
        "kind": "Окно (на глаз — ЗАМЕРИТЬ)",
        "w": 1200,
        "h": 1700,
        "qty": 1,
        "elements": "О3 (С1, низ 500)",
        "status": "sketchup [ЗАМЕРИТЬ]",
    },
    {
        "mark": "ОК-3",
        "kind": "Окно (на глаз — ЗАМЕРИТЬ)",
        "w": 1050,
        "h": 1700,
        "qty": 1,
        "elements": "О5 (С2, низ 500)",
        "status": "sketchup [ЗАМЕРИТЬ]",
    },
    {
        "mark": "ОК-4",
        "kind": "Окно высокое (на глаз — ЗАМЕРИТЬ)",
        "w": 700,
        "h": 500,
        "qty": 1,
        "elements": "О6 (С3, низ 1735)",
        "status": "sketchup [ЗАМЕРИТЬ]",
    },
    {
        "mark": "ОК-5",
        "kind": "Окно высокое (на глаз — ЗАМЕРИТЬ)",
        "w": 750,
        "h": 700,
        "qty": 1,
        "elements": "О7 (С4, низ 1500)",
        "status": "sketchup [ЗАМЕРИТЬ]",
    },
    {
        "mark": "ОК-6",
        "kind": "Окно (на глаз — ЗАМЕРИТЬ)",
        "w": 1400,
        "h": 1300,
        "qty": 1,
        "elements": "О8 (С4, низ 900)",
        "status": "sketchup [ЗАМЕРИТЬ]",
    },
    {
        "mark": "ОК-7",
        "kind": "Окно (на глаз — ЗАМЕРИТЬ)",
        "w": 900,
        "h": 1360,
        "qty": 1,
        "elements": "О9 (С4, низ 840)",
        "status": "sketchup [ЗАМЕРИТЬ]",
    },
]


def query_ifc_quantities() -> dict[str, Any]:
    """Extract material volumes and areas directly from 01_BASE_GEOMETRY/dream_home.ifc."""
    fc_py = resolve_freecad_python()
    ifc_path = REPO_ROOT / "01_BASE_GEOMETRY" / "dream_home.ifc"
    script = (
        "import json, ifcopenshell, ifcopenshell.geom, ifcopenshell.util.element as ue, "
        "ifcopenshell.util.shape as us\n"
        f"f = ifcopenshell.open({str(ifc_path)!r})\n"
        "st = ifcopenshell.geom.settings()\n"
        "totals = {}\n"
        "for cls in ('IfcWall', 'IfcSlab', 'IfcFooting'):\n"
        "    for el in f.by_type(cls):\n"
        "        try:\n"
        "            g = ifcopenshell.geom.create_shape(st, el).geometry\n"
        "            vol = us.get_volume(g)\n"
        "        except Exception:\n"
        "            vol = 0.0\n"
        "        mat = ue.get_material(el)\n"
        "        mname = getattr(mat, 'Name', None) or el.is_a()\n"
        "        totals[mname] = round(totals.get(mname, 0.0) + vol, 2)\n"
        "print('IFC_VOLUMES:', json.dumps(totals, ensure_ascii=False))\n"
    )
    proc = subprocess.run(
        [str(fc_py), "-c", script], capture_output=True, text=True, timeout=30, check=False
    )
    for line in proc.stdout.splitlines():
        if line.startswith("IFC_VOLUMES:"):
            return json.loads(line.split("IFC_VOLUMES:", 1)[1].strip())
    return {}


def build_bom_xlsx(survey_csv: Path, volumes: dict[str, Any], out_xlsx: Path) -> None:
    """Create 04_BOM_Spec.xlsx with EH structural volumes and all 176 field survey rows."""
    wb = openpyxl.Workbook()

    ws = wb.active
    ws.title = "01_EH_Volumes_BOM"
    headers = [
        "Поз.",
        "Конструкция / Материал (EH)",
        "Ед. изм.",
        "Объём / Кол-во (Qty)",
        "Ориент. цена, USD [ASSUMPTION]",
        "Сумма, USD",
        "Источник и статус достоверности",
    ]
    ws.append(headers)
    fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    font = Font(name="DejaVu Sans", size=10, bold=True, color="FFFFFF")
    for col in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col)
        c.fill = fill
        c.font = font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    brick_420_m3 = round(float(volumes.get("Несущая стена 420 мм", 57.6)) * 0.90, 2)
    part_160_m3 = round(float(volumes.get("Перегородка 160 мм", 2.0)), 2)
    gkl_m2 = 24.5
    slab_area_m2 = 105.0

    rows = [
        (
            "ST-01",
            "Кирпичная кладка несущих стен 380 мм (С1–С6, за вычетом проёмов)",
            "м³",
            brick_420_m3,
            85.0,
            "dream_home.ifc [предварительно/sketchup — уточнить после замера]",
        ),
        (
            "ST-02",
            "Перегородки кирпичные П1, П2 (пол-кирпича 120 мм + штукатурка)",
            "м³",
            part_160_m3,
            90.0,
            "dream_home.ifc [предварительно]",
        ),
        (
            "ST-03",
            "Перегородки ГКЛ П3–П5 на металлокаркасе с утеплителем (120 мм)",
            "м²",
            gkl_m2,
            28.0,
            "dream_home.ifc / brief.md [решение/предварительно]",
        ),
        (
            "ST-04",
            "Штукатурка ц/п стен 20 мм (внутренняя + наружная оценка)",
            "м²",
            340.0,
            9.5,
            "Оценка по площади стен С1–С6, П1–П2 [предварительно]",
        ),
        (
            "FL-01",
            "Пирог пола по грунту + тёплый пол + 2 стяжки (пом. 1–8)",
            "м²",
            slab_area_m2,
            42.0,
            "Оценка по площади в чистоте 105.0 м² [предварительно]",
        ),
        (
            "OP-01",
            "Входные двери термо-стеклопакет ДВ-1 (1400×2100), ДВ-2 (900×2100)",
            "шт",
            2,
            580.0,
            "brief.md + eh_table.csv [замерить проём по кладке!]",
        ),
        (
            "OP-02",
            "Дверь наружная котельной ДВ-3 (900×2100, с решёткой притока 30×15)",
            "шт",
            1,
            320.0,
            "eh_table.csv + DAE [замерить]",
        ),
        (
            "OP-03",
            "Двери межкомнатные ДВ-4 (700), ДВ-5 (900×2), ДВ-6 (800)",
            "шт",
            4,
            240.0,
            "eh_table.csv [замерить проём и открывание]",
        ),
        (
            "OP-04",
            "Окна наружные ОК-1..ОК-7 (9 шт. — размеры из SketchUp НА ГЛАЗ!)",
            "шт",
            9,
            410.0,
            "КРИТИЧНО: пересчитать КП строго после замера по survey_eh!",
        ),
    ]

    for idx, (pos, name, unit, qty, price, note) in enumerate(rows, start=2):
        ws.append([pos, name, unit, qty, price, f"=D{idx}*E{idx}", note])
        ws.cell(row=idx, column=5).number_format = "#,##0.00"
        ws.cell(row=idx, column=6).number_format = "#,##0.00"

    tot_row = len(rows) + 2
    ws.append(
        [
            "",
            "ИТОГО ОЦЕНКА ОБЪЁМОВ И ПРОЁМОВ (EH)",
            "",
            f"=SUM(D2:D{tot_row - 1})",
            "",
            f"=SUM(F2:F{tot_row - 1})",
            "Уточняется после возврата заполненного листа обмера",
        ]
    )
    for col in range(1, len(headers) + 1):
        ws.cell(row=tot_row, column=col).font = Font(bold=True)
    ws.cell(row=tot_row, column=6).number_format = "#,##0.00"

    # Sheet 2: 02_Survey_176_Rows
    ws_s = wb.create_sheet("02_Survey_176_Rows")
    with survey_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh, delimiter=";")
        for r_idx, row in enumerate(reader, start=1):
            ws_s.append(row)
            if r_idx == 1:
                for col in range(1, len(row) + 1):
                    c = ws_s.cell(row=1, column=col)
                    c.fill = fill
                    c.font = font

    for sheet in (ws, ws_s):
        sheet.freeze_panes = "A2"
        for col_idx in range(1, sheet.max_column + 1):
            max_len = 12
            for row_idx in range(1, min(sheet.max_row, 50) + 1):
                val = sheet.cell(row=row_idx, column=col_idx).value
                if val is not None and not str(val).startswith("="):
                    max_len = max(max_len, min(len(str(val)) + 3, 46))
            sheet.column_dimensions[get_column_letter(col_idx)].width = max_len

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_xlsx)
    wb.close()


def build_tz_pdf(out_pdf: Path) -> None:
    """Render 01_TZ_and_RFQ.pdf with field survey protocol and open owner/site questions."""
    doc_html = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page { size: A4 portrait; margin: 16mm 14mm 27mm 14mm; }
  body { font-family: "DejaVu Sans", sans-serif; font-size: 9.2pt; color: #1c1917; line-height: 1.45; }
  h1 { font-size: 15.5pt; color: #0f172a; margin: 0 0 4px; }
  h2 { font-size: 11pt; color: #0f172a; border-bottom: 1.5px solid #cbd5e1; padding-bottom: 3px; margin-top: 12px; }
  .meta { background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 9px; margin-bottom: 10px; font-size: 8.6pt; }
  .alert { background: #fef2f2; border-left: 4px solid #dc2626; padding: 8px 10px; margin: 10px 0; font-size: 8.6pt; }
  table { width: 100%; border-collapse: collapse; margin-top: 6px; font-size: 8.2pt; }
  th, td { border: 1px solid #cbd5e1; padding: 5px 6px; text-align: left; vertical-align: top; }
  th { background: #0f172a; color: #ffffff; font-weight: 700; }
</style>
</head>
<body>
  <h1>ТЗ НА ОБМЕР И ЧЕК-ЛИСТ ОБЩЕСТРОИТЕЛЬНЫХ РАБОТ (ОЧЕРЕДЬ 1: СТАРЫЙ ДОМ EH)</h1>
  <div class="meta">
    <strong>Пакет:</strong> PKG_04_General_Works · <strong>Объект:</strong> Дом мечты в Янгибазаре (KRK-001)<br/>
    <strong>ГИП:</strong> Нурбек · <strong>Прораб (PM):</strong> Камилла · <strong>Синхронизация:</strong> dream_home.ifc (M 1:50)
  </div>

  <div class="alert">
    <strong>КРИТИЧНОЕ ЗАДАНИЕ ПЕРЕД ЗАКАЗОМ ОКОН И ВНУТРЕННЕЙ РАЗВОДКОЙ:</strong>
    Все 9 окон Старого дома (О1–О9) в исходной модели SketchUp были нарисованы «на глаз». Заказывать стеклопакеты и фиксировать привязки розеток/радиаторов строго <strong>ЗАПРЕЩЕНО</strong> до заполнения таблицы замеров (176 строк в <code>02_Drawings.pdf</code> или во вкладке <code>02_Survey_176_Rows</code> файла <code>04_BOM_Spec.xlsx</code>).
  </div>

  <h2>1. Порядок проведения обмера на объекте</h2>
  <ol>
    <li>Распечатать <code>02_Drawings_v1.0.pdf</code> (лист плана М 1:50 + 7 листов схемы и таблицы обмера).</li>
    <li>Для каждой стены (С1–С6, П1–П5) зацепить рулетку за нулевой угол <strong>(● 0)</strong> и снимать отметки <strong>нарастающим итогом</strong> в миллиметрах (не переставляя рулетку).</li>
    <li>Обязательно замерить <strong>обе диагонали</strong> каждого из 8 помещений (пом. 1–8) для контроля прямых углов.</li>
    <li>Проёмы окон (О1–О9) и дверей (Д1–Д7) мерить <strong>по кирпичной кладке</strong> (ширина, высота, от чистого пола до низа проёма) и отметить толщину откосов/штукатурки в графе «Заметки».</li>
    <li>Сфотографировать заполненные листы или внести цифры в <code>04_BOM_Spec.xlsx</code> и загрузить через Karkas Desk (вкладка «Объект и 3D» или RFC) — модель <code>dream_home.ifc</code> и планы пересоберутся со статусом <strong>«замер»</strong>.</li>
  </ol>

  <h2>2. Открытые вопросы со стройки (требуют ответа ГИП / Прораба)</h2>
  <table>
    <thead><tr><th>№</th><th>Узел / Вопрос (из brief.md)</th><th>Текущее допущение</th><th>Что зафиксировать</th></tr></thead>
    <tbody>
      <tr><td>Q2a–c</td><td>Размер кирпича, толщина шва и фактической штукатурки стен С1–С6</td><td>Кирпич 380 + 2×20 мм = 420 мм</td><td>Факт толщины стены в проёме (мм)</td></tr>
      <tr><td>Q2d–e</td><td>Слои пирога пола и толщина плит ЖБИ + подвеса ГКЛ</td><td>Потолок 2700 мм в чистоте</td><td>Высота от плиты до пола и подшивка</td></tr>
      <tr><td>Q13b–c</td><td>Проём С6.1 (1450 мм) и перепад пола котельной пом. 6 (-750 мм)</td><td>В модели пол в одном уровне</td><td>Точная отметка пола котельной и тип проёма</td></tr>
      <tr><td>Q14</td><td>Деление створок окон О1–О9 (глухое / 2 / 3 створки)</td><td>Показано одной рамой</td><td>Подписать на листе: напр. «О1 — 3 створки»</td></tr>
      <tr><td>Q17c</td><td>Направление открывания дверей Д1–Д7</td><td>Дуги не показаны</td><td>Дорисовать стрелки открывания на плане</td></tr>
      <tr><td>Red Zone</td><td>Фундамент Ф0 (+500 мм), перекрытия ЖБИ и сейсмопояс</td><td>Требует контроля инженера</td><td>Наличие ленты под П1/П2 и фото узлов</td></tr>
    </tbody>
  </table>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def build_drawings_pdf(out_pdf: Path) -> None:
    """Merge 1:50 architectural plan (plan_e1.pdf) and 7-page survey album (survey_eh.pdf)."""
    plan_pdf = DH_ENGINE / "out" / "sheets" / "plan_e1.pdf"
    survey_pdf = DH_ENGINE / "out" / "survey" / "survey_eh.pdf"

    writer = PdfWriter()
    for src in (plan_pdf, survey_pdf):
        reader = PdfReader(str(src))
        for page in reader.pages:
            writer.add_page(page)

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with out_pdf.open("wb") as handle:
        writer.write(handle)


def build_bindings_pdf(out_pdf: Path) -> None:
    """Render 03_Schematics_Bindings.pdf with room decoding, openings schedule, and wall layers."""
    room_rows = "".join(
        f"<tr><td><strong>{html.escape(r['num'])}</strong></td><td>{html.escape(r['name'])}</td>"
        f"<td>{html.escape(r['size_mm'])}</td><td>{r['area_m2']} м²</td><td>≈ {r['diag_mm']} мм</td></tr>"
        for r in EH_ROOMS
    )
    open_rows = "".join(
        f"<tr><td><strong>{html.escape(o['mark'])}</strong></td><td>{html.escape(o['kind'])}</td>"
        f"<td>{o['w']} × {o['h']}</td><td>{o['qty']}</td>"
        f"<td>{html.escape(o['elements'])}</td><td>{html.escape(o['status'])}</td></tr>"
        for o in EH_OPENINGS
    )
    doc_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4 landscape; margin: 12mm 12mm 26mm 12mm; }}
  body {{ font-family: "DejaVu Sans", sans-serif; font-size: 8.3pt; color: #1c1917; }}
  h1 {{ font-size: 13.5pt; color: #0f172a; margin: 0 0 6px; }}
  h2 {{ font-size: 10pt; color: #0f172a; margin: 10px 0 4px; border-bottom: 1px solid #cbd5e1; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 4px 6px; text-align: left; }}
  th {{ background: #0f172a; color: #ffffff; }}
</style>
</head>
<body>
  <h1>ВЕДОМОСТЬ ПОМЕЩЕНИЙ (ПОМ. 1–8), ПРОЁМОВ И ПРИВЯЗОК СТАРОГО ДОМА (EH)</h1>

  <h2>1. Расшифровка помещений Старого дома на плане М 1:50 (габарит 13 000 × 10 300 мм)</h2>
  <table>
    <thead><tr><th>Номер на плане</th><th>Назначение (подтверждено по PDF/DAE)</th><th>Размеры в чистоте, мм</th><th>Площадь</th><th>Контр. диагональ</th></tr></thead>
    <tbody>{room_rows}</tbody>
  </table>

  <h2>2. Ведомость окон и дверей (из dream_home.ifc — уточнить по обмеру)</h2>
  <table>
    <thead><tr><th>Марка</th><th>Тип проёма</th><th>Ширина × высота, мм</th><th>Шт.</th><th>Стена и отметка низа</th><th>Статус размеров</th></tr></thead>
    <tbody>{open_rows}</tbody>
  </table>

  <h2>3. Стыковка со смежными разделами (D01–D05)</h2>
  <table>
    <thead><tr><th>Домен</th><th>Ключевая зависимость от обмера EH</th></tr></thead>
    <tbody>
      <tr><td><strong>D02 (Электрика, PKG_01)</strong></td><td>Размещение ВРУ+ЩР-2 в Холле (пом. 4 / стена С5) вне газовой котельной (пом. 6), высота розеток в Кухне (пом. 8) после замера окон О8/О9</td></tr>
      <tr><td><strong>D03 (ОВ / ВК / Газ, PKG_02)</strong></td><td>Фактические простенки под радиаторами (О1–О5, О8–О9), отметка пола котельной (пом. 6), вводы ТП и воды в пом. 7 и пом. 2</td></tr>
      <tr><td><strong>D04 (Мебель / Кухня, PKG_03)</strong></td><td>Точные габариты Кухни (пом. 8: 2608×5325 мм), Детской (пом. 1) и шкафов после высыхания штукатурки</td></tr>
    </tbody>
  </table>
</body>
</html>
"""
    HTML(string=doc_html).write_pdf(str(out_pdf))


def main() -> None:
    run_dh_pipeline(mode="sheets", repo_root=REPO_ROOT)

    DELIV_PKG04.mkdir(parents=True, exist_ok=True)
    meta_file = DELIV_PKG04 / "package_meta.json"
    saved_meta = meta_file.read_bytes() if meta_file.is_file() else None
    archive_existing_files(DELIV_PKG04, ARCHIVE_PKG04)
    if saved_meta is not None:
        meta_file.write_bytes(saved_meta)

    survey_csv = DH_ENGINE / "out" / "survey" / "survey_eh.csv"
    volumes = query_ifc_quantities()

    bom_wip = WIP_D01 / "04_BOM_Spec.xlsx"
    bom_deliv = DELIV_PKG04 / "04_BOM_Spec.xlsx"
    build_bom_xlsx(survey_csv, volumes, bom_wip)
    bom_deliv.write_bytes(bom_wip.read_bytes())

    build_tz_pdf(DELIV_PKG04 / "01_TZ_and_RFQ.pdf")
    build_drawings_pdf(DELIV_PKG04 / "02_Drawings.pdf")
    build_bindings_pdf(DELIV_PKG04 / "03_Schematics_Bindings.pdf")
    print("[PKG_04 ARTIFACTS OK]", "volumes=", volumes)


if __name__ == "__main__":
    main()
