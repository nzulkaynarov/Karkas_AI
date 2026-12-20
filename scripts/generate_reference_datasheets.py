"""Generate reference equipment datasheet PDF for KRK-001 (Docling + bge-m3 baseline).

Produces 00_MASTER_CONTEXT/equipment_datasheets/KRK001_Ref_Boiler28kW_BKN150L_DRAFT.pdf
clearly marked as [ASSUMPTION] reference specification until owner uploads vendor manuals.
"""

from __future__ import annotations

from pathlib import Path

from weasyprint import HTML

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PDF = (
    REPO_ROOT
    / "00_MASTER_CONTEXT"
    / "equipment_datasheets"
    / "KRK001_Ref_Boiler28kW_BKN150L_DRAFT.pdf"
)


def build_reference_pdf(out_path: Path = OUT_PDF) -> Path:
    """Render a concise single-page Russian reference boiler/BKN/UFH datasheet PDF."""
    html = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8"/>
<style>
  @page { size: A4 portrait; margin: 11mm 12mm 11mm 12mm; }
  body {
    font-family: "DejaVu Sans", sans-serif;
    font-size: 8.2pt;
    color: #0f172a;
    line-height: 1.3;
  }
  h1 {
    font-size: 12.2pt;
    margin: 0 0 3px;
    border-bottom: 2px solid #0f172a;
    padding-bottom: 3px;
  }
  h2 {
    font-size: 9.4pt;
    margin: 9px 0 3px;
    color: #0f172a;
    border-bottom: 1px solid #cbd5e1;
    padding-bottom: 2px;
  }
  .warn {
    border-left: 4px solid #d97706;
    background: #fffbeb;
    color: #78350f;
    padding: 5px 8px;
    margin: 6px 0 8px;
    font-size: 7.8pt;
  }
  .red {
    border-left: 4px solid #dc2626;
    background: #fef2f2;
    color: #7f1d1d;
    padding: 5px 8px;
    margin: 6px 0;
    font-size: 7.8pt;
  }
  table { width: 100%; border-collapse: collapse; margin-top: 3px; font-size: 7.8pt; }
  th, td { border: 1px solid #cbd5e1; padding: 3.5px 6px; vertical-align: top; }
  th { background: #0f172a; color: #ffffff; text-align: left; }
</style>
</head>
<body>
  <h1>РЕФЕРЕНСНЫЙ ТЕХПАСПОРТ ОБОРУДОВАНИЯ КОТЕЛЬНОЙ (KRK-001, пом. 6)</h1>
  <div style="font-size:8pt;color:#475569;">
    Документ для индексации в Docling + bge-m3 и сверки КП поставщиков ·
    Объект: Дом мечты в Янгибазаре
  </div>

  <div class="warn">
    <strong>[ASSUMPTION / ЧЕРНОВИК]:</strong> настоящий документ является референсным
    техническим паспортом базовых требований для подбора КП. После выбора конкретных
    брендов замените его официальными PDF-паспортами производителей в папке
    <code>00_MASTER_CONTEXT/equipment_datasheets/</code>.
  </div>

  <h2>1. Настенный газовый котёл 28.0 кВт (одноконтурный конденсационный / турбо)</h2>
  <table>
    <thead>
      <tr>
        <th>Параметр</th>
        <th>Требуемое значение</th>
        <th>Примечание / Привязка</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>Номинальная тепловая мощность</td>
        <td>28.0 кВт (модуляция 1:7)</td>
        <td>Покрывает EH (11.16 кВт) + резерв Оч.2 SB (13.54 кВт)</td>
      </tr>
      <tr>
        <td>КПД (при 80/60 °C и 50/30 °C)</td>
        <td>93% – 108%</td>
        <td>Класс энергоэффективности A</td>
      </tr>
      <tr>
        <td>Топливо и давление газа</td>
        <td>Природный газ G20, 20 мбар, ввод DN20</td>
        <td>Устанавливается клапан-отсекатель САКЗ [Нужна подпись инженера]</td>
      </tr>
      <tr>
        <td>Дымоудаление и вентиляция</td>
        <td>Коаксиальный дымоход Ø60/100 мм; естественная вытяжка Ø150 мм</td>
        <td>Приток через решётку двери Д3 ≥ 250 см² [Нужна подпись инженера]</td>
      </tr>
      <tr>
        <td>Электропитание и резервирование</td>
        <td>230 В, 50 Гц, 150 Вт; ИБП 1000 ВА чистый синус</td>
        <td>Выделенная линия 2.02 (пакет «Электрика»), заземление R ≤ 4 Ом</td>
      </tr>
      <tr>
        <td>Рабочее давление контура отопления</td>
        <td>1.0 – 2.5 бар (предохранительный клапан 3.0 бар)</td>
        <td>Подпитка от узла ВК-06, сброс в трап котельной</td>
      </tr>
    </tbody>
  </table>

  <div class="red">
    <strong>[Нужна подпись инженера — газоснабжение и автоматика безопасности]:</strong>
    монтаж газового
    котла 28 кВт, дымохода, вентиляции Ø150 мм, сигнализаторов загазованности CH4/CO
    (САКЗ DN20) и контура заземления R ≤ 4 Ом подлежит обязательной приёмке лицензированным
    инженером и газовой службой.
  </div>

  <h2>2. Бойлер косвенного нагрева (БКН) 150 л</h2>
  <table>
    <thead>
      <tr>
        <th>Параметр</th>
        <th>Требуемое значение</th>
        <th>Примечание / Привязка</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>Номинальный объём бака</td>
        <td>150 л (нержавеющая сталь AISI 316 / эмаль)</td>
        <td>Для 2 санузлов (пом. 2, пом. 7) и кухни (пом. 8)</td>
      </tr>
      <tr>
        <td>Мощность теплообменника (змеевика)</td>
        <td>28 кВт (при 80/60 °C, ΔT 35 °C)</td>
        <td>Приоритет ГВС от трёхходового клапана котла</td>
      </tr>
      <tr>
        <td>Линия рециркуляции ГВС</td>
        <td>Патрубок 3/4" для насоса рециркуляции</td>
        <td>Питание полотенцесушителей ПС-1 (пом. 2) и ПС-2 (пом. 7)</td>
      </tr>
      <tr>
        <td>Группа безопасности и защита</td>
        <td>Предохранительный клапан 6 бар + магниевый анод</td>
        <td>Расширительный бак ГВС 18 л (давление 6–8 бар)</td>
      </tr>
    </tbody>
  </table>

  <h2>3. Коллекторный узел тёплого пола ШК-1 (пом. 7, кожух КМ-1)</h2>
  <table>
    <thead>
      <tr>
        <th>Параметр</th>
        <th>Требуемое значение</th>
        <th>Примечание / Привязка</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>Число контуров (выходов)</td>
        <td>9 выходов, присоединение Евроконус 3/4"</td>
        <td>Расходомеры 0.5–4 л/мин, воздухоотводчики, слив</td>
      </tr>
      <tr>
        <td>Труба тёплого пола</td>
        <td>PE-Xa / EVOH 16 × 2.0 мм (суммарно 576 м)</td>
        <td>Отступ 600 мм под кухней КХ-1 (петля ТП-9)</td>
      </tr>
      <tr>
        <td>Температурный график и расход</td>
        <td>Подача/обратка 38/31 °C, суммарно 13.34 л/мин</td>
        <td>Макс. потери напора в петле ТП-4: 9918 Па</td>
      </tr>
      <tr>
        <td>Испытательное давление (опрессовка)</td>
        <td>6.0 бар (гидравлически, выдержка ≥ 24 ч)</td>
        <td>Оформляется актом до заливки чистовой стяжки [Нужна подпись инженера]</td>
      </tr>
      <tr>
        <td>Защитный шкаф / кожух</td>
        <td>КМ-1: лист S=2.0 мм, 720×160×680 мм, RAL 7024</td>
        <td>Выпускается в пакете «Изделия и мебель» (STEP + DXF 1:1)</td>
      </tr>
    </tbody>
  </table>
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html).write_pdf(str(out_path))
    return out_path


def main() -> int:
    path = build_reference_pdf()
    print(f"[REF DATASHEET OK] {path} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
