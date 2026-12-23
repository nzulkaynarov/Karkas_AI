"""One truth about sizes (plan package 2.5): the Pascal house follows the measurements.

Pascal itself is replaced by an in-memory project with the commands the rebuild uses; the
real service was checked on a scratch project (furniture carried over, rollback on failure).
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from karkas_ai.services.pascal_house import RECORD, carried_nodes, rebuild_house
from karkas_ai.services.site_freshness import current_sources, stale_site_artifacts


class FakePascal:
    """A project of nodes; ``build`` replaces the house like clear + author_scene would."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.version = 1
        self.saved: list[dict[str, Any]] = []
        self._next = 0
        self.add("level", None, id="lvl1", role="occupied")
        wall = self.add("wall", "lvl1", start=[0.0, 0.0], end=[4.0, 0.0])
        self.add("item", "lvl1", name="Диван", position=[1, 0, 2])
        self.add("item", wall, name="Полка", position=[1.5, 1.2, 0])
        self.add(
            "imported-mesh",
            "lvl1",
            name="Стол (своя модель)",
            metadata={"kind": "karkas-own-model"},
        )
        self.add("imported-mesh", "lvl1", name="Участок (справочно, SketchUp)", metadata={})

    def add(self, type_: str, parent: str | None, id: str | None = None, **data: Any) -> str:
        self._next += 1
        node_id = id or f"{type_}-{self._next}"
        self.nodes[node_id] = {"id": node_id, "type": type_, "parentId": parent, "children": []}
        self.nodes[node_id].update(data)
        if parent:
            self.nodes[parent]["children"].append(node_id)
        return node_id

    def build(self, scene: str, wall_shift: float = 0.0) -> None:
        """New house: a new level and wall ids, nothing of people's pieces."""
        self.nodes = {}
        self.add("level", None, id="lvl2", role="occupied")
        self.add("wall", "lvl2", start=[0.0 + wall_shift, 0.0], end=[4.0 + wall_shift, 0.0])
        self.version += 1

    def call(self, name: str, args: dict[str, Any]) -> Any:
        if name == "load_scene":
            return {}
        if name == "get_scene":
            return {"nodes": copy.deepcopy(self.nodes), "rootNodeIds": []}
        if name == "list_levels":
            return {
                "levels": [
                    {"id": n["id"], "role": n["role"]}
                    for n in self.nodes.values()
                    if n["type"] == "level"
                ]
            }
        if name == "apply_patch":
            patch = args["patches"][0]
            if patch["op"] == "update":
                self.nodes[patch["id"]].update(patch["data"])
                return {}
            node = patch["node"]
            created = self.add(
                node["type"], patch["parentId"], **{k: v for k, v in node.items() if k != "type"}
            )
            return {"createdIds": [created]}
        if name == "set_zone_intent":
            zone = self.nodes[args["zoneId"]]
            for key, value in args["patch"].items():
                merged = isinstance(value, dict) and isinstance(zone.get(key), dict)
                zone[key] = {**zone[key], **value} if merged else value
            return {"changes": 1}
        if name == "get_project_status":
            return {"version": self.version}
        if name == "save_scene":
            assert args["expectedVersion"] == self.version
            self.saved.append(args)
            self.nodes = copy.deepcopy(args["graph"]["nodes"])
            return {}
        raise AssertionError(f"unexpected command {name}")


def _repo(tmp_path: Path) -> Path:
    base = tmp_path / "01_BASE_GEOMETRY"
    base.mkdir()
    (base / "dream_home.ifc").write_text("door Д6 800", "utf-8")
    (base / "yangibazar.ifc").write_text("plot", "utf-8")
    return tmp_path


def _pieces(pascal: FakePascal) -> dict[str, str]:
    return {
        c["name"]: pascal.nodes[c["parent_id"]]["type"]
        for c in carried_nodes({"nodes": pascal.nodes})
    }


def test_furniture_and_own_models_survive_the_rebuild_and_sources_are_recorded(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    pascal = FakePascal()
    record = rebuild_house(repo, "yangibazar", pascal.build, pascal=pascal)  # type: ignore[arg-type]

    assert sorted(record["carried_over"]) == ["Диван", "Полка", "Стол (своя модель)"]
    assert record["not_carried_over"] == []
    # On the new level, and the shelf on the wall that stands where its wall stood.
    assert _pieces(pascal) == {"Диван": "level", "Полка": "wall", "Стол (своя модель)": "level"}
    assert record["sources"] == current_sources(repo / "01_BASE_GEOMETRY")

    # The editor's project is a tool of its own: a changed house model does not make the
    # portal's files stale because of it, and a rebuild by hand records the new sources.
    (repo / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("door Д6 700", "utf-8")
    assert "дом в проекте Pascal" not in stale_site_artifacts(repo)
    again = rebuild_house(repo, "yangibazar", pascal.build, pascal=pascal)  # type: ignore[arg-type]
    assert again["sources"] == current_sources(repo / "01_BASE_GEOMETRY") != record["sources"]


def test_a_piece_whose_wall_is_gone_is_reported_not_dropped_silently(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    pascal = FakePascal()
    record = rebuild_house(
        repo,
        "yangibazar",
        lambda scene: pascal.build(scene, wall_shift=3.0),
        pascal=pascal,  # type: ignore[arg-type]
    )
    assert record["not_carried_over"] == ["Полка"]
    assert "Диван" in record["carried_over"]


def test_a_failed_rebuild_puts_the_project_back(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    pascal = FakePascal()
    before = copy.deepcopy(pascal.nodes)

    def broken(scene: str) -> None:
        pascal.build(scene)
        raise RuntimeError("author_scene defects")

    with pytest.raises(RuntimeError):
        rebuild_house(repo, "yangibazar", broken, pascal=pascal)  # type: ignore[arg-type]
    assert pascal.nodes == before
    assert not (repo / RECORD).exists()


KITCHEN = [[0.0, 0.0], [4.0, 0.0], [4.0, 3.0], [0.0, 3.0]]
HALL = [[4.0, 0.0], [6.0, 0.0], [6.0, 3.0], [4.0, 3.0]]


def _rooms(pascal: FakePascal, level: str, names: tuple[str, str] = ("Кухня", "Холл")) -> None:
    for name, polygon in zip(names, (KITCHEN, HALL), strict=True):
        pascal.add("zone", level, name=name, polygon=polygon, floor={"elevation": 0.0})
        pascal.add("ceiling", level, name=f"{name} Ceiling", polygon=polygon)


def _of(pascal: FakePascal, type_: str, name: str | None = None) -> dict[str, Any]:
    return next(
        n
        for n in pascal.nodes.values()
        if n["type"] == type_ and (name is None or n.get("name") == name)
    )


def test_ceiling_lamps_and_finishes_survive_the_rebuild(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    pascal = FakePascal()
    _rooms(pascal, "lvl1")
    for x in (2.0, 5.0):
        ceiling = "Кухня Ceiling" if x < 4 else "Холл Ceiling"
        pascal.add(
            "item", _of(pascal, "ceiling", ceiling)["id"], name=f"Лампа {x}", position=[x, 0, 1.5]
        )
    # A raised floor is a size: only its finish is a person's.
    _of(pascal, "zone", "Кухня")["floor"] = {"finish": "library:tile", "elevation": 0.15}
    _of(pascal, "wall")["slots"] = {"a": "library:brick"}

    def build(scene: str) -> None:
        pascal.build(scene)
        _rooms(pascal, "lvl2")

    record = rebuild_house(repo, "yangibazar", build, pascal=pascal)  # type: ignore[arg-type]

    assert record["not_carried_over"] == []
    assert {"Лампа 2.0", "Лампа 5.0", "отделка: Кухня", "отделка: wall"} <= set(
        record["carried_over"]
    )
    for x, ceiling in ((2.0, "Кухня Ceiling"), (5.0, "Холл Ceiling")):
        lamp = _of(pascal, "item", f"Лампа {x}")
        assert pascal.nodes[lamp["parentId"]]["name"] == ceiling
    assert _of(pascal, "zone", "Кухня")["floor"] == {"finish": "library:tile", "elevation": 0.0}
    assert _of(pascal, "zone", "Холл")["floor"] == {"elevation": 0.0}
    assert _of(pascal, "wall")["slots"] == {"a": "library:brick"}


def test_a_lamp_or_a_finish_without_its_room_is_reported(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    pascal = FakePascal()
    _rooms(pascal, "lvl1")
    pascal.add(
        "item", _of(pascal, "ceiling", "Холл Ceiling")["id"], name="Лампа", position=[5.0, 0, 1.5]
    )
    _of(pascal, "zone", "Холл")["floor"] = {"finish": "library:tile"}
    # A colour made in the project does not outlive the clearing of its materials.
    _of(pascal, "zone", "Кухня")["wallMaterial"] = "scene:own"

    def build(scene: str) -> None:
        pascal.build(scene)
        pascal.add("zone", "lvl2", name="Кухня", polygon=KITCHEN)
        pascal.add("ceiling", "lvl2", name="Кухня Ceiling", polygon=KITCHEN)

    record = rebuild_house(repo, "yangibazar", build, pascal=pascal)  # type: ignore[arg-type]
    assert sorted(record["not_carried_over"]) == ["Лампа", "отделка: Кухня", "отделка: Холл"]
