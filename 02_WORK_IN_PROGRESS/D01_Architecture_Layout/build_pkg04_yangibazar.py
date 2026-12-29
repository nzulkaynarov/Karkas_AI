"""Build the contractor's package «Общестрой»: the builder's work ahead on the house that stands.

The house is built, so the package is what is still to do: the ceilings from their table
(`services/ceilings.py`: sheets ПТ and materials) and the works of `general_works.csv`
(`services/general_works.py`). What is built is named for reference and never counted;
windows and doors are the fabrication package's. Also reads from dh_engine:
  - 02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/out/sheets/plan_e1.pdf
  - 02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/out/survey/survey_eh.pdf
  - 02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/out/survey/survey_eh.csv
"""

from __future__ import annotations

import csv
import html
import io
import json
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pypdf import PdfReader, PdfWriter
from weasyprint import HTML

from karkas_ai.services import ceilings, finishes, general_works
from karkas_ai.services.general_works import UNSAID, Work
from scripts.build_deliverable import archive_existing_files, read_draft_version
from scripts.run_dh_engine import run_dh_pipeline

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WIP_D01 = REPO_ROOT / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout"
DH_ENGINE = WIP_D01 / "dh_engine"
DELIV_PKG04 = REPO_ROOT / "03_DELIVERABLES" / "PKG_04_General_Works"
ARCHIVE_PKG04 = REPO_ROOT / "99_ARCHIVE" / "PKG_04_General_Works"
PKG_VERSION = read_draft_version(DELIV_PKG04, "v1.0")

ROOM_NAMES: dict[int, str] = {
    1: "Детская (3 кровати)",
    2: "Ванная комната [перегородки ГКЛ не возведены]",
    3: "Мастер-спальня",
    4: "Холл при спальне [перегородки ГКЛ не возведены]",
    5: "Гостиная-столовая",
    6: "Котельная 28 кВт [Нужна подпись инженера, пол ниже на 400 мм]",
    7: "Душевая и стирка",
    8: "Кухня",
}
SECTION_PATH = (
    REPO_ROOT / "02_WORK_IN_PROGRESS" / "D02_Electrical_Automation" / "eh_section_1200.json"
)


def load_eh_rooms() -> list[dict[str, Any]]:
    """Rooms decoded from the live eh_section_1200.json (refreshed after each dh_engine build)."""
    data = json.loads(SECTION_PATH.read_text(encoding="utf-8"))
    rooms: list[dict[str, Any]] = []
    for r in sorted(data["rooms"], key=lambda x: int(x["num"])):
        x0, y0, x1, y1 = r["bounds"]
        w, d = x1 - x0, y1 - y0
        rooms.append(
            {
                "num": f"пом. {r['num']}",
                "name": ROOM_NAMES.get(int(r["num"]), "—"),
                "size_mm": f"{round(w)} × {round(d)}",
                "area_m2": round(float(r["area_m2"]), 1),
                "diag_mm": round((w**2 + d**2) ** 0.5),
            }
        )
    return rooms


def load_eh_openings() -> list[dict[str, Any]]:
    """Openings schedule straight from eh_table.csv (status-aware, one row per element)."""
    from karkas_ai.services.eh_table_service import list_eh_openings

    rows: list[dict[str, Any]] = []
    for o in list_eh_openings(REPO_ROOT):
        mark = o.mark
        if mark.startswith("О"):
            kind = "Окно"
        elif mark.startswith("Д"):
            kind = o.fill_kind.capitalize()
        else:
            kind = "Проём без двери"
        verified = o.status == "замер"
        rows.append(
            {
                "mark": mark,
                "kind": kind + ("" if verified else " [ЗАМЕРИТЬ]"),
                "w": int(round(o.width_mm)),
                "h": int(round(o.height_mm)),
                "qty": 1,
                "elements": f"{o.wall_id.split('_')[-2]}{o.wall_id.split('_')[-1]}, низ {int(round(o.sill_mm))}",
                "status": "замер LiDAR ±20 мм" if verified else o.status,
                "verified": verified,
            }
        )
    return rows


def _ceilings() -> ceilings.Ceilings | None:
    """The ceilings as their table stands, or none while the object has no such table."""
    return ceilings.load(REPO_ROOT) if (REPO_ROOT / ceilings.TABLE).is_file() else None


def build_bom_xlsx(survey_csv: Path, works: list[Work], out_xlsx: Path) -> None:
    """Create 04_BOM_Spec.xlsx: the work ahead with live sums, what is built, the survey rows."""
    wb = openpyxl.Workbook()
    fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    font = Font(name="DejaVu Sans", size=10, bold=True, color="FFFFFF")

    def head(sheet: Any, headers: list[str]) -> None:
        sheet.append(headers)
        for col in range(1, len(headers) + 1):
            c = sheet.cell(row=1, column=col)
            c.fill = fill
            c.font = font
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Sheet 1: the work ahead — what the estimate, the purchase list and a release read
    ws = wb.active
    ws.title = "Работы впереди"
    headers = [
        "Поз.",
        "Работа / материал",
        "Ед. изм.",
        "Количество",
        "Ориент. цена, USD [ASSUMPTION]",
        "Сумма, USD",
        "Примечание",
    ]
    head(ws, headers)
    rows = general_works.counted(works)
    for idx, w in enumerate(rows, start=2):
        note = f"Не сказано, сделано ли. {w.note}" if w.state == UNSAID else w.note
        ws.append([w.code, w.name, w.unit, w.qty, w.price, f"=D{idx}*E{idx}", note])
        ws.cell(row=idx, column=5).number_format = "#,##0.00"
        ws.cell(row=idx, column=6).number_format = "#,##0.00"
    tot_row = len(rows) + 2
    ws.append(
        [
            "",
            "ИТОГО РАБОТЫ ВПЕРЕДИ",
            "",
            "",
            "",
            f"=SUM(F2:F{tot_row - 1})" if rows else 0,
            "Материалы потолков и отделки без работы бригады: её цену даёт подрядчик",
        ]
    )
    for col in range(1, len(headers) + 1):
        ws.cell(row=tot_row, column=col).font = Font(bold=True)
    ws.cell(row=tot_row, column=6).number_format = "#,##0.00"

    # Sheet 2: what stands already — for reference, no sums
    ws_b = wb.create_sheet("Уже построено")
    head(ws_b, ["Поз.", "Что построено", "Ед. изм.", "Количество", "Откуда известно"])
    for w in general_works.built(works):
        ws_b.append([w.code, w.name, w.unit, w.qty, w.note])

    # Sheet 3: the survey rows, for a control measure
    ws_s = wb.create_sheet("Обмер")
    with survey_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh, delimiter=";")
        for r_idx, row in enumerate(reader, start=1):
            ws_s.append(row)
            if r_idx == 1:
                for col in range(1, len(row) + 1):
                    c = ws_s.cell(row=1, column=col)
                    c.fill = fill
                    c.font = font

    for sheet in (ws, ws_b, ws_s):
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


def _n(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def _ceiling_rows(c: ceilings.Ceilings) -> str:
    types = ceilings.reference()["types"]
    out = []
    for row in c.rows:
        hangs = ceilings.drop(c, row)
        level = f"{row.level} мм, ниже плиты на {hangs}" if hangs else "по плите"
        extra = [
            f"ниша карниза {row.niche} мм: {', '.join(row.cornice)}" if row.cornice else "",
            f"люков {len(row.hatches)}" if row.hatches else "",
            f"решёток {len(row.grilles)}" if row.grilles else "",
            row.note,
        ]
        out.append(
            f"<tr><td><strong>{html.escape(row.room)}</strong></td>"
            f"<td>{html.escape(str(types[row.kind]['name']))}</td><td>{level}</td>"
            f"<td>{_n(round(ceilings.area_m2(c, row), 1))} м²</td>"
            f"<td>{html.escape('; '.join(x for x in extra if x))}</td></tr>"
        )
    return "".join(out)


def _work_rows(works: list[Work]) -> str:
    return "".join(
        f"<tr><td><strong>{html.escape(w.code)}</strong></td><td>{html.escape(w.name)}</td>"
        f"<td>{_n(w.qty)} {html.escape(w.unit)}</td><td>{html.escape(w.note)}</td></tr>"
        for w in works
    )


def build_tz_pdf(out_pdf: Path, works: list[Work]) -> None:
    """Render 01_TZ_and_RFQ.pdf: the assignment to the crew — what is ahead, what stands."""
    c = _ceilings()
    own = [w for w in works if not w.code.startswith(("ПТ-", "ОТ-"))]
    ahead = [w for w in own if w.state == general_works.AHEAD]
    unsaid = [w for w in own if w.state == UNSAID]
    check = "".join(f"<li>{html.escape(x)}</li>" for x in (ceilings.remarks(c) if c else []))
    parts = [
        """<!DOCTYPE html>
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
  <h1>ЗАДАНИЕ БРИГАДЕ: ОБЩЕСТРОИТЕЛЬНЫЕ РАБОТЫ И ПОТОЛКИ. СТАРЫЙ ДОМ</h1>
  <div class="meta">
    <strong>Пакет:</strong> «Общестрой» · <strong>Объект:</strong> Дом мечты в Янгибазаре (KRK-001)<br/>
    Дом построен. В пакете только работы, которые впереди. Количества взяты из плана дома, таблицы потолков и таблицы отделки; цены в ведомости — допущение, цену работы называет подрядчик.
  </div>
""",
    ]
    if c:
        parts.append(
            "<h2>1. Потолки по помещениям</h2>"
            "<p>Листы ПТ в чертежах пакета: на каждом помещении отметка потолка, ниши, люки и "
            "каждый светильник с парой размеров от стен.</p>"
            "<table><thead><tr><th>Помещение</th><th>Тип</th><th>Отметка от чистого пола</th>"
            "<th>Площадь</th><th>Ниши, люки, примечание</th></tr></thead>"
            f"<tbody>{_ceiling_rows(c)}</tbody></table>"
        )
    head = "<thead><tr><th>Поз.</th><th>Работа</th><th>Объём</th><th>Примечание</th></tr></thead>"
    finish = [w for w in works if w.code.startswith("ОТ-")]
    if finish:
        rooms = "".join(
            f"<tr><td><strong>{html.escape(room)}</strong></td><td>{html.escape(f['Пол'])}</td>"
            f"<td>{html.escape(f['Стены'])}</td></tr>"
            for room, f in finishes.read(REPO_ROOT).items()
        )
        parts.append(
            "<h2>2. Полы и стены по помещениям</h2>"
            "<table><thead><tr><th>Помещение</th><th>Пол</th><th>Стены</th></tr></thead>"
            f"<tbody>{rooms}</tbody></table>"
            f"<p>Материалы, запас внутри:</p><table>{head}<tbody>{_work_rows(finish)}</tbody></table>"
        )
    if ahead:
        parts.append(f"<h2>3. Остальные работы впереди</h2><table>{head}"
                     f"<tbody>{_work_rows(ahead)}</tbody></table>")  # fmt: skip
    if unsaid:
        parts.append(
            "<h2>4. Не сказано, сделано ли</h2>"
            "<p>Эти работы стоят в ведомости, пока владелец не скажет, что они уже сделаны.</p>"
            f"<table>{head}<tbody>{_work_rows(unsaid)}</tbody></table>"
        )
    parts.append(
        "<h2>5. Уже построено — в работы не входит</h2>"
        f"<table>{head}<tbody>{_work_rows(general_works.built(works))}</tbody></table>"
        "<p>Окна и двери — в пакете «Изделия». Листы обмера в конце чертежей нужны для "
        "контрольного замера проёмов рулеткой перед заказом.</p>"
    )
    if check:
        parts.append(f"<h2>6. Проверить до начала работ</h2><ul>{check}</ul>")
    parts.append(
        """
  <h2>7. Порядок с другими бригадами</h2>
  <ol>
    <li>Каркас потолка закрывают листом после того, как электрик проложил кабель к светильникам и вывел его в точках с листов ПТ.</li>
    <li>Закладные под трек и ниши под ленту ставят вместе с каркасом, по размерам листов ПТ.</li>
    <li>Люки ставят там, где показано: за ними вентилятор или соединения, к которым нужен доступ.</li>
  </ol>
  <div class="alert">
    <strong>Нужна подпись инженера.</strong> Несущие стены, фундамент и плиты перекрытия не штробить и не резать без решения инженера. В котельной с газовым котлом потолок не зашивать; газ проектирует и подписывает организация с лицензией.
  </div>
</body>
</html>
"""
    )
    HTML(string="".join(parts)).write_pdf(str(out_pdf))


def build_drawings_pdf(out_pdf: Path) -> None:
    """The plan 1:50, the ceiling sheets ПТ, then the survey album for a control measure."""
    plan_pdf = DH_ENGINE / "out" / "sheets" / "plan_e1.pdf"
    survey_pdf = DH_ENGINE / "out" / "survey" / "survey_eh.pdf"
    c = _ceilings()
    sheets: list[Any] = [str(plan_pdf)]
    if c:
        from karkas_ai.services import ceiling_sheets

        sheets.append(io.BytesIO(ceiling_sheets.sheets_pdf(c, "Старый дом")))
    sheets.append(str(survey_pdf))

    writer = PdfWriter()
    for src in sheets:
        for page in PdfReader(src).pages:
            writer.add_page(page)

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with out_pdf.open("wb") as handle:
        writer.write(handle)


def build_bindings_pdf(out_pdf: Path) -> None:
    """Render 03_Schematics_Bindings.pdf with room decoding, openings schedule, and wall layers."""
    room_rows = "".join(
        f"<tr><td><strong>{html.escape(r['num'])}</strong></td><td>{html.escape(r['name'])}</td>"
        f"<td>{html.escape(r['size_mm'])}</td><td>{r['area_m2']} м²</td><td>≈ {r['diag_mm']} мм</td></tr>"
        for r in load_eh_rooms()
    )
    open_rows = "".join(
        f"<tr><td><strong>{html.escape(o['mark'])}</strong></td><td>{html.escape(o['kind'])}</td>"
        f"<td>{o['w']} × {o['h']}</td><td>{o['qty']}</td>"
        f"<td>{html.escape(o['elements'])}</td><td>{html.escape(o['status'])}</td></tr>"
        for o in load_eh_openings()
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

  <h2>1. Расшифровка помещений Старого дома на плане М 1:50 (габарит 12 861 × 10 368 мм, обмер LiDAR 2026-12-19)</h2>
  <table>
    <thead><tr><th>Номер на плане</th><th>Назначение (подтверждено по PDF/DAE)</th><th>Размеры в чистоте, мм</th><th>Площадь</th><th>Контр. диагональ</th></tr></thead>
    <tbody>{room_rows}</tbody>
  </table>

  <h2>3. Ведомость окон и дверей (eh_table.csv, замер iPhone LiDAR ±20 мм; проектные ГКЛ-двери — предварительно)</h2>
  <table>
    <thead><tr><th>Марка</th><th>Тип проёма</th><th>Ширина × высота, мм</th><th>Шт.</th><th>Стена и отметка низа</th><th>Статус размеров</th></tr></thead>
    <tbody>{open_rows}</tbody>
  </table>

  <h2>4. Стыковка со смежными разделами</h2>
  <table>
    <thead><tr><th>Раздел</th><th>Ключевая зависимость от обмера EH</th></tr></thead>
    <tbody>
      <tr><td><strong>Потолки</strong></td><td>Отметки, ниши, люки и светильники с размерами от стен — на листах ПТ в чертежах этого пакета; светильники те же, что в таблице электрики</td></tr>
      <tr><td><strong>Электрика</strong></td><td>Основной щит участка — в котельной за дверью, щит дома и слаботочный щит — в зале справа от входа; места и высоты точек — на листах пакета «Электрика»</td></tr>
      <tr><td><strong>Отопление и вода (с газом)</strong></td><td>Фактические простенки под радиаторами (О1–О5, О8–О9), отметка пола котельной (пом. 6), вводы ТП и воды в пом. 7 и пом. 2</td></tr>
      <tr><td><strong>Изделия и мебель (кухня, шкафы)</strong></td><td>Габариты Кухни (пом. 8: 5379×2440 мм по LiDAR; низ О8 988 мм > столешницы 900 мм), Детской (пом. 1) и шкафов</td></tr>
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
    works = general_works.load(REPO_ROOT)

    bom_wip = WIP_D01 / "04_BOM_Spec.xlsx"
    bom_deliv = DELIV_PKG04 / "04_BOM_Spec.xlsx"
    build_bom_xlsx(survey_csv, works, bom_wip)
    bom_deliv.write_bytes(bom_wip.read_bytes())

    build_tz_pdf(DELIV_PKG04 / "01_TZ_and_RFQ.pdf", works)
    build_drawings_pdf(DELIV_PKG04 / "02_Drawings.pdf")
    build_bindings_pdf(DELIV_PKG04 / "03_Schematics_Bindings.pdf")
    ahead = round(sum(w.money for w in general_works.counted(works)), 2)
    print("[PKG_04 ARTIFACTS OK]", "works=", len(works), "ahead_usd=", ahead)


if __name__ == "__main__":
    main()
