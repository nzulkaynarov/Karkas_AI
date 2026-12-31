"""Electrics from the 3D model: the draft avoids openings, the numbers follow the model."""

from __future__ import annotations

import copy
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from karkas_ai.services import electrical, electrical_sheets, object_library
from karkas_ai.services.object_library import ObjectLibraryError, Piece
from karkas_ai.services.section_files import Row, rows_csv
from karkas_ai.services.site_freshness import package_sources, stale_packages


def _wall(a: list[float], b: list[float]) -> dict[str, Any]:
    return {"type": "wall", "start": a, "end": b, "thickness": 0.4, "parentId": "lvl"}


def _scene() -> dict[str, Any]:
    """A bedroom 4.6 × 3.6 m clear, a window in the west wall, a door in the south one."""
    nodes: dict[str, dict[str, Any]] = {
        "lvl": {"type": "level"},
        "n": _wall([0, 0], [5, 0]),
        "e": _wall([5, 0], [5, 4]),
        "s": _wall([5, 4], [0, 4]),
        "w": _wall([0, 4], [0, 0]),
        "z": {
            "type": "zone",
            "name": "Мастер-спальня",
            "parentId": "lvl",
            "ceilingHeight": 2.7,
            "polygon": [[0, 0], [5, 0], [5, 4], [0, 4]],
        },
        # the window: 1.0 m wide, sill at 0.5 m, its middle 2.0 m from the north axis
        "win": {
            "type": "window",
            "parentId": "w",
            "position": [2.0, 1.25, 0],
            "width": 1.0,
            "height": 1.5,
        },
        "door": {
            "type": "door",
            "parentId": "s",
            "position": [1.0, 1.05, 0],
            "width": 0.9,
            "height": 2.1,
        },
        "ceil": {"type": "ceiling", "parentId": "lvl", "zoneId": "z"},
        "lamp": {
            "type": "item",
            "parentId": "ceil",
            "name": "Лампа",
            "position": [2.5, 0, 2.0],
            "asset": {"category": "light", "dimensions": [0.4, 0.1, 0.4]},
        },
        # a bedside with its back to the west wall, right at the window
        "bedside": {
            "type": "item",
            "parentId": "lvl",
            "name": "Прикроватная тумба",
            "position": [0.41, 0, 2.0],
            "rotation": [0, math.pi / 2, 0],
            "asset": {"dimensions": [0.45, 0.5, 0.4]},
        },
    }
    return {"nodes": {i: {"id": i, **n} for i, n in nodes.items()}}


class FakePascal:
    """Keeps what is placed the way the editor stores it."""

    def __init__(self, scene: dict[str, Any]) -> None:
        self.scene = scene

    def call(self, name: str, args: dict[str, Any]) -> Any:
        nodes = self.scene["nodes"]
        if name == "get_scene":
            return copy.deepcopy(self.scene)
        if name == "add_object":
            i = f"item_{len(nodes)}"
            nodes[i] = {
                "id": i,
                "type": "item",
                "name": args["name"],
                "parentId": args["parentId"],
                "position": args["position"],
                "rotation": [0, math.radians(args.get("rotation", 0)), 0],
                "side": args.get("side"),
                "source": {"kind": "script", "params": args["params"]},
                "asset": {"category": args["category"], "dimensions": [0.1, 0.1, 0.1]},
            }
            return {"nodeId": i}
        if name == "apply_patch":
            for p in args["patches"]:
                if p["op"] == "delete":
                    del nodes[p["id"]]
                else:
                    nodes[p["id"]].update(p["data"])
        return {}


def test_the_draft_keeps_off_the_window_and_the_door_and_reads_back_as_placed() -> None:
    scene = _scene()
    new, missed = electrical.draft(scene)
    # The facades of this little house are shorter than those the rules were written for.
    assert missed and all("«Снаружи»" in m for m in missed)
    socket = next(p for p in new if p.key == "socket_2" and p.height == 650)
    assert socket.side == "запад" and socket.group == "bedrooms"
    # Wanted at 1800 mm, where the window is (1300…2300 mm from the corner): stands beside it.
    assert not 1300 - 170 < socket.along < 2300 + 170
    switch = next(p for p in new if p.kind == "switch" and p.side == "юг")
    assert switch.note == "Свет: Мастер-спальня: общий, лента, улица" and switch.height == 900
    assert not 3350 < switch.along < 4250  # the doorway

    pascal = FakePascal(scene)
    assert electrical.place(pascal, "x", new) == len(new)  # type: ignore[arg-type]
    back = [p for p in electrical.points(scene) if p.key != "light"]

    def as_set(points: list[electrical.Point]) -> set[tuple[Any, ...]]:
        return {
            (p.room, p.key, p.side, p.along, p.across, p.height, p.group, p.switch)
            + (p.length, p.turn)
            for p in points
        }

    # walls, the ceiling and the facades alike; a strip keeps its length and its way
    assert as_set(back) == as_set(new)
    strips = sorted((p.turn, p.length) for p in back if p.key == "led_strip")
    assert strips == [(0, 4140), (90, 3240)]  # 90 % of the north wall and of the west one
    assert {p.side for p in back if p.room == electrical.OUTSIDE} == {"север", "юг"}


def test_moving_a_socket_in_the_model_changes_the_sheets_by_itself() -> None:
    scene = _scene()
    new, _ = electrical.draft(scene)
    electrical.place(FakePascal(scene), "x", new)  # type: ignore[arg-type]
    before = next(p for p in electrical.points(scene) if p.height == 650)
    node = scene["nodes"][before.node_id]
    node["position"] = [node["position"][0] - 0.3, 0.9, 0.0]  # the west wall runs south to north
    after = next(p for p in electrical.points(scene) if p.node_id == before.node_id)
    assert after.along == before.along + 300 and after.height == 900
    text = electrical_sheets.sheets_html(electrical.of_scene(scene), "Дом", 7)
    assert f"западная стена, {after.along} от северного угла" in text
    assert "ЧЕРНОВИК" in text and "проверяет инженер-электрик" in text
    names = {name for name, _, _ in electrical.materials(electrical.of_scene(scene))}
    assert {"Розетка, мест 2", "Светильник потолочный", "Бра"} <= names
    assert "Светильник точечный встраиваемый" in names


def test_the_draft_fills_the_room_to_the_rule_and_the_sheets_name_what_is_left() -> None:
    scene = _scene()
    assert "Мастер-спальня: у света нет выключателя." in electrical.remarks(
        electrical.of_scene(scene)
    )
    new, _ = electrical.draft(scene)
    electrical.place(FakePascal(scene), "x", new)  # type: ignore[arg-type]
    # 16.4 m of walls: a place every four metres makes five, one by the bedside, four more;
    # the socket under the ceiling for the conditioner is not a place of the room
    sockets = [p for p in electrical.points(scene) if p.kind == "socket"]
    assert len(sockets) == 6 and sum(p.height < 1500 for p in sockets) == 5
    assert electrical.remarks(electrical.of_scene(scene)) == []
    places = [(p.x, p.z) for p in sockets if p.height < 1500]
    assert min(math.dist(a, b) for a in places for b in places if a != b) > 1.0
    for p in sockets:
        if p.height == 300:
            del scene["nodes"][p.node_id]
    notes = electrical.remarks(electrical.of_scene(scene))
    assert notes == ["Мастер-спальня: мест с розетками 1, по норме «одна на каждые 6 м²» нужно 3."]
    text = electrical_sheets.sheets_html(electrical.of_scene(scene), "Дом", 7)
    assert "Что проверить" in text and notes[0] in text and "Ввод: одна фаза" in text
    assert "Всего по линиям" in text and "<th>Фаза</th>" not in text
    # a door to the street with the switch far from it is named too
    scene["nodes"]["door2"] = {
        "id": "door2",
        "type": "door",
        "parentId": "n",
        "position": [4.0, 1.05, 0],
        "width": 0.9,
        "height": 2.1,
    }
    assert "Мастер-спальня: у двери с улицы нет выключателя." in electrical.remarks(
        electrical.of_scene(scene)
    )


def test_light_goes_in_layers_and_every_layer_has_its_key() -> None:
    scene = _scene()
    scene["nodes"]["z"]["name"] = "Гостиная-столовая"
    del scene["nodes"]["bedside"]
    new, _ = electrical.draft(scene)
    # each kind of light is a layer of its own: spots by the table and in the passage,
    # two tracks, two strips in the ceiling niche
    made = [(p.key, p.switch) for p in new if p.side == "потолок" and p.switch]
    assert {k: made.count(k) for k in dict.fromkeys(made)} == {
        ("spot", "столовая"): 4,
        ("spot", "проход"): 3,
        ("track", "треки"): 2,
        ("led_strip", "лента"): 2,
    }
    frames = [electrical.controls(p)[1] for p in new if p.kind == "switch"]
    # the way in is from the street: every key is there, the street light too, three per frame
    assert frames == [["столовая", "проход", "треки"], ["лента", "улица"]]
    electrical.place(FakePascal(scene), "x", new)  # type: ignore[arg-type]
    assert electrical.remarks(electrical.of_scene(scene)) == []
    keys = {
        (room, key): (lamps, at)
        for room, key, lamps, at in electrical.light_keys(electrical.of_scene(scene))
    }
    tracks, at = keys[("Гостиная-столовая", "треки")]
    assert len(tracks) == 2 and len(at) == 1 and len(keys[("Снаружи", "улица")][1]) == 1
    # a track is counted by its metres: 1200 lm and 14 W a metre, two lamps a metre to buy
    assert {p.length for p in tracks} == {1152} and electrical.output(tracks[0]) == (1382, 16)
    bought = {name: (unit, n) for name, unit, n in electrical.materials(electrical.of_scene(scene))}
    assert bought["Трек магнитный встраиваемый"] == ("м", 2.4)
    assert bought["Светильник для магнитного трека"] == ("шт", 6)
    # the supplies stand in the panel and are bought by the rules' own rows, not by the lamp
    assert "Блок питания ленты 24 В" not in bought
    whole = electrical.materials(electrical.of_scene(scene), whole=True)
    assert ("Блок питания ленты 24 В", "шт", 2) in whole
    text = electrical_sheets.sheets_html(electrical.of_scene(scene), "Дом", 7)
    assert "ЭО-6. Свет: группы и клавиши" in text and "ЭО-7. Умный дом" in text
    assert "Трек магнитный встраиваемый — 2 шт, 2,3 м" in text
    assert "длина 1152, идёт с севера на юг" in text
    assert "Робот-пылесос" in text and "Свет: свой кабель каждой группе" in text
    # a lamp moved onto a key no switch has is named
    lamp = next(p for p in electrical.points(scene) if p.key == "spot")
    scene["nodes"][lamp.node_id]["metadata"]["karkas"]["switch"] = "ночной"
    assert "Гостиная-столовая: у группы света «ночной» нет клавиши." in electrical.remarks(
        electrical.of_scene(scene)
    )
    # a track stretched in the editor is longer in the sheets by itself
    node = scene["nodes"][tracks[0].node_id]
    node["source"]["params"]["length"] = 2.0
    assert max(p.length for p in electrical.points(scene) if p.key == "track") == 2000


def test_a_fresh_draft_puts_a_switch_at_every_street_door_and_no_socket_behind_a_piece() -> None:
    scene = _scene()
    nodes = scene["nodes"]
    nodes["door"]["parentId"] = "e"  # the way in from the house is now in the east wall
    nodes["hall"] = {
        "id": "hall",
        "type": "zone",
        "name": "Холл",
        "parentId": "lvl",
        "polygon": [[5, 0], [8, 0], [8, 4], [5, 4]],
    }
    nodes["ceil2"] = {"id": "ceil2", "type": "ceiling", "parentId": "lvl", "zoneId": "hall"}
    nodes["door2"] = {**nodes["door"], "id": "door2", "parentId": "n", "position": [3.0, 1.05, 0]}
    nodes["wardrobe"] = {
        "id": "wardrobe",
        "type": "item",
        "parentId": "lvl",
        "name": "Шкаф 200 см",
        "position": [3.0, 0, 3.5],
        "rotation": [0, math.pi, 0],
        "asset": {"dimensions": [2.0, 2.4, 0.6]},
    }
    new, _ = electrical.draft(scene)
    at_doors = {p.side: p.note for p in new if p.kind == "switch" and p.side != "запад"}
    assert at_doors == {
        "восток": "Свет: Мастер-спальня: общий, лента",
        "север": "Свет: Мастер-спальня: общий, улица",
    }
    # the hall is lit by a sensor: no switch for it; a light outside the street door
    assert [p.kind for p in new if p.room == "Холл" and p.side == "потолок"].count("sensor") == 1
    assert [p.side for p in new if p.key == "wall_light_out"] == ["север"]
    low = [p for p in new if p.height == 300]
    assert low and not any(p.side == "юг" and 1700 < p.along < 3900 for p in low)
    # the old draft goes out whole, the lamps with it
    pascal = FakePascal(scene)
    electrical.place(pascal, "x", new)  # type: ignore[arg-type]
    assert electrical.clear(pascal, "x") == len(new) + 1  # type: ignore[arg-type]
    assert electrical.points(scene) == []


def test_one_protective_device_per_phase_and_a_box_for_every_flush_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scene = _scene()
    new, _ = electrical.draft(scene)
    new.append(electrical.Point("Мастер-спальня", "socket_1", "север", 1000, 300, "living"))
    electrical.place(FakePascal(scene), "x", new)  # type: ignore[arg-type]
    bought = {name: n for name, _, n in electrical.materials(electrical.of_scene(scene))}
    # the rules say one phase; the low-current cables are on none
    assert {g.phase for g in electrical.groups(electrical.of_scene(scene))} == {"L1", "—"}
    # light has a device of its own: a tripped socket does not leave the house dark
    assert bought["УЗО 2P 40А 30мА"] == 1 and bought["УЗО 2P 25А 30мА"] == 1
    # flush boxes for the sockets inside, deep ones for the switches, none on the facade
    assert bought["Подрозетник Ø68"] == 5 * 2 + 2
    assert bought["Подрозетник Ø68 глубокий 60 мм"] == 2
    rules = electrical.rules()
    three = {**rules, "input": {**rules["input"], "phases": 3}}
    monkeypatch.setattr(electrical, "rules", lambda: three)
    assert {g.phase for g in electrical.groups(electrical.of_scene(scene))} == {
        "L1",
        "L2",
        "L3",
        "—",
    }
    assert (
        dict((n, q) for n, _, q in electrical.materials(electrical.of_scene(scene)))[
            "УЗО 2P 40А 30мА"
        ]
        == 2
    )
    assert "По фазам, Вт: L1" in electrical_sheets.sheets_html(electrical.of_scene(scene), "Дом", 7)


def test_the_line_from_the_input_to_the_house_panel_is_measured_and_long_tables_go_on() -> None:
    scene = _scene()
    Point = electrical.Point
    boxes = [
        Point("Мастер-спальня", "panel", "север", 1000, 1400, "bedrooms"),
        Point("Мастер-спальня", "panel_input", "восток", 3000, 1400, "bedrooms"),
        Point("Мастер-спальня", "panel_low", "север", 1600, 1400, "low"),
        Point("Снаружи", "socket_wet_2", "север", 2000, 500, "outdoor"),
        Point("Мастер-спальня", "cable_outlet", "юг", 1000, 300, "low"),
        Point("Мастер-спальня", "cable_outlet", "юг", 2000, 300, "low"),
    ]
    electrical.place(FakePascal(scene), "x", boxes)  # type: ignore[arg-type]
    # 3.4 m east and 3.0 m south, up to the ceiling and down twice (2.7 − 1.4), 15 % over
    assert electrical.feeder_m(electrical.of_scene(scene)) == math.ceil((3.4 + 3.0 + 2.6) * 1.15)
    lines = {g.key: g for g in electrical.groups(electrical.of_scene(scene))}
    assert set(lines) == {"light2", "outdoor", "low"}  # cabinets are points of no line
    # the street line starts at the plot's cabinet: 4.4 m of plan, up 1.3 m and down 2.2 m
    assert lines["outdoor"].cable_m == math.ceil((2.8 + 3.6 + 1.3 + 2.2) * 1.15)
    # a cable of its own from the low-current cabinet to each of its points
    alone = [0.6 + 3.6, 0.4 + 3.6]  # in the order of the table
    each = [math.ceil((a + 1.3 + 2.4) * 1.15) for a in alone]  # cut and marked one by one
    assert lines["low"].cable_m == sum(each)
    own = [x for x in electrical.point_runs(electrical.of_scene(scene)) if x.line == "low"]
    assert [x.metres for x in own] == each and {x.start for x in own} == {"panel_low"}
    text = electrical_sheets.sheets_html(electrical.of_scene(scene), "Дом", 7)
    assert "От основного щита участка до щита дома 11 м кабеля" in text and "лист 1 из" not in text
    assert "северный фасад, 2000 от западного угла дома" in text
    many = [
        Point("Мастер-спальня", "socket_1", "север", 2000 + 30 * k, 300, "bedrooms")
        for k in range(41)
    ]
    electrical.place(FakePascal(scene), "x", many)  # type: ignore[arg-type]
    text = electrical_sheets.sheets_html(electrical.of_scene(scene), "Дом", 7)
    assert "Привязки точек, лист 1 из 2" in text and "Привязки точек, лист 2 из 2" in text


def test_a_copied_device_without_the_portals_mark_is_still_counted() -> None:
    """The editor's «duplicate» may drop our metadata: the device is known by its name."""
    scene = _scene()
    scene["nodes"]["copy"] = {
        "id": "copy",
        "type": "item",
        "name": "Розетка, мест 1",
        "parentId": "n",
        "position": [3.0, 0.3, 0],
        "side": "front",
        "asset": {"category": "electrical", "dimensions": [0.08, 0.08, 0.01]},
    }
    point = next(p for p in electrical.points(scene) if p.node_id == "copy")
    assert (point.room, point.side, point.along) == ("Мастер-спальня", "север", 2800)
    assert point.group == "bedrooms"


def test_a_piece_that_would_stand_in_the_wall_is_refused_before_anything_is_placed() -> None:
    scene = _scene()
    _, position, _ = object_library.spot(scene, Piece("Мастер-спальня", "bed_1600", 1035, 1800, 90))
    assert position == [1.235, 0.0, 2.0]
    with pytest.raises(ObjectLibraryError, match="заходит в стену на 100 мм"):
        object_library.spot(scene, Piece("Мастер-спальня", "bed_1600", 925, 1800, 90))
    with pytest.raises(ObjectLibraryError, match="Нет такой комнаты"):
        object_library.spot(scene, Piece("Чердак", "chair", 500, 500))


def test_every_library_entry_and_rule_names_what_exists() -> None:
    items = object_library.library()
    for key, item in items.items():
        assert (object_library.LIBRARY_DIR / f"{item['module']}.js").is_file(), key
    r = electrical.rules()
    light = r["light"]
    used = [x for rows in r["by_piece"].values() for x in rows] + r["fixed"]
    used += [r["by_perimeter"], r["by_perimeter"]["low"], r["by_window"]]
    used += [r["by_door"]["street_light"], light, *light["rooms"].values()]
    assert {x["key"] for x in used if "key" in x} <= set(items)
    assert set(r["by_piece"]) <= set(items)
    assert {x["group"] for x in used if "group" in x} <= set(r["groups"])
    assert set(r["room_group"].values()) | set(light["room_line"].values()) <= set(r["groups"])
    assert {g["from"] for g in r["groups"].values() if "from" in g} <= set(items)
    rooms = set(r["room_group"])
    checks = r["checks"]
    assert set(checks["perimeter_rooms"]) | set(checks["kitchens"]) <= rooms
    assert {x["room"] for x in checks["expected"]} <= rooms
    assert set(light["rooms"]) | set(light["room_line"]) | set(r["by_window"]["rooms"]) <= rooms
    assert {x["room"] for x in r["fixed"]} <= rooms | {electrical.OUTSIDE}
    # every lamp of the rules says how much light it gives and what it draws
    lamps = {light["key"], r["by_door"]["street_light"]["key"]}
    lamps |= {x["key"] for x in light["rooms"].values() if "key" in x}
    assert all(items[k]["lm"] > 0 and items[k]["watts"] > 0 for k in lamps)


def _table() -> tuple[dict[str, Any], list[Row]]:
    """A boiler room 2.4 × 2.0 m with its floor 0.4 m lower, a small window over its door."""
    plan = {
        "ceiling": 2700,
        "walls": [
            {
                "name": "east", "axis": "y", "thickness": 400, "rect": [2400, 0, 2800, 2000],
                "openings": [
                    {"name": "door", "kind": "door", "rect": [2400, 900, 2800, 1700],
                     "width": 800, "sill": -400, "height": 2000},
                    {"name": "over", "kind": "window", "rect": [2400, 900, 2800, 1700],
                     "width": 800, "sill": 1700, "height": 500},
                ],
            },
            {"name": "west", "axis": "y", "thickness": 400, "rect": [-400, 0, 0, 2000],
             "openings": []},
        ],
        "rooms": [
            {"number": 6, "name": "Котельная 28 кВт", "rect": [0, 0, 2400, 2000], "floor": -400,
             "outline": [[0, 0], [2400, 0], [2400, 2000], [0, 2000]]},
        ],
    }  # fmt: skip
    room = "Котельная 28 кВт"
    rows = [
        Row(7, room, "panel_input", "запад", 500, 0, 1400, "", x=0, y=1500),
        Row(9, room, "socket_wet_2", "запад", 1500, 0, 1100, "boiler", x=0, y=500),
        Row(12, room, "spot", "потолок", 1200, 1000, 0, "light", "общий", x=1200, y=1000),
    ]
    return plan, rows


def test_the_table_over_the_plan_gives_the_sheets_under_its_own_numbers() -> None:
    plan, rows = _table()
    eo = electrical.of_table(plan, rows)
    assert [(p.number, p.along, p.height) for p in eo.points] == [
        (7, 500, 1400), (9, 1500, 1100), (12, 1200, 0)
    ]  # fmt: skip
    # the table's place on the wall and its x, y are one place
    for p in eo.points[:2]:
        assert eo.house.face(p.room, p.side, p.along / 1000) == pytest.approx((p.x, p.z))
    # the height counts from the room's own floor: down from the ceiling it is 0.4 m more
    assert eo.house.drop(eo.points[0], 2.7) == pytest.approx(1.7)
    text = electrical_sheets.sheets_html(eo, "Дом", None)
    assert "Помещение 1. Котельная 28 кВт: размеры от угла" in text
    assert "он ниже пола дома на 400 мм" in text
    room = text[text.index("Помещение 1.") :]
    assert ">9</tspan>" in room and ">1500</tspan>" in room and ">h1100 ×2</tspan>" in room
    assert "→1200 ↓1000" in room
    # a door is drawn over the small window that stands above it
    assert room.index('fill="#dbe9f4"') < room.index('fill="#ffffff" stroke')


def test_a_row_of_an_unknown_room_or_device_is_named() -> None:
    plan, rows = _table()
    odd = [*rows, Row(20, "Чердак", "spot", "потолок"), Row(21, rows[0].room, "lamp_x", "север")]
    with pytest.raises(electrical.ElectricalError) as error:
        electrical.of_table(plan, odd)
    assert "№ 20: нет помещения «Чердак»" in str(error.value)
    assert "№ 21: нет прибора «lamp_x»" in str(error.value)


ROOT = Path(__file__).resolve().parent.parent
D02 = Path("02_WORK_IN_PROGRESS/D02_Electrical_Automation")


def test_the_contractors_package_is_counted_from_the_table(tmp_path: Path) -> None:
    plan, rows = _table()
    room = rows[0].room
    rows += [Row(13, room, "panel", "запад", 1000, 0, 1400, x=0, y=1000)]
    (tmp_path / D02).mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    house = tmp_path / "02_WORK_IN_PROGRESS/D01_Architecture_Layout"
    house.mkdir(parents=True)
    shutil.copy2(ROOT / "scripts/build_deliverable.py", tmp_path / "scripts")
    for name in (
        "calc_electrical_yangibazar.py", "build_pkg01_yangibazar.py", "eo_prices.json"
    ):  # fmt: skip
        shutil.copy2(ROOT / D02 / name, tmp_path / D02)
    (house / "base_plan.json").write_text(json.dumps(plan), encoding="utf-8")
    table = tmp_path / D02 / "eo_points.csv"
    table.write_text(rows_csv(rows), encoding="utf-8")
    (tmp_path / D02 / "circuit_overrides.json").write_text('{"2.02": {"power_w": 1200}}', "utf-8")
    for script in ("calc_electrical_yangibazar.py", "build_pkg01_yangibazar.py"):
        done = subprocess.run(
            [sys.executable, str(tmp_path / D02 / script)], capture_output=True, text=True
        )
        assert done.returncode == 0, done.stderr[-800:]
    summary = json.loads((tmp_path / D02 / "electrical_summary.json").read_text("utf-8"))
    lines = [c for c in summary["circuits"] if c["stage"].startswith("Очередь 1")]
    # one phase, the lines the points name, a power set by a person instead of the typical one
    assert summary["phases"] == 1
    assert [(c["cid"], c["phase"], c["power_w"]) for c in lines] == [
        ("2.01", "1Ф", 7), ("2.02", "1Ф", 1200)
    ]  # fmt: skip
    pkg = tmp_path / "03_DELIVERABLES/PKG_01_Electrical"
    assert {p.name for p in pkg.iterdir()} == {
        "01_TZ_and_RFQ.pdf", "02_Drawings.pdf", "03_Schematics_Bindings.pdf", "04_BOM_Spec.xlsx"
    }  # fmt: skip
    # a change of the table makes the package stale, as a change of the house does
    meta = {"sources": package_sources(tmp_path, "PKG_01_Electrical")}
    (pkg / "package_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    assert stale_packages(tmp_path) == []
    table.write_text(rows_csv(rows[:-1]), encoding="utf-8")
    assert stale_packages(tmp_path) == ["PKG_01_Electrical"]


def _lit() -> tuple[dict[str, Any], list[Row]]:
    """The boiler room with the house panel, two groups of light and a key for both."""
    plan, rows = _table()
    room = rows[0].room
    return plan, [
        *rows,
        Row(13, room, "panel", "запад", 1000, 0, 1400, x=0, y=1000),
        Row(14, room, "spot", "потолок", 600, 1000, 0, "light", "общий", x=600, y=1000),
        Row(15, room, "led_strip", "потолок", 1200, 300, 0, "light", "лента", 1000, x=1200,
            y=1700),
        Row(16, room, "switch_2", "запад", 300, 0, 900, "light", x=0, y=1700,
            note=f"Свет: {room}: общий, лента"),
    ]  # fmt: skip


def test_a_group_of_light_has_its_own_cable_and_a_key_is_a_button() -> None:
    plan, rows = _lit()
    eo = electrical.of_table(plan, rows)
    runs = {x.name: x for x in electrical.light_runs(eo)}
    # from the panel up 1.7 m, 0.6 m to the first lamp and 0.6 m on to the next, 15 % over
    assert (runs["общий"].points, runs["общий"].metres) == ((12, 14), math.ceil(2.9 * 1.15))
    assert (runs["общий"].volts, runs["общий"].cable) == (230, "ВВГнг(А)-LS 3×1,5")
    # a strip is fed at 24 V from a supply in the panel, by a cable of its own kind
    assert (runs["лента"].volts, runs["лента"].cable) == (24, "ВВГнг(А)-LS 2×2,5")
    assert runs["лента"].metres == math.ceil((1.7 + 1.2 + 0.7) * 1.15)
    light = next(g for g in electrical.groups(eo) if g.key == "light")
    assert light.cable_m == runs["общий"].metres  # the line's own cable: its 230 V groups
    button = next(x for x in electrical.own_runs(eo) if x.points == (16,))
    assert (button.cable, button.metres) == ("UTP cat.6", math.ceil((1.7 + 0.7 + 2.2) * 1.15))
    bought = {name: n for name, _unit, n in electrical.materials(eo)}
    pairs = 2 * (electrical.feeder_m(eo) or 0)  # the two pairs between the cabinets
    assert bought["Кабель UTP cat.6"] == button.metres + pairs
    assert bought["Кабель ВВГнг(А)-LS 2×2,5"] == runs["лента"].metres
    # the key, the panels and the supply are bought by the rules' rows in another form
    assert not [n for n in bought if n.startswith(("Выключатель", "Блок питания", "Электрощит"))]
    assert bought["Подрозетник Ø68 глубокий 60 мм"] == 1
    # one relay for the group at 230 V and the three the rules keep; an input for each key
    had = electrical.controller(eo)
    assert had is not None and (had["groups"], had["relays"], had["inputs"]) == (1, 4, 2)
    text = electrical_sheets.sheets_html(eo, "Дом", None)
    assert "ЭО-6. Свет: свой кабель каждой группе" in text
    assert "Реле контроллера занято 4 из 32" in text and "Кнопка без фиксации" in text
    # an object of the plot does not take the house's wiring over: its key is a switch
    own = electrical.of_table(plan, rows, said={"number": 3})
    assert electrical.light_runs(own) == [] and electrical.own_runs(own) == []
    assert "Выключатель, клавиш 2" in {name for name, _unit, _n in electrical.materials(own)}


def test_the_purchase_is_priced_by_lots_and_follows_the_table() -> None:
    plan, rows = _lit()
    prices = json.loads((ROOT / D02 / "eo_prices.json").read_text(encoding="utf-8"))
    eo = electrical.of_table(plan, rows)
    bought = electrical.purchase(eo, prices)
    assert [b.name for b in bought if b.price is None] == []
    lots = list(dict.fromkeys(b.lot for b in bought))
    assert [lot[:2] for lot in lots] == ["1.", "2.", "3.", "4."]
    by_name = {b.name: b for b in bought}
    # cable is bought now, a device of the panel with the panel, a lamp after the finish
    assert by_name["Кабель ВВГнг(А)-LS 3×1,5"].lot == lots[0]
    assert by_name["Автомат B10 1P"].lot == lots[1]
    assert by_name["Светильник точечный встраиваемый"].lot == lots[2]
    # the twisted pair is bought by whole coils, so its metres are not priced once more
    assert "Кабель UTP cat.6" not in by_name
    assert by_name["Кабель UTP cat.6, медь, бухта 305 м"].quantity == 1
    # a row counted from the table: a button for every key, the line between the cabinets
    assert by_name["Кнопка без фиксации с рамкой, 1–3 клавиши"].quantity == 1
    assert by_name["Кабель к щиту дома ВВГнг(А)-LS 5×10"].quantity == electrical.feeder_m(eo)
    more = [*rows, Row(17, rows[0].room, "switch_1", "запад", 400, 0, 900, "light", x=0, y=1600)]
    again = {b.name: b for b in electrical.purchase(electrical.of_table(plan, more), prices)}
    assert again["Кнопка без фиксации с рамкой, 1–3 клавиши"].quantity == 2
    # what is put off is listed and marked: the sum leaves it out
    assert {b.lot for b in bought if b.later} == {lots[3]}
    assert by_name["Электрокарнизы"].later and not by_name["Автомат B10 1P"].later


def test_every_electrical_device_has_a_price() -> None:
    prices = json.loads((ROOT / D02 / "eo_prices.json").read_text(encoding="utf-8"))
    r = electrical.rules()
    placed = {
        row.split(";")[2]
        for row in (ROOT / D02 / "eo_points.csv").read_text(encoding="utf-8").splitlines()[1:]
    }
    items = object_library.library()
    names = {items[key]["name"] for key in placed}
    names |= {more["name"] for key in placed for more in items[key].get("extra", [])}
    names |= {f"Кабель {g['cable']}" for g in r["groups"].values()}
    assert names <= set(prices)
