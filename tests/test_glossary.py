"""Design code «Язык»: words from the left column of the glossary never reach people.

Checks every Russian string in the server, the scripts and the document generators (what
people see on screens, in PDFs, workbooks and messages). Docstrings, log and print calls are
for developers and are skipped.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

from karkas_ai.glossary import DOCUMENT_NAMES, DOMAIN_NAMES, NEVER_SHOWN, PACKAGE_NAMES

REPO = Path(__file__).resolve().parents[1]
CYRILLIC = re.compile("[А-Яа-яЁё]")
NEVER = re.compile("|".join(NEVER_SHOWN))
DEVELOPER_CALLS = {"debug", "info", "warning", "error", "exception", "print"}


def _python_sources() -> list[Path]:
    tracked = subprocess.run(
        ["git", "ls-files", "src", "scripts", "02_WORK_IN_PROGRESS"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return [REPO / p for p in tracked if p.endswith(".py")]


def _developer_nodes(tree: ast.AST) -> set[int]:
    skip: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (
            isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
        ):
            skip.add(id(body[0].value))
        if isinstance(node, ast.Call):
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            if name in DEVELOPER_CALLS:
                skip.update(id(sub) for sub in ast.walk(node))
    return skip


def test_people_never_see_internal_words() -> None:
    hits = []
    for path in _python_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skip = _developer_nodes(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in skip
                and CYRILLIC.search(node.value)
                and (m := NEVER.search(node.value))
            ):
                hits.append(f"{path.relative_to(REPO)}:{node.lineno}: {m.group(0)}")
    assert hits == []


def test_glossary_matches_the_design_code() -> None:
    design_code = (REPO / "docs" / "design" / "DESIGN_CODE.md").read_text(encoding="utf-8")
    for name in [*PACKAGE_NAMES.values(), *DOMAIN_NAMES.values()]:
        assert f"| {name} |" in design_code, name
    assert set(DOCUMENT_NAMES) == {
        "01_TZ_and_RFQ",
        "02_Drawings",
        "03_Schematics_Bindings",
        "04_BOM_Spec",
    }
    assert all(not NEVER.search(word) for word in [*PACKAGE_NAMES.values(), *DOMAIN_NAMES.values()])


def test_workbook_marks_reach_screens_as_words() -> None:
    from karkas_ai.glossary import screen_text, sheet_name

    assert sheet_name("02_Loads_Schedule") == "Нагрузки"
    assert sheet_name("05_New_Sheet") == "New Sheet"
    assert screen_text("Ориент. цена, USD [ASSUMPTION]") == "Ориент. цена, USD [допущение]"
    assert screen_text("пом. 6 [RED ZONE: пуск газовой службой]") == (
        "пом. 6 [нужна подпись инженера: пуск газовой службой]"
    )
    assert screen_text("Red Zone / Примечание") == "Нужна подпись инженера / Примечание"
    assert screen_text("Количество (Qty)") == "Количество"
    assert screen_text("Цены [ASSUMPTION] — уточняются по RFQ") == (
        "Цены [допущение] — уточняются по запросу цены"
    )
    assert screen_text("Poka-Yoke: запуск в цех после «замер»; Д3 [RED]") == (
        "Защита от ошибки: запуск в цех после «замер»; Д3 [нужна подпись инженера]"
    )
    assert screen_text("Примечание / Показатель Poka-Yoke") == "Примечание / защита от ошибки"
    assert screen_text("учтены в PKG_03") == "учтены в «Изделия и мебель»"
    assert screen_text("после замера окон (PKG_04_General_Works)") == (
        "после замера окон («Общестрой»)"
    )
    assert screen_text("(eh_table.csv → замер)") == "(таблица обмеров → замер)"
    assert screen_text("dream_home.ifc / brief.md [sketchup]") == "модель дома / задание [эскиз]"


WORKBOOK_MARKS = re.compile(
    r"RED ZONE|\[RED\]|ASSUMPTION|RFQ|PKG_\d|Poka-Yoke|\.csv|\.ifc|\.md\b|sketchup|\((?:SKU|Qty)\)"
)


def test_the_packages_of_the_object_show_no_workbook_marks() -> None:
    """The real workbooks and the budget note, as the package page and the budget show them."""
    import json

    from karkas_ai.glossary import screen_text
    from karkas_ai.services.revision_diff_service import get_package_bom_preview

    seen: list[str] = []
    for pkg in PACKAGE_NAMES:
        if not (REPO / "03_DELIVERABLES" / pkg / "04_BOM_Spec.xlsx").is_file():
            continue
        preview = get_package_bom_preview(REPO / "03_DELIVERABLES", pkg)
        for sheet in preview.sheets:
            texts = [sheet.name, *sheet.headers, *(c.display for row in sheet.rows for c in row)]
            seen += [f"{pkg}: {t}" for t in texts if WORKBOOK_MARKS.search(str(t))]
    summary = REPO / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json"
    if summary.is_file():
        for item in json.loads(summary.read_text("utf-8")).get("packages", []):
            note = screen_text(str(item.get("risk_note") or ""))
            seen += [f"budget: {note}"] if WORKBOOK_MARKS.search(note) else []
    assert seen == []
