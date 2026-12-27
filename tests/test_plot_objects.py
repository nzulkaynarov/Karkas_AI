"""The objects of the plot: a zone waits for its author's file, the file comes like a return."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from karkas_ai.services import base_export, base_plan, base_return, object_takeoff, start
from karkas_ai.services import plot_objects as po
from tests.test_base_return import _OBJECT, CAD_PYTHON, REPO, TRIAL_ZONE, needs_cad, trial_zone
from tests.test_object_takeoff import _data, _el
from tests.test_work_files import FOREMAN, GIP, GUEST, _client, _done

NAME = "Летняя кухня"
ZONE = {"name": NAME, "box": [0, 0, 0, 4000, 3000, 500]}
POOL = {"name": "Бассейн", "box": [4000, 0, 0, 9000, 3000, 500]}


def _root(tmp_path: Path, buildings: dict[str, int], zones: list[dict[str, Any]]) -> Path:
    """A plot whose file is already read: the index stands for the CAD runtime."""
    plot = tmp_path / base_export.PLOT
    plot.parent.mkdir(parents=True)
    plot.write_bytes(b"ISO-10303-21; the plot")
    found = {
        "plot_sha256": hashlib.sha256(plot.read_bytes()).hexdigest(),
        "zones": zones,
        "buildings": buildings,
        "boxes": {name: [0, 0, 0, 4000, 3000, 2500] for name in buildings},
    }
    (tmp_path / po.INDEX).write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def _stands(root: Path, data: dict[str, Any], left_out: list[str]) -> None:
    """An object that came by its own file earlier."""
    home = po.folder(root, NAME)
    made = object_takeoff.write(data, home, po.slug(NAME))
    (home / "кухня.ifc").write_bytes(b"ISO-10303-21; the kitchen")
    po.remember(
        root, NAME, "кухня.ifc", made, by="Владелец", at="2026-12-26T08:00:00+00:00",
        number=1, since="2026-12-20T08:00:00+00:00", left_out=left_out,
    )  # fmt: skip


def _record(root: Path, number: int, plot: dict[str, Any], own: dict[str, Any]) -> dict[str, Any]:
    record = {
        "number": number, "file": "Весь_участок_Летняя_кухня.ifc", "by": "Владелец",
        "at": "2026-12-27T10:00:00+00:00", "sha256": "", "base_sha256": "b", "site_sha256": "s",
        "checks": [{"ok": True, "text": "Файл читается"}], "changes": [], "rooms": [],
        "missing": [], "outside": [], "derived_absent": {"openings": 0, "spaces": 0},
        "plot": {"objects": 3, "changes": [], "names": [], "groups": {}, "missing": [],
                 "new": [], **plot},
        "object": {"name": NAME, "file": "кухня_2.ifc", "made": [], "first": False,
                   "left_out": [], "takeoff": ["Объёмы прежние."], "takeoff_differs": False,
                   "place": ["Габарит на участке прежний."], **own},
    }  # fmt: skip
    folder = root / base_return.RETURNS / str(number) / po.OWN
    folder.mkdir(parents=True)
    for file in (record["object"]["file"], *record["object"]["made"], object_takeoff.RECORD):
        (folder / file).write_bytes(b"{}")
    base_return._store(root, record)
    return record


def _new(name: str, group: str) -> dict[str, Any]:
    return {"name": name, "size": [1, 2, 3], "edit": {"do": "add", "place": f"{NAME} · {group}"}}


def test_the_plot_lists_what_stands_by_its_file_and_the_zones_that_wait(tmp_path: Path) -> None:
    root = _root(tmp_path, {NAME: 3, "Участок": 9}, [POOL])
    _stands(root, _data(), [])
    kitchen, pool = po.listing(root, CAD_PYTHON)
    assert kitchen["kind"] == "object" and kitchen["since"].startswith("2026-12-20")
    assert kitchen["note"] == "3 предмета в 3 группах. Полы и настилы 12,0 м²."
    assert kitchen["files"] == ["кухня.ifc", "Летняя_кухня_объёмы.xlsx", "Летняя_кухня_план.pdf"]
    assert pool["kind"] == "zone" and pool["files"] == []
    assert pool["note"] == "Пока зона: место на участке 5,0 × 3,0 м, без проработки."
    assert po.file_of(root, NAME, "кухня.ifc").is_file()
    for strange in ("object.json", "takeoff.json", "../plot_objects.json"):
        with pytest.raises(po.PlotObjectError):
            po.file_of(root, NAME, strange)
    # the plot's file changed and nobody read it yet: without the CAD runtime that is said
    (root / base_export.PLOT).write_bytes(b"ISO-10303-21; another plot")
    with pytest.raises(po.PlotObjectError):
        po.index(root, Path("/nonexistent/python"))


def test_a_file_is_refused_before_it_is_read() -> None:
    assert po.admit("C:\\work\\кухня.IFC".replace("\\", "/"), b"ISO-10303-21;") == "кухня.IFC"
    for name, content, why in (
        ("кухня.skp", b"ISO-10303-21;", "файлом IFC"),
        ("кухня.ifc", b"PK\x03\x04", "нет заголовка"),
    ):
        with pytest.raises(po.PlotObjectError, match=why):
            po.admit(name, content)


def test_a_new_file_says_what_it_changes_in_the_quantities_and_the_place() -> None:
    was = _data()
    lines, differs = po._takeoff_lines(was, None)
    assert differs and lines[0] == "3 предмета в 3 группах. Полы и настилы 12,0 м²."
    assert "Керамогранит: 12,0 м²" in lines
    assert po._takeoff_lines(was, was) == (
        ["Объёмы прежние. 3 предмета в 3 группах. Полы и настилы 12,0 м²."],
        False,
    )
    now = _data()
    now["elements"][1] = {**now["elements"][1], "up_m2": 14.5}
    now["elements"].append(_el("Полка", "IfcFurniture", "Мебель", material="Дуб"))
    lines, differs = po._takeoff_lines(now, was)
    assert differs and lines == [
        "Предметов: 3 → 4",
        "Пол холла: 12,0 → 14,5 м²",
        "Дуб: 1 → 2 шт",
        "Керамогранит: 12,0 → 14,5 м²",
    ]

    # the first file against its zone; the neighbours are named once, when a thing is new there
    assert po._place_lines(was, None, ZONE, [POOL]) == [
        "В пределах своей зоны.",
        "Объём зоны «Летняя кухня» уступит место объекту.",
        "Соседние зоны не задевает.",
    ]
    wide = _data()
    wide["elements"][2] = {**wide["elements"][2], "box": [3000, -200, 500, 4600, 600, 950]}
    assert po._place_lines(wide, None, ZONE, [POOL]) == [
        "Выходит за свою зону: к югу на 200 мм, к востоку на 600 мм.",
        "Объём зоны «Летняя кухня» уступит место объекту.",
        "По габаритам на зону «Бассейн» заходят: Скамья.",
    ]
    assert po._place_lines(wide, was, None, [POOL]) == [
        "Габарит на участке изменился: к югу +200 мм, к востоку +600 мм.",
        "Новое на зоне «Бассейн»: Скамья.",
    ]
    assert po._place_lines(wide, wide, None, [POOL]) == [
        "Габарит на участке прежний.",
        "Новых заходов на соседние зоны нет.",
    ]


def test_the_setting_comes_in_only_on_a_word_and_what_was_left_out_stays_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _root(tmp_path, {NAME: 3}, [POOL])
    _stands(root, _data(), ["Забор для вида"])
    record = _record(
        root, 2,
        {
            "new": [_new("Полка", "Мебель"), _new("Отмостка", "Вокруг"), _new("Клумба", "Вокруг")],
            "changes": [{"name": "Скамья", "place": f"{NAME} · Мебель",
                         "lines": ["Сдвиг на 300 мм к северу."], "edit": {"do": "replace"}}],
            "missing": [{"name": "Кашпо", "place": f"{NAME} · Мебель",
                         "edit": {"do": "remove", "tag": "T1"}}],
        },
        {"left_out": ["Забор для вида"], "made": ["Летняя_кухня_объёмы.xlsx"]},
    )  # fmt: skip
    assert [(p["key"], p["lines"]) for p in po.sections(record)] == [
        ("takeoff", ["Объёмы прежние."]),
        ("place", ["Габарит на участке прежний."]),
        ("new", ["Мебель: Полка"]),
        ("changed", ["Мебель: Скамья. Сдвиг на 300 мм к северу."]),
        ("missing", ["Мебель: Кашпо"]),
        ("setting", ["Отмостка", "Клумба"]),
        ("left_out", ["Забор для вида"]),
    ]
    assert po.choices(record) == {"windows": False, "new": ["Отмостка", "Клумба"], "missing": 1}
    assert po.writes_anything(record)

    asked: dict[str, Any] = {}

    def written(root_: Path, *_a: Any, take: list[str], remove: list[str] | None, **_k: Any) -> Any:
        asked.update(take=take, remove=remove)
        kept = base_return.load(root_, 2)
        kept["applied"] = {"at": "2026-12-27T11:00:00+00:00", "by": "ГИП"}
        base_return._store(root_, kept)
        return {"packages_rebuilt": []}

    monkeypatch.setattr(base_return, "apply", written)
    with pytest.raises(po.PlotObjectError, match="В обстановке файла нет: Скамья"):
        po.apply(root, CAD_PYTHON, CAD_PYTHON, 2, "ГИП", take=["Скамья"])
    po.apply(root, CAD_PYTHON, CAD_PYTHON, 2, "ГИП", take=["Отмостка"])
    # the object's own things whole, of the setting the one named; nothing is removed unasked
    assert asked == {"take": ["Полка", "Отмостка"], "remove": None}
    state = po.kept(root, NAME)
    assert state and state["file"] == "кухня_2.ifc" and state["return"] == 2
    assert state["left_out"] == ["Забор для вида", "Клумба"]
    assert state["since"].startswith("2026-12-20")  # it stands on the plot since its first file
    assert (po.folder(root, NAME) / "кухня_2.ifc").is_file()


def test_the_zone_goes_with_the_first_file_and_missing_things_only_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _root(tmp_path, {}, [ZONE])
    zone = {"name": NAME, "place": po.ZONES, "edit": {"do": "remove", "tag": "Z"}}
    gone = {"name": "Кашпо", "place": f"{NAME} · Мебель", "edit": {"do": "remove", "tag": "T"}}
    asked: list[Any] = []

    def written(root_: Path, *_a: Any, take: list[str], remove: list[str] | None, **_k: Any) -> Any:
        asked.append(remove)
        return {"packages_rebuilt": []}

    monkeypatch.setattr(base_return, "apply", written)
    first = _record(root, 1, {"new": [_new("Печь", "Оборудование")], "missing": [zone]},
                    {"first": True})  # fmt: skip
    assert [p["key"] for p in po.sections(first)] == ["takeoff", "place", "new"]
    assert po.sections(first)[2] == {
        "key": "new", "title": "Встанет на участок", "lines": ["Оборудование: 1 предмет"],
    }  # fmt: skip
    assert po.choices(first)["missing"] == 0  # the zone is not a thing somebody took away
    po.apply(root, CAD_PYTHON, CAD_PYTHON, 1, "ГИП")
    _record(root, 2, {"missing": [zone, gone], "new": [_new("Печь", "Оборудование")]}, {})
    po.apply(root, CAD_PYTHON, CAD_PYTHON, 2, "ГИП")
    po.apply(root, CAD_PYTHON, CAD_PYTHON, 2, "ГИП", remove_missing=True)
    assert asked == [[f"{po.ZONES}: {NAME}"], [f"{po.ZONES}: {NAME}"], []]

    same = _record(root, 3, {}, {})
    assert not po.writes_anything(same)
    with pytest.raises(po.PlotObjectError, match="Вносить нечего"):
        po.apply(root, CAD_PYTHON, CAD_PYTHON, 3, "ГИП")
    house = _record(root, 4, {"new": [_new("Печь", "Оборудование")]}, {})
    house["changes"] = [{"table": [{"record": "EH_E1_Door_03"}]}]
    base_return._store(root, house)
    with pytest.raises(po.PlotObjectError, match="меняет старый дом"):
        po.apply(root, CAD_PYTHON, CAD_PYTHON, 4, "ГИП")


def test_the_same_bodies_under_new_materials_change_the_quantities_alone(tmp_path: Path) -> None:
    root = _root(tmp_path, {NAME: 3}, [])
    _stands(root, _data(), [])
    _record(root, 2, {}, {"takeoff_differs": True, "takeoff": ["Дуб: 1,0 → 0,0 шт"]})
    result = po.apply(root, CAD_PYTHON, CAD_PYTHON, 2, "ГИП")
    assert result == {"packages_rebuilt": [], "points_off": []}  # no section lies over it
    applied = base_return.load(root, 2)["applied"]
    assert applied["by"] == "ГИП" and applied["plot_edits"] == 0
    state = po.kept(root, NAME)
    assert state and state["file"] == "кухня_2.ifc"


def test_an_objects_return_waits_in_its_own_block_and_is_decided_by_the_gip(
    tmp_path: Path,
) -> None:
    root = _root(tmp_path, {NAME: 3}, [POOL])
    _stands(root, _data(), [])
    _record(root, 2, {"new": [_new("Полка", "Мебель"), _new("Отмостка", "Вокруг")]},
            {"made": ["Летняя_кухня_план.pdf"]})  # fmt: skip
    with _client(root) as client:
        assert client.get("/api/objects", headers=GUEST).status_code == 403
        kitchen, pool = client.get("/api/objects", headers=FOREMAN).json()["objects"]
        assert (kitchen["kind"], pool["kind"]) == ("object", "zone")
        came = kitchen["waiting"]
        assert came["section"] == "object" and came["number"] == 2 and came["blocked"] == ""
        assert came["choices"]["new"] == ["Отмостка"]
        assert [(f["name"], f["view"]) for f in came["files"]] == [
            ("кухня_2.ifc", False),
            ("Летняя_кухня_план.pdf", True),
        ]
        assert client.get(came["files"][1]["url"], headers=FOREMAN).status_code == 200
        assert client.get(kitchen["files"][0]["url"], headers=FOREMAN).status_code == 200
        bad = "/api/objects/returns/2/file/difference.json"
        assert client.get(bad, headers=FOREMAN).status_code == 404
        # the base's own row does not show it; the first screen names it by the object
        base = client.get("/api/work-files", headers=FOREMAN).json()["sections"][0]
        assert base["waiting"] is None
        waits = [(d["section"], d["title"], d["number"]) for d in start.decisions(root)]
        assert ("object", NAME, 2) in waits

        url = "/api/objects/returns/2/apply"
        assert client.post(url, headers=FOREMAN, json={}).status_code == 403
        assert client.post(url, headers=GIP, json={}).status_code == 428
        refused = client.post(
            "/api/objects/returns", headers=FOREMAN,
            data={"name": NAME}, files={"file": ("кухня.skp", b"x")},
        )  # fmt: skip
        assert refused.status_code == 400 and "IFC" in refused.json()["detail"]
        # a file that cannot be read fails as a job and says why; nothing is kept of it
        job = client.post(
            "/api/objects/returns", headers=FOREMAN,
            data={"name": "Гараж"}, files={"file": ("гараж.ifc", b"ISO-10303-21; x")},
        ).json()  # fmt: skip
        failed = _done(client, job)
        assert failed["status"] == "failed" and "Объекта «Гараж» на участке нет" in failed["error"]
        left = client.post("/api/objects/returns/2/dismiss", headers=GIP).json()
        assert left["dismissed"]["by"] and left["applied"] is None
        assert client.get("/api/objects", headers=GIP).json()["objects"][0]["waiting"] is None


def test_a_file_around_its_own_zero_is_known_by_where_it_would_stand(tmp_path: Path) -> None:
    """The table of places says where an object's zero stands; a file already there stays."""
    table = tmp_path / po.PLACES
    table.parent.mkdir(parents=True)
    assert po.places(tmp_path) == {}
    table.write_text(
        "объект;x;y;поворот\nНовый дом;10640;15300;0\nПодиум;1000;2000;90\nБез места;;;\n;1;2;0\n",
        encoding="utf-8",
    )
    assert po.places(tmp_path) == {"Новый дом": (10640, 15300, 0), "Подиум": (1000, 2000, 90)}
    zone, place = [6250, 16800, 15274, 24800], (10640, 15300, 0)
    own = [-4000, 0, 4000, 9500]  # as the author's program keeps it
    assert po._moved(own, place) == [6640, 15300, 14640, 24800]
    assert po.own_frame(own, place, zone)
    assert not po.own_frame(po._moved(own, place), place, zone)  # returned in the plot's frame
    # a quarter turn counter-clockwise: what lay east of the zero lies north of it
    assert po._moved([0, 0, 4000, 1000], (1000, 2000, 90)) == [0, 2000, 1000, 6000]


@needs_cad
def test_a_file_is_moved_to_its_place_as_one_piece(tmp_path: Path) -> None:
    """Ids, names and bodies stay; the measures read where the table of places says."""
    script, thing = tmp_path / "object.py", tmp_path / "дом.ifc"
    script.write_text(_OBJECT, encoding="utf-8")
    subprocess.run([str(CAD_PYTHON), str(script), str(thing)], check=True)
    was = object_takeoff.measure(tmp_path, thing, CAD_PYTHON)
    po._put(CAD_PYTHON, thing, (10640, 15300, 0))
    now = object_takeoff.measure(tmp_path, thing, CAD_PYTHON)
    assert [e["id"] for e in now["elements"]] == [e["id"] for e in was["elements"]]
    for a, b in zip(was["elements"], now["elements"], strict=True):
        assert [b["box"][i] - a["box"][i] for i in range(6)] == [10640, 15300, 0] * 2
        assert b["volume_m3"] == a["volume_m3"] and b["name"] == a["name"]
    po._put(CAD_PYTHON, thing, (0, 0, 90))  # turned about the file's zero
    turned = object_takeoff.measure(tmp_path, thing, CAD_PYTHON)
    for a, b in zip(now["elements"], turned["elements"], strict=True):
        assert b["box"][0] == -a["box"][4] and b["box"][1] == a["box"][0]
        assert b["box"][2] == a["box"][2]


@needs_cad
@pytest.mark.slow
def test_an_object_comes_by_its_file_and_then_by_its_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Measured, laid over the real plot, written in; the next file reads as an edit of it."""
    site = REPO / base_export.SITE
    if not (REPO / base_return.BASE).is_file() or not site.is_file():
        pytest.skip("no base models in this checkout")
    (tmp_path / base_return.BASE).parent.mkdir(parents=True)
    shutil.copy(REPO / base_return.BASE, tmp_path / base_return.BASE)
    shutil.copy(site, tmp_path / base_export.SITE)
    shutil.copytree(
        REPO / base_plan.ENGINE, tmp_path / base_plan.ENGINE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )  # fmt: skip
    trial_zone(tmp_path)
    base_plan.build(tmp_path, CAD_PYTHON)
    base_export.build(tmp_path, CAD_PYTHON)

    def redraw(root: Path, *_a: Any, before_rebuild: Any, **_k: Any) -> dict[str, Any]:
        before_rebuild()  # the views are Blender's work: here only the plot and its file
        base_export.build(root, CAD_PYTHON)
        return {"packages_rebuilt": []}

    monkeypatch.setattr(base_return, "refresh_plot_artifacts", redraw)
    setting = """
around = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="Вокруг")
ifcopenshell.api.aggregate.assign_object(
    f, products=[around], relating_object=f.by_type("IfcBuilding")[0])
fence = next(e for e in f.by_type("IfcElement") if e.Name == "Забор для вида")
ifcopenshell.api.spatial.assign_container(f, products=[fence], relating_structure=around)
"""
    script, thing = tmp_path / "object.py", tmp_path / "подиум.ifc"

    def make(text: str) -> bytes:
        script.write_text(text.replace("f.write(sys.argv[1])", setting + "f.write(sys.argv[1])"))
        subprocess.run([str(CAD_PYTHON), str(script), str(thing)], check=True)
        return thing.read_bytes()

    zone = TRIAL_ZONE
    assert zone in [o["name"] for o in po.listing(tmp_path, CAD_PYTHON) if o["kind"] == "zone"]
    first = po.receive(tmp_path, CAD_PYTHON, zone, thing.name, make(_OBJECT), "Владелец")
    assert first["object"]["first"] and first["object"]["takeoff"][0].startswith("1 предмет в 1")
    parts = {p["key"]: p["lines"] for p in po.sections(first)}
    assert parts["new"] == ["Оборудование: 1 предмет"] and parts["setting"] == ["Забор для вида"]
    assert parts["place"][0].startswith("Выходит за свою зону")  # the trial stove stands apart
    assert po.listing(tmp_path, CAD_PYTHON)[-1]["waiting"]["number"] == first["number"]
    po.apply(tmp_path, CAD_PYTHON, CAD_PYTHON, first["number"], "ГИП")
    stands = po.listing(tmp_path, CAD_PYTHON)[0]
    assert (stands["name"], stands["kind"], stands["waiting"]) == (zone, "object", None)
    assert stands["files"] == ["подиум.ifc", "Пробная_зона_объёмы.xlsx",
                               "Пробная_зона_план.pdf"]  # fmt: skip
    state = po.kept(tmp_path, zone)
    assert state and state["left_out"] == ["Забор для вида"]

    # the same file again changes nothing; a moved stove reads as that edit alone
    again = po.receive(tmp_path, CAD_PYTHON, zone, thing.name, thing.read_bytes(), "Владелец")
    assert not po.writes_anything(again) and po.choices(again)["new"] == []
    moved = _OBJECT.replace("1000, 2000, 500, 450, 450, 800", "1300, 2000, 500, 450, 450, 800")
    edit = po.receive(tmp_path, CAD_PYTHON, zone, thing.name, make(moved), "Владелец")
    parts = {p["key"]: p["lines"] for p in po.sections(edit)}
    assert parts["changed"] == ["Оборудование: Печь. Сдвиг на 300 мм к востоку."]
    assert parts["left_out"] == ["Забор для вида"] and "setting" not in parts
    assert parts["place"][0] == "Габарит на участке изменился: к западу −300 мм, к востоку +300 мм."


def test_what_to_look_at_in_the_model_of_the_plot(tmp_path: Path) -> None:
    """The house, the objects by their own files and the zones; the client gets none of it."""
    root = _root(tmp_path, {"Старый дом": 9, NAME: 3, "Двор и ограда": 4}, [ZONE, POOL])
    _stands(root, _data(), [])
    base = root / "01_BASE_GEOMETRY"
    with _client(root) as client:
        assert client.get("/api/objects/scene", headers=GUEST).status_code == 403
        assert client.get("/api/objects/scene", headers=FOREMAN).json()["model_url"] is None
        base.mkdir(exist_ok=True)
        (base / "preview.glb").write_bytes(b"glTF")
        at = "2026-12-27T09:30:52+00:00"
        (base / "scene_inventory.json").write_text(json.dumps({"built_at": at}))
        seen = client.get("/api/objects/scene", headers=FOREMAN).json()
        assert [t["name"] for t in seen["targets"]] == ["Старый дом", NAME, "Бассейн"]
        assert seen["targets"][1]["box"] == [0, 0, 0, 4000, 3000, 2500]  # the object, not its zone
        assert seen["around"] == [[0, 0, 0, 4000, 3000, 2500]]  # the yard may hide them
        assert seen["built_at"] == at
        assert client.get(seen["model_url"], headers=FOREMAN).content == b"glTF"


def test_the_box_of_a_building_holds_all_its_things() -> None:
    solid = [
        {"place": "Сауна · Стены", "box": [100, 0, 500, 900, 700, 3000]},
        {"place": "Сауна · Фундамент", "box": [0, 50, -300, 800, 900, 500]},
        {"place": "Участок", "box": [0, 0, 0, 9000, 9000, 10]},
    ]
    assert po._boxes(solid)["Сауна"] == [0, 0, -300, 900, 900, 3000]
