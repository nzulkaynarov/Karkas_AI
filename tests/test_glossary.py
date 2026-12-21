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
