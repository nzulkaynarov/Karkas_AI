"""A contractor's package counted from the tables of its sections, for any object."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from karkas_ai.services import (
    base_plan,
    electrical,
    object_setup,
    package_bom,
    section_cost,
    section_files,
    sections,
)
from karkas_ai.services.release import bom_lines
from scripts.build_master_budget import build_master_budget
from scripts.verify_bom import verify_bom_workbook
from tests.test_object_plan import _measures

ROOT = Path(__file__).resolve().parent.parent
URL = "http://portal.test/status"


def _object(root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A new object with a small house and four electrical points in its table."""
    from karkas_ai.services import object_takeoff

    (root / "templates").symlink_to(ROOT / "templates")
    monkeypatch.setattr(object_takeoff, "measure", lambda root, ifc, cad: _measures())
    ifc = root / "author.ifc"
    ifc.write_bytes(b"ISO-10303-21; a house")
    object_setup.folders(root)
    object_setup.passport(root, "Дом у реки", "RIV-7", "ГИП")
    object_setup.tables(root)
    object_setup.base(root, ifc, Path("python"), "Дом у реки")
    room = base_plan.load(root)["rooms"][0]["name"]
    table = root / sections.ELECTRICS.table
    # the object's own assumed prices: without a price table its lines carry no sum
    shutil.copy(ROOT / sections.ELECTRICS.prices, root / sections.ELECTRICS.prices)
    table.write_text(
        section_files.rows_csv(
            [
                section_files.Row(1, room, "panel", "юг", along=500, height=1400),
                section_files.Row(2, room, "socket_1", "юг", along=1500, height=300, line="sock"),
                section_files.Row(3, room, "socket_1", "север", along=900, height=300, line="sock"),
                section_files.Row(4, room, "switch_1", "запад", along=300, height=900),
            ]
        ),
        encoding="utf-8",
    )
    return root


def _keys() -> tuple[str, str, str, str]:
    """A panel, a socket, a switch and a socket line the electrical catalog really has."""
    catalog, lines = sections.ELECTRICS.catalog(), sections.ELECTRICS.lines()
    panel = next(k for k, v in catalog.items() if "щит" in str(v.get("name", "")).lower())
    socket = next(k for k, v in catalog.items() if "розетка" in str(v.get("name", "")).lower())
    switch = next(k for k, v in catalog.items() if "выключатель" in str(v.get("name", "")).lower())
    line = next(k for k, v in lines.items() if "розет" in str(v).lower())
    return panel, socket, switch, line


@pytest.fixture
def new_object(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = _object(tmp_path, monkeypatch)
    panel, socket, switch, line = _keys()
    text = (root / sections.ELECTRICS.table).read_text(encoding="utf-8")
    text = text.replace(";panel;", f";{panel};").replace(";socket_1;", f";{socket};")
    text = text.replace(";switch_1;", f";{switch};").replace(";sock;", f";{line};")
    (root / sections.ELECTRICS.table).write_text(text, encoding="utf-8")
    return root


def test_a_package_is_made_from_the_table_alone(new_object: Path) -> None:
    made = package_bom.rebuild(new_object, URL)

    assert made == ["PKG_01_Electrical (v1.0)"]
    folder = new_object / "03_DELIVERABLES/PKG_01_Electrical"
    names = sorted(p.name for p in folder.iterdir() if p.is_file())
    assert names == [
        "01_TZ_and_RFQ_v1.0.pdf",
        "02_Drawings_v1.0.pdf",
        "03_Schematics_Bindings_v1.0.pdf",
        "04_BOM_Spec.xlsx",
        "package_meta.json",
    ]
    assert verify_bom_workbook(folder / "04_BOM_Spec.xlsx").ok
    lines = bom_lines(folder / "04_BOM_Spec.xlsx")
    assert lines and all(line["qty"] > 0 for line in lines)
    book = load_workbook(folder / "04_BOM_Spec.xlsx")
    assert book.worksheets[0]["H2"].value == "=F2*G2"  # the sum stays a live formula
    task = "".join(
        page.extract_text() for page in PdfReader(folder / "01_TZ_and_RFQ_v1.0.pdf").pages
    )
    assert "Дом у реки (RIV-7)" in task and "инженер" in task
    meta = json.loads((folder / "package_meta.json").read_text(encoding="utf-8"))
    assert meta["draft_version"] == "v1.0" and "eo_points.csv" in meta["sources"]


def test_the_budget_takes_the_money_of_such_a_package_from_its_list(new_object: Path) -> None:
    package_bom.rebuild(new_object, URL)

    summary = json.loads(
        (new_object / "04_BUDGET_AND_PROCUREMENT/budget_summary.json").read_text(encoding="utf-8")
    )
    row = next(p for p in summary["packages"] if p["pkg"] == "PKG_01_Electrical")
    counted = package_bom.money(package_bom.parts(new_object, "PKG_01_Electrical"))
    assert counted > 0 and row["total_usd"] == counted
    assert summary["subtotal_usd"] == counted  # nothing of another house's programs
    assert "28 кВт" not in json.dumps(summary, ensure_ascii=False)
    assert build_master_budget(new_object)["grand_total_usd"] == summary["grand_total_usd"]


def test_the_next_build_is_the_next_version_and_an_empty_table_makes_nothing(
    new_object: Path,
) -> None:
    package_bom.rebuild(new_object, URL)
    assert package_bom.rebuild(new_object, URL, only="PKG_01_Electrical") == [
        "PKG_01_Electrical (v1.1)"
    ]
    assert package_bom.rebuild(new_object, URL, only="PKG_02_MEP_HVAC") == []  # no water rows
    assert not (new_object / "03_DELIVERABLES/PKG_02_MEP_HVAC").exists()


def test_the_pilot_keeps_its_programs_and_its_data_sections_stay_out() -> None:
    low = {"package": "PKG_01_Electrical"}

    class Part:
        package = ""
        object = ""
        data = low

    assert package_bom.of(ROOT, Part) == ""  # counted there by the pilot's own programs
    assert package_bom.of(ROOT, sections.ELECTRICS) == "PKG_01_Electrical"
    assert package_bom.from_tables(ROOT, sections.ELECTRICS) == ""


def test_a_section_of_data_goes_into_the_package_its_record_names(
    new_object: Path, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    record = json.loads((ROOT / "templates/sections/parts/low.json").read_text(encoding="utf-8"))
    kept = tmp_path_factory.mktemp("parts")
    (kept / "templates/sections/parts").mkdir(parents=True)
    (kept / "templates/sections/parts/low.json").write_text(
        json.dumps({**record, "package": "PKG_01_Electrical"}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(sections, "_ROOT", kept)  # a record that names «Электрика»
    low = next(s for s in sections.kept() if s.key == "low")
    assert package_bom.of(new_object, low) == "PKG_01_Electrical"
    assert low.table in package_bom.tables(new_object, "PKG_01_Electrical")
    device = next(iter(low.catalog()))
    room = base_plan.load(new_object)["rooms"][0]["name"]
    (new_object / low.table).write_text(
        section_files.rows_csv([section_files.Row(1, room, device, "юг", along=800, height=300)]),
        encoding="utf-8",
    )

    package_bom.rebuild(new_object, URL)

    found = package_bom.parts(new_object, "PKG_01_Electrical")
    assert [part.section.key for part in found] == ["electrics", "low"]
    pages = PdfReader(
        io.BytesIO(
            (
                new_object / "03_DELIVERABLES/PKG_01_Electrical/03_Schematics_Bindings_v1.0.pdf"
            ).read_bytes()
        )
    ).pages
    text = "".join(page.extract_text() for page in pages)
    assert "СС_001" in text and "ЭО_001" in text


def test_a_new_house_does_not_buy_what_the_first_house_keeps_in_the_shared_rules(
    new_object: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = {
        line.name
        for part in package_bom.parts(new_object, "PKG_01_Electrical")
        for line in part.lines
    }
    shared = {str(row["name"]) for row in electrical.rules()["purchase"]}
    assert shared and not names & {n for n in shared if "Щит" in n or "Камера" in n}
    assert all(
        not line.later
        for p in package_bom.parts(new_object, "PKG_01_Electrical")
        for line in p.lines
    )

    # a section of data: the rows its table cannot count are the object's own, where it has them
    record = json.loads((ROOT / "templates/sections/parts/low.json").read_text(encoding="utf-8"))
    record["purchase"] = [{"name": "Запись: общий ряд", "quantity": 2, "price": 10}]
    kept = tmp_path_factory.mktemp("parts")
    (kept / "templates/sections/parts").mkdir(parents=True)
    (kept / "templates/sections/parts/low.json").write_text(
        json.dumps(record, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(sections, "_ROOT", kept)
    low = sections.by_key("low", new_object)
    plan = base_plan.load(new_object)
    assert [x.name for x in section_cost.lines(new_object, low, plan, [])] == ["Запись: общий ряд"]
    rules = new_object / low.table.with_name("ss_rules.json")
    rules.write_text(
        json.dumps({"purchase": [{"name": "Свой ряд объекта", "quantity": 1, "price": 5}]}),
        encoding="utf-8",
    )
    low = sections.by_key("low", new_object)
    assert [x.name for x in section_cost.lines(new_object, low, plan, [])] == ["Свой ряд объекта"]

    # a section of code other than the electrics: the house's own rules add their rows too
    water = sections.by_key("water", new_object)
    assert "Свой ряд воды" not in [x.name for x in section_cost.lines(new_object, water, plan, [])]
    (new_object / water.table.with_name("vk_rules.json")).write_text(
        json.dumps({"purchase": [{"name": "Свой ряд воды", "quantity": 3, "price": 2}]}),
        encoding="utf-8",
    )
    water = sections.by_key("water", new_object)
    assert [
        (x.name, x.quantity, x.price) for x in section_cost.lines(new_object, water, plan, [])
    ] == [("Свой ряд воды", 3.0, 2.0)]
