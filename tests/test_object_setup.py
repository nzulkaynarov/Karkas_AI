"""A second object: folders, a passport, the plan of its house from a file, empty tables."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from karkas_ai.services import (
    base_plan,
    clashes,
    object_setup,
    object_takeoff,
    passport_service,
    release,
    section_files,
    sections,
)
from karkas_ai.services.eh_table_service import own_programs
from tests.test_object_plan import _measures

ROOT = Path(__file__).resolve().parents[1]
CAD = Path("/nowhere/python")  # the file is measured by a stand-in: no CAD runtime is asked


@pytest.fixture
def measured(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What the CAD runtime would hand over for the file: a hut of two rooms, then others."""
    queue: list[dict[str, Any]] = []
    monkeypatch.setattr(
        object_takeoff, "measure", lambda root, ifc, cad: queue.pop(0) if queue else _measures()
    )
    return queue


def _file(tmp_path: Path, name: str = "hut.ifc", text: str = "ISO-10303-21;") -> Path:
    path = tmp_path / "from_author" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _new(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    object_setup.folders(root)
    object_setup.passport(root, "Дом у реки", "DR-7", "ГИП")
    object_setup.tables(root)
    return root


def test_a_new_object_is_a_passport_a_plan_from_the_file_and_empty_tables(
    tmp_path: Path, measured: list[dict[str, Any]]
) -> None:
    root = _new(tmp_path)
    passport = passport_service.read_passport(root / "00_MASTER_CONTEXT")
    assert (passport.object_name, passport.project_code) == ("Дом у реки", "DR-7")
    assert "owner_name" in passport.tbd_fields  # the rest is filled in on the portal
    for section in sections.points():
        assert section_files.parse_csv((root / section.table).read_text("utf-8")) == []

    plan = object_setup.base(root, _file(tmp_path), CAD, "Баня")["plan"]
    assert (root / object_setup.BASE).read_text("utf-8") == "ISO-10303-21;"
    assert plan["name"] == "Баня" and plan["from_file"] == "dream_home.ifc"
    assert [r["name"] for r in base_plan.load(root)["rooms"]] == ["Помещение 1", "Помещение 2"]
    assert list(base_plan.load(root)["sources"]) == ["dream_home.ifc"]

    made = object_setup.files(root)
    given = root / "02_WORK_IN_PROGRESS/package_standard"
    assert {"План_дома.dxf", "ЭО_точки.xlsx", "ЭО_листы.pdf", "ВК_точки.xlsx"} <= set(made)
    assert all((given / name).is_file() for name in made)
    assert sections._named(plan, sections.HOUSE) == "Баня"  # the sheets are titled by the plan

    # the object lives without the pilot's programs, packages and file of the plot
    assert clashes.everywhere(root) == []
    assert not own_programs(root, "PKG_01_Electrical")
    first = release.make(root, "ГИП")
    assert first["number"] == 1 and first["packages"] == {}
    assert "01_BASE_GEOMETRY/dream_home.ifc" in {f["path"] for f in first["files"]}


def test_a_file_without_rooms_is_refused_and_nothing_is_left_of_it(
    tmp_path: Path, measured: list[dict[str, Any]]
) -> None:
    root = _new(tmp_path)
    measured.append({**_measures(), "plan": {"rooms": [], "walls": []}})
    with pytest.raises(object_setup.SetupError, match="не нашлось помещений"):
        object_setup.base(root, _file(tmp_path), CAD, "Баня")
    assert not (root / object_setup.BASE).exists()
    with pytest.raises(base_plan.BasePlanError):
        base_plan.load(root)
    with pytest.raises(object_setup.SetupError, match="Файла основы нет"):
        object_setup.base(root, tmp_path / "missing.ifc", CAD, "Баня")


def test_a_new_file_of_the_house_keeps_the_earlier_one(
    tmp_path: Path, measured: list[dict[str, Any]]
) -> None:
    root = _new(tmp_path)
    object_setup.base(root, _file(tmp_path), CAD, "Баня")
    again = object_setup.base(
        root, _file(tmp_path, "hut2.ifc", "ISO-10303-21; second"), CAD, "Баня"
    )
    assert (root / object_setup.BASE).read_text("utf-8") == "ISO-10303-21; second"
    assert Path(again["archived"]).read_text("utf-8") == "ISO-10303-21;"
    # a file that does not read leaves the house on the file its plan was read from
    measured.append({**_measures(), "plan": {"rooms": []}})
    with pytest.raises(object_setup.SetupError):
        object_setup.base(root, _file(tmp_path, "bad.ifc", "broken"), CAD, "Баня")
    assert (root / object_setup.BASE).read_text("utf-8") == "ISO-10303-21; second"


def test_the_house_of_an_object_is_counted_by_its_own_rules(tmp_path: Path) -> None:
    root = _new(tmp_path)
    shared = sections.by_key("electrics", root)
    assert isinstance(shared, sections.Section)
    # no file: the shared rules, without what the first house buys beside its table
    assert set(shared.said()) == {"$comment"}
    own = {"number": 3, "words": {"of_building": "бани"}}
    rules = root / sections.ELECTRICS.table.with_name("eo_rules.json")
    rules.write_text(json.dumps(own, ensure_ascii=False), encoding="utf-8")
    section = sections.by_key("electrics", root)
    assert isinstance(section, sections.Section)
    assert section.key == "electrics" and section.said() == own
    assert sections.parts(root)[0].said() == own  # type: ignore[union-attr]
    assert sections.by_key("electrics").said() == {}  # nothing of it reaches another object
    assert sections.by_key("water", root) is sections.WATER


def test_only_the_pilot_counts_its_packages_by_programs_of_its_own(tmp_path: Path) -> None:
    assert not own_programs(tmp_path, "PKG_02_MEP_HVAC")
    assert not own_programs(ROOT, "PKG_99_Unknown")
    assert own_programs(ROOT, "PKG_01_Electrical")


def test_the_budget_names_the_object_by_its_passport(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT))
    from scripts.build_master_budget import _object, _object_name

    assert _object(tmp_path) == ("Объект", "")
    root = _new(tmp_path)
    assert _object_name(root) == "Дом у реки (DR-7)"
    object_setup.passport(root, "Дом у реки (первая очередь: баня)", "DR-7", "ГИП")
    assert _object_name(root) == "Дом у реки (DR-7)"


def test_the_plan_tab_draws_a_house_that_came_as_a_file(
    tmp_path: Path, measured: list[dict[str, Any]]
) -> None:
    root = _new(tmp_path)
    assert base_plan.file_names(root) == ()  # no plan yet: nothing to give out
    plan = object_setup.base(root, _file(tmp_path), CAD, "Баня у реки")["plan"]
    drawn = base_plan.as_section(plan)
    assert drawn["bounds_mm"] == [-200, -200, 4200, 3200]
    assert [r["name"] for r in drawn["rooms"]] == ["Помещение 1", "Помещение 2"]
    assert drawn["rooms"][0]["bounds"] == [0, 0, 2000, 3000]
    assert drawn["openings"] == [
        {"name": "Дверь входная", "bbox": [500, -200, 1400, 0], "kind": "IfcDoor", "mark": "Д1"}
    ]
    assert drawn["wall_polys"][0]["ext"] and drawn["passages"] == []
    # the house's own file is given out under the house's name
    assert base_plan.file_names(root) == ("Баня_у_реки.ifc",)
    assert "Баня_у_реки.ifc" in object_setup.files(root)
    assert base_plan.given_file({"name": "Старый дом"}) == ""  # a house built from a table


def test_a_new_file_of_such_a_house_comes_back_like_any_return(
    tmp_path: Path, measured: list[dict[str, Any]]
) -> None:
    from karkas_ai.services import base_return
    from tests.test_object_plan import _room

    root = _new(tmp_path)
    object_setup.base(root, _file(tmp_path), CAD, "Баня")
    object_setup.files(root)
    grown = _measures()
    grown["plan"]["rooms"] = [_room(1, [0, 0, 2000, 3600]), _room(2, [2100, 0, 4000, 3000])]
    measured.append(grown)
    record = base_return.accept(root, CAD, "hut_2.ifc", b"ISO-10303-21; second", "Автор")
    assert record["house_file"] and record["differs"] and record["number"] == 1
    assert (root / object_setup.BASE).read_text("utf-8") == "ISO-10303-21;"  # nothing changed
    parts = {p["key"]: p["lines"] for p in base_return.sections(record)}
    assert parts["changed"] == ["Помещение 1: 2000 × 3000 → 2000 × 3600 мм в чистоте."]
    assert base_return.writes_anything(record) and base_return.is_current(root, record)

    measured.append(grown)
    done = base_return.apply(root, CAD, CAD, "", 1, "ГИП")
    assert done == {"packages_rebuilt": [], "points_off": []}
    assert (root / object_setup.BASE).read_text("utf-8") == "ISO-10303-21; second"
    assert base_plan.load(root)["rooms"][0]["rect"] == [0, 0, 2000, 3600]
    assert base_return.load(root, 1)["applied"]["by"] == "ГИП"
    given = root / "02_WORK_IN_PROGRESS/package_standard/Баня.ifc"
    assert given.read_text("utf-8") == "ISO-10303-21; second"

    # the same file again changes nothing; a file that does not read is refused at the door
    measured.append(grown)
    same = base_return.accept(root, CAD, "hut_2.ifc", b"ISO-10303-21; second", "Автор")
    assert not same["differs"] and not base_return.writes_anything(same)
    with pytest.raises(base_return.BaseReturnError, match="тот же файл"):
        base_return.apply(root, CAD, CAD, "", same["number"], "ГИП")
    measured.append({**_measures(), "plan": {"rooms": [], "note": "В файле нет стен."}})
    bad = base_return.accept(root, CAD, "empty.ifc", b"ISO-10303-21; third", "Автор")
    assert [c["text"] for c in bad["checks"] if not c["ok"]] == ["В файле нет стен."]
    with pytest.raises(base_return.BaseReturnError, match="не прошёл приём"):
        base_return.apply(root, CAD, CAD, "", bad["number"], "ГИП")
