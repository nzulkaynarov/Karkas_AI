"""The builder's work on a house that stands: the work ahead is counted, the built is not."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from karkas_ai.services import ceilings, general_works, section_files, sections
from karkas_ai.services.base_plan import PLAN
from karkas_ai.services.general_works import AHEAD, BUILT, UNSAID, GeneralWorksError
from karkas_ai.services.site_freshness import package_sources, readers, stale_packages
from tests.test_ceilings import LIGHTS, ROWS
from tests.test_section_return import HOUSE

ROOT = Path(__file__).resolve().parents[1]
PKG = "PKG_04_General_Works"
HEAD = ";".join(general_works.COLUMNS) + "\n"
TABLE = (
    HEAD
    + "ST-03;Перегородки из гипсокартона;м²;перегородки ГКЛ;28;впереди;\n"
    + "FL-01;Пол;м²;пол в чистоте;42;не сказано;Не сказано, уложен ли\n"
    + "ST-01;Кладка;м³;51,84;85;построено;Дом достроен\n"
)


def _plan() -> dict[str, Any]:
    """The house of the other tests with a plasterboard partition 3 m long and a door in it."""
    door = {"name": "D", "kind": "door", "width": 900.0, "sill": 0.0, "height": 2100.0}
    wall = {"name": "P", "kind": "перегородка ГКЛ", "rect": [0, 0, 3000, 120], "openings": [door]}
    return {**HOUSE, "ceiling": 2700, "walls": [*HOUSE["walls"], wall]}


def test_a_quantity_left_to_the_model_is_counted_from_the_plan() -> None:
    works = {w.code: w for w in general_works.parse_csv(TABLE, _plan())}
    assert works["ST-03"].qty == round(3.0 * 2.7 - 0.9 * 2.1, 1)  # floor to slab, less the door
    assert works["FL-01"].qty == round(sum(r["area_m2"] for r in HOUSE["rooms"]), 1)
    assert works["ST-01"].qty == 51.84
    assert works["ST-03"].money == round(works["ST-03"].qty * 28, 2)


def test_what_is_built_is_never_counted_and_the_unsaid_stays() -> None:
    works = general_works.parse_csv(TABLE, _plan())
    assert [w.state for w in works] == [AHEAD, UNSAID, BUILT]
    assert [w.code for w in general_works.counted(works)] == ["ST-03", "FL-01"]
    assert [w.code for w in general_works.built(works)] == ["ST-01"]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("работа;ед\n", "Первая строка"),
        (HEAD + "A;Работа;м²;1;1;готово;\n", "состояние «готово»"),
        (HEAD + "A;Работа;м²;много;1;впереди;\n", "количество «много» не число"),
        (HEAD + "A;Работа;м²;1;1;впереди;\nA;Ещё;м²;1;1;впереди;\n", "позиция повторяется"),
    ],
)
def test_a_table_that_cannot_be_read_says_what_to_put_right(text: str, said: str) -> None:
    with pytest.raises(GeneralWorksError, match=said):
        general_works.parse_csv(text, _plan())


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for path, text in (
        (PLAN, json.dumps(_plan())),
        (sections.ELECTRICS.table, section_files.rows_csv(LIGHTS)),
        (ceilings.TABLE, ceilings.rows_csv(ROWS)),
        (general_works.TABLE, TABLE),
        (general_works.PRICES, json.dumps({"$comment": "x", "Подвес прямой": 0.5})),
    ):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    return tmp_path


def test_the_ceilings_come_from_their_own_table(repo: Path) -> None:
    works = general_works.load(repo)
    lines = [w for w in works if w.code.startswith("ПТ-")]
    count = ceilings.materials(ceilings.load(repo))
    assert [(w.name, w.unit, w.qty) for w in lines] == [(n, u, float(q)) for n, u, q in count]
    assert {w.state for w in lines} == {AHEAD}
    priced = next(w for w in lines if w.name == "Подвес прямой")
    assert priced.price == 0.5 and "допущение" in priced.note
    bare = next(w for w in lines if w.name != "Подвес прямой")
    assert bare.price == 0 and "называет поставщик" in bare.note
    assert [w.code for w in works if not w.code.startswith("ПТ-")] == ["ST-03", "FL-01", "ST-01"]
    # a ceiling row changed: the list changes by itself
    low = [ceilings.Ceiling(ROWS[0].room, "slab"), ROWS[1]]
    (repo / ceilings.TABLE).write_text(ceilings.rows_csv(low), encoding="utf-8")
    assert "Окраска потолка по плите" in {w.name for w in general_works.load(repo)}


def test_the_package_is_stale_when_any_table_it_reads_changes(repo: Path) -> None:
    base = repo / "01_BASE_GEOMETRY"
    base.mkdir()
    (base / "dream_home.ifc").write_text("house", encoding="utf-8")
    meta = repo / "03_DELIVERABLES" / PKG / "package_meta.json"
    meta.parent.mkdir(parents=True)
    for table in (ceilings.TABLE, general_works.TABLE, sections.ELECTRICS.table):
        meta.write_text(json.dumps({"sources": package_sources(repo, PKG)}), encoding="utf-8")
        assert stale_packages(repo) == []
        (repo / table).write_text((repo / table).read_text(encoding="utf-8") + "\n", "utf-8")
        assert stale_packages(repo) == [PKG], table


def test_a_change_of_the_electrical_table_rebuilds_the_builders_package_too() -> None:
    assert readers("PKG_01_Electrical") == [PKG]  # its lights are on the ceiling sheets
    assert readers(PKG) == []
    assert readers("PKG_02_MEP_HVAC") == []
    assert sections.CEILINGS.package == PKG


def test_the_objects_table_reads_and_every_ceiling_material_has_a_price() -> None:
    text = (ROOT / general_works.TABLE).read_text(encoding="utf-8")
    works = general_works.parse_csv(text, _plan())
    # every row has a state of the three; the owner has said of each whether it is done
    assert {AHEAD, BUILT} <= {w.state for w in works} <= {AHEAD, UNSAID, BUILT}
    assert not [w.code for w in works if w.code.startswith("OP-")]  # openings: fabrication's
    prices = json.loads((ROOT / general_works.PRICES).read_text(encoding="utf-8"))
    ref = ceilings.reference()
    names = {
        n for kind in ref["types"].values() for part in ("per_m2", "per_m") for n in kind[part]
    }
    names |= {str(v) for v in ref["extras"].values()}
    assert sorted(names - set(prices)) == []


@pytest.mark.parametrize(
    ("only", "built"),
    [
        ("PKG_04_General_Works", ["PKG_04_General_Works"]),  # a ceilings return
        ("PKG_01_Electrical", ["PKG_04_General_Works", "PKG_01_Electrical"]),  # the lights moved
        ("PKG_02_MEP_HVAC", ["PKG_02_MEP_HVAC"]),
        ("", ["PKG_01_Electrical", "PKG_02_MEP_HVAC"]),  # packages alone, the house untouched
    ],
)
def test_a_return_rebuilds_its_package_and_those_that_read_its_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only: str, built: list[str]
) -> None:
    from karkas_ai.services import eh_table_service

    water = tmp_path / "02_WORK_IN_PROGRESS" / "D03_MEP_HVAC_Plumbing"
    water.mkdir(parents=True)
    for name in ("calc_mep_yangibazar.py", "build_pkg02_yangibazar.py"):
        (water / name).write_text("", encoding="utf-8")
    made: list[str] = []
    monkeypatch.setattr(eh_table_service.subprocess, "run", lambda *a, **kw: None)
    monkeypatch.setattr(eh_table_service, "build_package_pdfs", lambda **kw: made.append(kw["pkg"]))
    out = eh_table_service._refresh_eh_derived_artifacts_unlocked(
        tmp_path, Path("no-freecad"), Path("no-blender"), "http://s",
        packages_only=True, only_package=only,
    )  # fmt: skip
    assert made == built
    assert [x.split(" ")[0] for x in out["packages_rebuilt"]] == built
