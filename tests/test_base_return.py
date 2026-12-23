"""A base file returned from a person's editor: what changed, in words and in table rows."""

from __future__ import annotations

import copy
import hashlib
import re
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import base_export, base_plan, base_return
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS
from tests.test_proposals import FOREMAN_TOKEN

REPO = Path(__file__).resolve().parents[1]
CAD_PYTHON = Path("/data/luna-cad/runtime/freecad/usr/bin/python")
needs_cad = pytest.mark.skipif(not CAD_PYTHON.is_file(), reason="needs the CAD runtime Python")

TABLE = {
    "W1": {"тип": "несущая", "координата": "0"},
    "P1": {"тип": "перегородка ГКЛ", "координата": "4060"},
    "P1_Opening_01": {
        "привязка": "1000", "ширина": "900", "высота": "2100", "низ": "0", "элемент": "D1",
    },
    "W1_Opening_01": {
        "привязка": "500", "ширина": "800", "высота": "2400", "низ": "0", "элемент": "D2",
    },
}  # fmt: skip
PLAN = {
    "rooms": [
        {"number": 1, "name": "Детская", "rect": [400, 400, 5000, 4000], "area_m2": 16.56},
        {"number": 2, "name": "Холл", "rect": [400, 4120, 5000, 6000], "area_m2": 8.65},
    ]
}


def _base() -> dict[str, Any]:
    """Two rooms: an outer wall with a door over a footing, a partition with a door, a floor."""
    return {
        "schema": "IFC4",
        "program": "",
        "elements": [
            {
                "cls": "IfcWall", "name": "W1", "box": [0, 0, 500, 5400, 400, 3500],
                "along": "x", "holes": [[900, 1700, 500, 2900]],
            },
            {
                "cls": "IfcWall", "name": "P1", "box": [400, 4000, 500, 5000, 4120, 3500],
                "along": "x", "holes": [[1400, 2300, 500, 2600]],
            },
            {"cls": "IfcDoor", "name": "D1", "box": [1400, 4040, 500, 2300, 4080, 2600]},
            {"cls": "IfcDoor", "name": "D2", "box": [900, 180, 500, 1700, 220, 2900]},
            {
                "cls": "IfcFooting", "name": "F1", "box": [-40, -40, -1000, 5440, 440, 500],
                "along": "x", "holes": [],
            },
            {
                "cls": "IfcSlab", "name": "S1", "box": [400, 400, 200, 5000, 6000, 500],
                "parts": [[400, 400, 200, 5000, 4000, 500], [400, 4120, 200, 5000, 6000, 500]],
            },
            {
                "cls": "IfcOpeningElement", "name": "P1_Opening_01",
                "box": [1400, 4000, 500, 2300, 4120, 2600],
            },
            {"cls": "IfcSpace", "name": "Space_01", "box": [400, 400, 500, 5000, 4000, 3200]},
            {"cls": "IfcBuildingStorey", "name": "E1"},
        ],
    }  # fmt: skip


def _returned(base: dict[str, Any]) -> dict[str, Any]:
    """The same house as an editor returns it: no opening and space volumes, its own extras."""
    out = copy.deepcopy(base)
    out["program"] = "SketchUp"
    out["elements"] = [
        e for e in out["elements"] if e["cls"] not in ("IfcOpeningElement", "IfcSpace")
    ]
    out["elements"].append(
        {"cls": "IfcBuildingElementProxy", "name": "Undefined", "box": [0, 0, 0, 10, 10, 10]}
    )
    return out


def _el(reading: dict[str, Any], name: str) -> dict[str, Any]:
    return next(e for e in reading["elements"] if e["name"] == name)


def _change(difference: dict[str, Any], name: str) -> dict[str, Any]:
    return next(c for c in difference["changes"] if c["name"] == name)


def test_a_file_returned_unchanged_has_no_changes_and_passes_the_checks() -> None:
    base = _base()
    difference = base_return.compare(base, _returned(base), TABLE, PLAN)
    assert difference["changes"] == [] and difference["missing"] == []
    assert all(c["ok"] for c in difference["checks"])
    # what an editor does not return, and what it adds, is said but is no change
    assert difference["derived_absent"] == {"openings": 1, "spaces": 1}
    assert difference["outside"] == [{"name": "Undefined", "count": 1}]
    assert "Отличий от основы нет" in base_return.text(difference)


def test_a_moved_partition_and_its_door_become_rows_of_the_table() -> None:
    base = _base()
    new = _returned(base)
    wall, door = _el(new, "P1"), _el(new, "D1")
    wall["box"][1] += 100  # the partition goes 100 mm north
    wall["box"][4] += 100
    door["box"][1] += 100
    door["box"][4] += 100
    door["box"][0] -= 200  # and its door 200 mm west, the hole with it
    door["box"][3] -= 200
    wall["holes"] = [[1200, 2100, 500, 2600]]
    difference = base_return.compare(base, new, TABLE, PLAN)
    moved = _change(difference, "P1")
    assert moved["title"] == "Перегородка P1 — Детская, Холл"
    assert moved["lines"] == ["Сдвиг на 100 мм к северу."]
    assert moved["table"] == [{"record": "P1", "field": "координата", "was": "4060", "now": "4160"}]
    opened = _change(difference, "D1")
    assert opened["title"] == "Дверь D1 — Детская, Холл"
    assert opened["lines"] == [
        "Сдвиг вдоль стены на 200 мм к западу.",
        "Отверстие в стене P1 перенесено туда же.",
    ]
    assert opened["table"] == [
        {"record": "P1_Opening_01", "field": "привязка", "was": "1000", "now": "800"}
    ]


def test_a_door_moved_without_its_hole_is_said() -> None:
    base = _base()
    new = _returned(base)
    door = _el(new, "D1")
    door["box"][0] += 1500
    door["box"][3] += 1500
    lines = _change(base_return.compare(base, new, TABLE, PLAN), "D1")["lines"]
    assert "В стене P1 под этим местом нет отверстия." in lines


def test_a_lowered_door_a_notch_under_it_and_a_lowered_floor() -> None:
    base = _base()
    new = _returned(base)
    door = _el(new, "D2")
    door["box"][2] -= 300  # the door goes 300 mm down, its size kept
    door["box"][5] -= 300
    _el(new, "W1")["holes"] = [[900, 1700, 500, 3000]]  # and the hole above it grows
    _el(new, "F1")["holes"] = [[900, 1700, 200, 500]]
    _el(new, "S1")["parts"][0] = [400, 400, -200, 5000, 4000, 100]
    difference = base_return.compare(base, new, TABLE, PLAN)
    lowered = _change(difference, "D2")
    assert lowered["lines"][0] == "Низ ниже на 300 мм."
    assert "свободное отверстие 800 × 400 мм" in lowered["lines"][1]
    assert lowered["table"] == [
        {"record": "W1_Opening_01", "field": "низ", "was": "0", "now": "-300"}
    ]
    assert "низ 2100 мм от пола" in lowered["needs"][0]
    notch = _change(difference, "F1")
    assert notch["lines"][0] == "Вырез 800 × 300 мм сверху под D2."
    assert "сделает его сама" in notch["lines"][1]
    assert notch["table"] == [] and notch["needs"] == []
    floor = _change(difference, "S1")
    assert floor["lines"] == [
        "Пол в помещении «Детская»: верх ниже на 400 мм, толщина была 300 мм, стала 300 мм."
    ]
    assert floor["needs"] == [] and floor["table"] == [
        {"record": "EH_E1_Space_01", "field": "уровень пола", "was": "0", "now": "-400"}
    ]
    # the free hole above the door is offered as a window of its own, written only on a yes
    offered = {r["field"]: r["now"] for r in lowered["new_opening"]}
    assert offered == {
        "привязка": "500", "ширина": "800", "высота": "400", "низ": "2100",
        "заполнение": "окно", "элемент": "W1_Window_01",
    }  # fmt: skip
    assert {r["record"] for r in lowered["new_opening"]} == {"W1_Opening_02"}


def test_plain_names_are_read_back_as_the_base_s_own() -> None:
    base = {
        "elements": [
            {"cls": "IfcWall", "name": "EH_E1_Wall_04", "gid": "a", "box": [0, 0, 0, 9, 1, 3]},
            {"cls": "IfcDoor", "name": "EH_E1_Door_03", "gid": "b", "box": [1, 0, 0, 2, 1, 2]},
            {"cls": "IfcSlab", "name": "EH_E1_Slab_01", "gid": "c", "box": [0, 0, 0, 9, 9, 1]},
        ]
    }
    returned = {
        "elements": [
            # renamed by the person, known by its id; the id lost, known by the name
            {"cls": "IfcWall", "name": "моя стена", "gid": "a", "box": [0, 0, 0, 9, 1, 3]},
            {"cls": "IfcDoor", "name": "Дверь 03 · Котельная — улица", "box": [1, 0, 0, 2, 1, 2]},
            # the floor comes in pieces, one lowered
            {"cls": "IfcSlab", "name": "Пол 01 · Кухня", "gid": "x", "box": [0, 0, 0, 4, 9, 1]},
            {"cls": "IfcSlab", "name": "Пол 02 · Холл", "gid": "y", "box": [5, 0, -2, 9, 9, 0]},
            # a copy of the wall is not the wall
            {"cls": "IfcWall", "name": "EH_E1_Wall_04 №2", "gid": "a", "box": [0, 5, 0, 9, 6, 3]},
        ]
    }  # fmt: skip
    read = {e["name"]: e for e in base_return._as_base(returned, base)["elements"]}
    assert set(read) == {
        "EH_E1_Wall_04", "EH_E1_Door_03", "EH_E1_Slab_01", "EH_E1_Wall_04 №2",
    }  # fmt: skip
    assert read["EH_E1_Slab_01"]["box"] == [0, 0, -2, 9, 9, 1]
    assert len(read["EH_E1_Slab_01"]["parts"]) == 2


def test_an_element_is_called_as_in_the_file_the_person_has() -> None:
    names = ["EH_E1_Door_03", "EH_R_Wall_02", "EH_E1_Slab_02", "EH_E1_Slab_01", "P1"]
    assert [base_return.said(n) for n in names] == [
        "Дверь 03", "Стенка под кровлей 02", "Перекрытие", "Пол", "P1",
    ]  # fmt: skip


def test_rows_go_into_the_table_beside_their_kin(tmp_path: Path) -> None:
    path = tmp_path / "eh_table.csv"
    path.write_text(
        "запись;поле;значение;статус;источник;примечание\n"
        "W1;координата;0;обмер;LiDAR;от угла\n\n"
        "W1_Opening_01;низ;0;обмер;LiDAR;\n\n"
        "W2;координата;900;обмер;LiDAR;\n",
        "utf-8",
    )
    base_return._rewrite(
        path,
        [
            {"record": "W1", "field": "координата", "was": "0", "now": "50"},
            {"record": "W1_Opening_02", "field": "низ", "was": "", "now": "2100"},
            {"record": "EH_E1_Space_06", "field": "уровень пола", "was": "0", "now": "-400"},
        ],
        "возврат 1",
    )
    assert path.read_text("utf-8").splitlines()[1:] == [
        "W1;координата;50;решение;возврат 1;было 0", "",
        "W1_Opening_01;низ;0;обмер;LiDAR;", "",
        "W1_Opening_02;низ;2100;решение;возврат 1;", "",
        "W2;координата;900;обмер;LiDAR;", "",
        "EH_E1_Space_06;уровень пола;-400;решение;возврат 1;",
    ]  # fmt: skip


def test_a_return_is_applied_once_and_only_to_the_base_it_was_compared_with(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / base_return.BASE
    base.parent.mkdir(parents=True)
    base.write_text("ISO-10303-21; 1", "utf-8")
    table = tmp_path / base_return.TABLE
    table.parent.mkdir(parents=True)
    table.write_text(
        "запись;поле;значение;статус;источник;примечание\nP1;координата;1;;;\n", "utf-8"
    )
    row = {"record": "P1", "field": "координата", "was": "1", "now": "2"}
    record = {
        "number": 1, "file": "дом.ifc", "at": "2026-12-23T08:00:00+00:00",
        "base_sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
        "changes": [{"table": [row], "new_opening": []}],
    }  # fmt: skip
    folder = tmp_path / base_return.RETURNS / "1"
    folder.mkdir(parents=True)
    base_return._store(tmp_path, record)

    def rebuild(**kw: Any) -> dict[str, Any]:
        kw["before_rebuild"]()
        base.write_text("ISO-10303-21; 2", "utf-8")
        return {"packages_rebuilt": []}

    monkeypatch.setattr(base_return, "refresh_eh_derived_artifacts", rebuild)
    args = (tmp_path, Path("fc"), Path("bl"), "http://localhost", 1, "ГИП")
    base_return.apply(*args)
    assert "P1;координата;2;решение;" in table.read_text("utf-8")
    assert base_return.load(tmp_path, 1)["applied"]["rows"] == [row]
    with pytest.raises(base_return.BaseReturnError, match="уже внесён"):
        base_return.apply(*args)
    base_return._store(tmp_path, record)  # not applied, and the base is another one by now
    with pytest.raises(base_return.BaseReturnError, match="Основа с тех пор изменилась"):
        base_return.apply(*args)


def test_the_plot_around_the_house_is_compared_object_by_object() -> None:
    base = {"elements": [{"cls": "IfcWall", "name": "EH_E1_Wall_01", "gid": "h", "box": [0] * 6}]}
    wall = {"cls": "IfcWall", "name": "Стена 01 · наружная, юг", "gid": "h", "box": [0] * 6}
    floor = {"cls": "IfcSlab", "name": "Пол 01 · Кухня", "gid": "f", "box": [0] * 6}

    def thing(name: str, gid: str, *box: int) -> dict[str, Any]:
        return {"cls": "IfcBuildingElementProxy", "name": name, "gid": gid, "box": list(box)}

    given = {
        "elements": [
            wall, floor,
            thing("Дерево 01", "t1", 0, 0, 0, 100, 100, 300),
            thing("Бассейн", "p", 0, 0, 0, 3500, 7000, 100),
            thing("Скамья", "s", 0, 0, 0, 50, 50, 50),
            thing("Балка", "b", 0, 0, 0, 10, 10, 10),
        ]
    }  # fmt: skip
    returned = {
        "elements": [
            wall, floor,
            thing("Дерево 01", "t1", 500, 0, 0, 600, 100, 300),  # moved, and a copy of it beside
            thing("Дерево 01", "t1", 5000, 0, 0, 5100, 100, 300),
            thing("Бассейн", "new id", 0, 0, 0, 4000, 8000, 100),  # its id lost
            thing("Балка", "b", 0, 0, 0, 10, 10, 10),
            thing("Undefined", "u", 0, 0, 0, 1, 1, 1),
        ]
    }  # fmt: skip
    rest, stood, stands = base_return._split_plot(returned, base, given)
    assert [e["name"] for e in rest["elements"]] == [wall["name"], floor["name"], "Undefined"]
    plot = base_return.compare_plot(stood, stands)
    assert plot == {
        "objects": 3,
        "changes": [
            {"name": "Дерево 01", "lines": ["Сдвиг на 500 мм к востоку."]},
            {
                "name": "Бассейн",
                "lines": ["Габариты были 3500 × 7000 × 100 мм, стали 4000 × 8000 × 100 мм."],
            },
            {"name": "Дерево 01", "lines": ["Новый предмет: копия стоящего на участке."]},
        ],
        "missing": ["Скамья"],
    }
    # a file of the house alone says nothing of the plot
    assert base_return.compare_plot(stood, []) == {"objects": 0, "changes": [], "missing": []}


@needs_cad
def test_the_readable_file_has_plain_names_and_reads_back_without_changes(tmp_path: Path) -> None:
    """What the author of the base gets: one body per element, no codes, the same house."""
    base = REPO / base_return.BASE
    if not base.is_file():
        pytest.skip("no base model in this checkout")
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (tmp_path / base_return.BASE).parent.mkdir(parents=True)
    shutil.copy(base, tmp_path / base_return.BASE)
    plan = base_plan.build(tmp_path, CAD_PYTHON)
    out = base_export.build(tmp_path, CAD_PYTHON)
    first = out.read_bytes()
    assert base_export.build(tmp_path, CAD_PYTHON).read_bytes() == first
    reading = base_return.read(out, CAD_PYTHON)
    names = [e["name"] for e in reading["elements"]]
    assert len(names) == len(set(names)) and not [n for n in names if "EH_" in n or not n]
    assert {e["cls"] for e in reading["elements"]}.isdisjoint({"IfcOpeningElement", "IfcSpace"})
    difference = base_return.compare(
        base_return.read(base, CAD_PYTHON),
        reading,
        base_return._table_of(REPO / base_return.TABLE),
        plan,
    )
    assert difference["changes"] == [] and difference["missing"] == []
    assert difference["outside"] == [] and all(c["ok"] for c in difference["checks"])


@needs_cad
def test_the_whole_plot_is_given_out_and_reads_back_without_changes(tmp_path: Path) -> None:
    """The house as measured and every object around it where the site model has it."""
    site = REPO / base_export.SITE
    if not (REPO / base_return.BASE).is_file() or not site.is_file():
        pytest.skip("no base models in this checkout")
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (tmp_path / base_return.BASE).parent.mkdir(parents=True)
    shutil.copy(REPO / base_return.BASE, tmp_path / base_return.BASE)
    shutil.copy(site, tmp_path / base_export.SITE)
    base_plan.build(tmp_path, CAD_PYTHON)
    base_export.build(tmp_path, CAD_PYTHON)
    plot = tmp_path / base_export.PLOT
    difference = base_return.check(tmp_path, CAD_PYTHON, plot)
    assert difference["changes"] == [] and difference["missing"] == []
    assert difference["outside"] == [] and all(c["ok"] for c in difference["checks"])
    assert difference["plot"]["objects"] > 400
    assert difference["plot"]["changes"] == [] and difference["plot"]["missing"] == []
    # no code names, no nameless parts, one id each; every whole object where it stood
    elements = base_return.read(plot, CAD_PYTHON)["elements"]
    assert not [e for e in elements if not e["name"] or re.search(r"[A-Z]{2}_[A-Z]", e["name"])]
    assert len({e["gid"] for e in elements}) == len(elements)
    stood = {
        e["gid"]: e["box"] for e in base_return.read(site, CAD_PYTHON)["elements"] if "box" in e
    }
    now = {e["gid"]: e["box"] for e in elements if "box" in e and "часть" not in e["name"]}
    common = stood.keys() & now.keys()
    assert len(common) > 400
    assert all(max(abs(a - b) for a, b in zip(stood[g], now[g], strict=True)) <= 1 for g in common)


def test_a_house_moved_as_a_whole_is_refused_instead_of_compared() -> None:
    base = _base()
    new = _returned(base)
    for e in new["elements"]:
        if "box" in e and e["name"] != "Undefined":
            e["box"] = [v + 1000 if i % 3 == 0 else v for i, v in enumerate(e["box"])]
    difference = base_return.compare(base, new, TABLE, PLAN)
    failed = [c["text"] for c in difference["checks"] if not c["ok"]]
    assert len(failed) == 1 and "сдвинут целиком на (1000, 0, 0) мм" in failed[0]
    assert difference["changes"] == []


def test_an_element_that_is_not_returned_is_listed() -> None:
    base = _base()
    new = _returned(base)
    new["elements"] = [e for e in new["elements"] if e["name"] != "S1"]
    difference = base_return.compare(base, new, TABLE, PLAN)
    assert difference["missing"] == [{"name": "S1", "kind": "Плита"}]
    assert "найдено 5 из 6" in difference["checks"][1]["text"]


def test_only_an_ifc_file_is_accepted(tmp_path: Path) -> None:
    with pytest.raises(base_return.BaseReturnError, match="файлом IFC"):
        base_return.accept(tmp_path, CAD_PYTHON, "дом.skp", b"x", "ГИП")
    with pytest.raises(base_return.BaseReturnError, match="не файл IFC"):
        base_return.accept(tmp_path, CAD_PYTHON, "дом.ifc", b"PK\x03\x04", "ГИП")
    assert not (tmp_path / base_return.RETURNS).exists()


@needs_cad
def test_the_base_returned_as_it_is_goes_through_the_portal(tmp_path: Path) -> None:
    """The real path: the object's base model read by the CAD runtime, kept, listed, served."""
    base = REPO / base_return.BASE
    if not base.is_file():
        pytest.skip("no base model in this checkout")
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (tmp_path / base_return.BASE).parent.mkdir(parents=True)
    shutil.copy(base, tmp_path / base_return.BASE)
    client = TestClient(
        create_app(Settings(_env_file=None, repo_root=tmp_path, auth_tokens=TOKENS))
    )
    auth = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
    guest = {"Authorization": f"Bearer {GUEST_TOKEN}"}
    refused = client.post(
        "/api/base/returns", headers=auth, files={"file": ("дом.ifc", b"not ifc")}
    )
    assert refused.status_code == 400 and "не файл IFC" in refused.json()["detail"]
    sent = client.post(
        "/api/base/returns", headers=auth, files={"file": ("дом.ifc", base.read_bytes())}
    )
    assert sent.status_code == 200, sent.text
    record = sent.json()
    assert record["number"] == 1 and record["by"] == "Прораб" and record["base_current"]
    assert record["changes"] == [] and record["missing"] == [] and record["rooms"] == []
    assert all(c["ok"] for c in record["checks"])
    assert client.get("/api/base/returns", headers=auth).json() == [record]
    assert client.get("/api/base/returns/1", headers=auth).json() == record
    served = client.get(record["file_url"], headers=auth)
    assert served.status_code == 200 and served.content == base.read_bytes()
    assert client.get("/api/base/returns/7", headers=auth).status_code == 404
    # the team's work: the client neither reads nor sends it
    assert client.get("/api/base/returns", headers=guest).status_code == 403
    # the base has changed since: the difference says it is against an earlier base
    (tmp_path / base_return.BASE).write_bytes(base.read_bytes() + b"\n")
    assert client.get("/api/base/returns/1", headers=auth).json()["base_current"] is False


@needs_cad
def test_moved_walls_show_what_the_rooms_become(tmp_path: Path) -> None:
    table = REPO / base_return.TABLE
    shutil.copytree(
        REPO / base_plan.ENGINE,
        tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    rows = base_return._table_of(table)
    record, was = next(
        (name, int(fields["координата"]))
        for name, fields in rows.items()
        if "перегородка ГКЛ" in fields.get("тип", "") and fields.get("вдоль") == "x"
    )
    opening = next(name for name in rows if "_Opening_" in name)
    changed = [
        {"record": record, "field": "координата", "was": str(was), "now": str(was - 50)},
        {"record": opening, "field": "низ", "was": rows[opening]["низ"], "now": "-300"},
    ]
    rooms, refused = base_return.rooms_after(tmp_path, CAD_PYTHON, changed)
    assert rooms and all(r["was"] != r["now"] for r in rooms)
    assert {abs(r["now"]["y"] - r["was"]["y"]) for r in rooms} == {50}
    assert "ниже самого низкого пола" in refused or "может быть только дверь" in refused
    # tried on a copy: the object's table is as it was
    assert base_return._table_of(tmp_path / base_return.TABLE) == rows
