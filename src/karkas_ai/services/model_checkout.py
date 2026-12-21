"""The Pascal project edited in a local stock editor and returned (plan К11).

Whoever may edit the model takes the master project for editing: the portal keeps the version
given out (``base.json``) and a one-time secret link from which the local stock editor imports
it (``/import?src=…``, a cross-origin fetch). The person works without the server and exports
the project from their editor («Export Scene (JSON)»: ``{nodes, rootNodeIds}``, node ids kept).

On return the portal compares three versions by node id: the one given out, the returned one
and the one in the portal now.

- Furniture, light and own models (``pascal_house.is_carried``) and finishes (the fields the
  editor's Paint writes: ``slots``, ``…Material``/``…MaterialPreset``, face regions, trims;
  names) go in as a new version of the project, written over the version read
  (``PUT /api/scenes/<id>`` with ``expectedVersion``: a save in between is refused, never
  overwritten).
- Walls, openings, floors and rooms never change this way: each change becomes an issue
  «было → станет» whose move goes to the ГИП (the sizes change only through a decision and a
  rebuild, as everywhere in the portal). What the editor recomputes after a wall moves (room,
  floor and ceiling contours) and the openings of a wall added or removed are part of that
  wall's issue, not issues of their own.
- The editor's export leaves out the project's own materials and collections: a finish that
  points at a material made at home (``scene:<id>`` unknown to the portal) cannot be carried
  and is reported, never written as a dangling reference.
- A piece changed both in the returned file and in the portal is a conflict: the person
  chooses «Ваше» or «Из портала»; without a choice the portal's version stays.

The served file carries the checkout's number in the site's metadata, so a file from another
project or another checkout is refused. Every take, return and release is recorded.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from karkas_ai.db import transaction
from karkas_ai.db.schema import model_checkouts
from karkas_ai.services.auth import Principal
from karkas_ai.services.furnish_takeoff import CATALOG_DIR
from karkas_ai.services.pascal_house import is_carried

MARKER = "karkasCheckout"
MAX_FILE_BYTES = 10 * 1024 * 1024  # the stock editor's own import limit

# Fields of a node that are its look, not its size: they go in with the return. The list is
# the stock editor's own (1.1.6): Paint writes `slots` (and `…MaterialPreset` on a roof); any
# field not named here is treated as the node's make and becomes an issue.
_LOOK = frozenset(
    {
        "name",
        "slots",
        "faceRegions",
        "finishScripts",
        "legacyFaceMaterials",
        "skirting",
        "crown",
        "chairRail",
        "color",
        "floorFinish",
        "wallFinish",
        "ceilingFinish",
        "floorStepFinish",
        "floorEdgeFinish",
    }
)
_LOOK_SUFFIX = re.compile(r"(?:^m|M)aterial(?:Preset)?$")
# Never compared: derived from parentId, or the portal's own bookkeeping.
_IGNORED = frozenset({"children", "metadata", "object"})
# What the editor recomputes by itself on a node drawn from the walls (`autoFromWalls`).
_DERIVED = frozenset(
    {
        "polygon",
        "holes",
        "holeMetadata",
        "boundary",
        "boundaryWallIds",
        "boundarySeparatorIds",
        "seed",
        "enclosureStatus",
        "zoneIds",
        "associatedZoneIds",
        "openingIds",
    }
)
_OWN_MATERIAL = "scene:"
OWN_COLOUR = "свой цвет, созданный у себя: редактор не кладёт его в файл"


def _is_look(key: str) -> bool:
    return key in _LOOK or bool(_LOOK_SUFFIX.search(key))


TYPE_LABELS = {
    "wall": "Стена",
    "window": "Окно",
    "door": "Дверь",
    "slab": "Перекрытие",
    "roof": "Крыша",
    "roof-segment": "Скат крыши",
    "level": "Этаж",
    "zone": "Помещение",
    "ceiling": "Потолок",
    "site": "Участок",
    "building": "Дом",
    "imported-mesh": "Окружение участка",
    "item": "Предмет",
}
_SIZE_LABELS = {
    "width": "ширина",
    "height": "высота",
    "thickness": "толщина",
    "depth": "глубина",
    "elevation": "отметка",
}
_PLACE_KEYS = frozenset({"start", "end", "position", "rotation", "polygon", "holes"})


class CheckoutError(Exception):
    """Something a person can fix, said in their words (HTTP 409/400 at the API)."""


@dataclass
class Change:
    node_id: str
    kind: str  # furnish | finish | shell | skipped
    label: str
    detail: str
    fields: list[str] = field(default_factory=list)
    conflict: bool = False
    node_type: str = ""
    theirs: str = ""  # for a conflict: what the portal did with the same piece meanwhile


@dataclass
class Comparison:
    furnish: list[Change]
    finish: list[Change]
    shell: list[Change]
    portal_changed_since: bool
    # Finishes that cannot be carried: they point at a material the file does not hold.
    skipped: list[Change] = field(default_factory=list)

    @property
    def conflicts(self) -> list[Change]:
        return [c for c in (*self.furnish, *self.finish) if c.conflict]


def _now() -> datetime:
    return datetime.now(UTC)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def checkout_dir(wip_dir: Path, checkout_id: int) -> Path:
    return wip_dir / "D01_Architecture_Layout" / "pascal" / "checkouts" / str(checkout_id)


def _row(conn: Any, project: str) -> Any:
    return conn.execute(
        select(model_checkouts).where(
            model_checkouts.c.project == project, model_checkouts.c.state == "out"
        )
    ).first()


def current(project: str) -> dict[str, Any] | None:
    """The open checkout of the project, if anyone has it."""
    with transaction() as conn:
        row = _row(conn, project)
    return dict(row._mapping) if row is not None else None


def last_closed(project: str) -> dict[str, Any] | None:
    with transaction() as conn:
        row = conn.execute(
            select(model_checkouts)
            .where(model_checkouts.c.project == project, model_checkouts.c.state != "out")
            .order_by(model_checkouts.c.id.desc())
            .limit(1)
        ).first()
    return dict(row._mapping) if row is not None else None


def take(
    wip_dir: Path, project: str, scene: dict[str, Any], principal: Principal, party: str
) -> tuple[dict[str, Any], str]:
    """Give the project out at its current version; return the record and the file's secret."""
    token = secrets.token_urlsafe(32)
    try:
        with transaction() as conn:
            if _row(conn, project) is not None:
                raise CheckoutError("Проект уже на правке. Дождитесь, когда его вернут.")
            checkout_id = int(
                conn.execute(
                    insert(model_checkouts)
                    .values(
                        project=project,
                        base_version=int(scene["version"]),
                        token_hash=_hash(token),
                        taken_by_name=principal.name,
                        taken_by_party=party,
                    )
                    .returning(model_checkouts.c.id)
                ).scalar_one()
            )
            graph = copy.deepcopy(scene["graph"])
            _mark(graph, checkout_id)
            folder = checkout_dir(wip_dir, checkout_id)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "base.json").write_text(
                json.dumps(graph, ensure_ascii=False), encoding="utf-8"
            )
            row = conn.execute(
                select(model_checkouts).where(model_checkouts.c.id == checkout_id)
            ).one()
    except IntegrityError as exc:  # two people pressed at once
        raise CheckoutError("Проект уже на правке. Дождитесь, когда его вернут.") from exc
    return dict(row._mapping), token


def _mark(graph: dict[str, Any], checkout_id: int) -> None:
    for root in graph.get("rootNodeIds") or []:
        node = graph["nodes"].get(root)
        if node is not None:
            node["metadata"] = {**(node.get("metadata") or {}), MARKER: checkout_id}


def _marks(graph: dict[str, Any]) -> set[Any]:
    out = set()
    for root in graph.get("rootNodeIds") or []:
        meta = (graph.get("nodes", {}).get(root) or {}).get("metadata") or {}
        if MARKER in meta:
            out.add(meta[MARKER])
    return out


def relink(project: str, party: str) -> tuple[dict[str, Any], str]:
    """A fresh secret link to the file given out, for the one who has it (the earlier link
    stops working): the editor was not running, or the page was reloaded."""
    token = secrets.token_urlsafe(32)
    with transaction() as conn:
        row = _row(conn, project)
        if row is None or row.taken_by_party != party:
            raise CheckoutError("Проект не у вас на правке.")
        conn.execute(
            update(model_checkouts)
            .where(model_checkouts.c.id == row.id)
            .values(token_hash=_hash(token))
        )
    return dict(row._mapping), token


def base_file(wip_dir: Path, project: str, token: str) -> Path:
    """The file the local editor imports, by its secret link; only while it is out."""
    record = current(project)
    if record is None or not secrets.compare_digest(record["token_hash"], _hash(token)):
        raise CheckoutError("Ссылка устарела: возьмите проект на правку заново.")
    return checkout_dir(wip_dir, int(record["id"])) / "base.json"


def read_returned(raw: bytes, record: dict[str, Any]) -> dict[str, Any]:
    """The file from the local editor, checked to be this project at this checkout."""
    if len(raw) > MAX_FILE_BYTES:
        raise CheckoutError("Файл больше 10 МБ: это не проект из редактора.")
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CheckoutError("Это не файл проекта: выгрузите его из редактора заново.") from exc
    if not isinstance(data, dict):
        raise CheckoutError("Это не файл проекта: выгрузите его из редактора заново.")
    inner = data.get("graph")
    graph: dict[str, Any] = inner if isinstance(inner, dict) else data
    if not isinstance(graph.get("nodes"), dict) or not isinstance(graph.get("rootNodeIds"), list):
        raise CheckoutError("Это не файл проекта: выгрузите его из редактора заново.")
    if record["id"] not in _marks(graph):
        raise CheckoutError(
            "Файл не от этой правки: выгрузите тот проект, который брали из портала."
        )
    return graph


def _changed(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    return sorted(k for k in set(a) | set(b) if k not in _IGNORED and a.get(k) != b.get(k))


def item_names(repo_root: Path) -> dict[str, str]:
    """The catalog's names in Russian, as the takeoff by the model says them."""
    path = repo_root / CATALOG_DIR / "item-names-ru.json"
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def _label(node: dict[str, Any], graph: dict[str, Any], names: dict[str, str]) -> str:
    kind = TYPE_LABELS.get(str(node.get("type")), "Элемент")
    if node.get("type") == "item":
        raw_asset = node.get("asset")
        asset: dict[str, Any] = raw_asset if isinstance(raw_asset, dict) else {}
        name = names.get(str(asset.get("id") or "")) or node.get("name")
        room = _room_of(node, graph)
        said = f"{kind} «{name}»" if name else kind
        return f"{said} в помещении «{room}»" if room else said
    if node.get("type") == "zone" and node.get("name"):
        return f"{kind} «{node['name']}»"
    room = _room_of(node, graph)
    return f"{kind} в помещении «{room}»" if room else kind


def _point(node: dict[str, Any], graph: dict[str, Any]) -> tuple[float, float] | None:
    nodes = graph["nodes"]
    if isinstance(node.get("start"), list) and isinstance(node.get("end"), list):
        return (
            (node["start"][0] + node["end"][0]) / 2,
            (node["start"][1] + node["end"][1]) / 2,
        )
    wall = nodes.get(node.get("wallId") or node.get("parentId") or "") or {}
    pos = node.get("position")
    if wall.get("type") == "wall" and isinstance(pos, list):
        (x0, z0), (x1, z1) = wall["start"], wall["end"]
        length = ((x1 - x0) ** 2 + (z1 - z0) ** 2) ** 0.5 or 1.0
        return x0 + (x1 - x0) * pos[0] / length, z0 + (z1 - z0) * pos[0] / length
    if isinstance(pos, list) and len(pos) == 3:
        return pos[0], pos[2]
    return None


def _inside(p: tuple[float, float], polygon: list[list[float]]) -> bool:
    x, z = p
    hit = False
    for (x0, z0), (x1, z1) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        if (z0 > z) != (z1 > z) and x < x0 + (z - z0) * (x1 - x0) / (z1 - z0):
            hit = not hit
    return hit


def zone_of(node: dict[str, Any], graph: dict[str, Any]) -> dict[str, Any] | None:
    """The room a node stands in (or, for a wall or an opening, one beside it)."""
    own = graph["nodes"].get(node.get("zoneId") or "")
    if own is not None and own.get("type") == "zone" and own.get("name"):
        return dict(own)
    p = _point(node, graph)
    if p is None:
        return None
    for zone in graph["nodes"].values():
        if zone.get("type") != "zone" or not zone.get("name"):
            continue
        polygon = zone.get("polygon") or []
        # a wall or an opening lies on the boundary: look a little to each side of it
        for dx, dz in ((0.0, 0.0), (0.3, 0.0), (-0.3, 0.0), (0.0, 0.3), (0.0, -0.3)):
            if len(polygon) >= 3 and _inside((p[0] + dx, p[1] + dz), polygon):
                return dict(zone)
    return None


def _room_of(node: dict[str, Any], graph: dict[str, Any]) -> str | None:
    zone = zone_of(node, graph)
    return str(zone["name"]) if zone else None


def _shift(before: dict[str, Any], after: dict[str, Any]) -> str:
    """«было → станет» of a place in words: how far a wall or an opening went."""
    try:
        if before.get("type") == "wall":
            (ax, az), (bx, bz) = before["start"], before["end"]
            (cx, cz), (dx, dz) = after["start"], after["end"]
            by_start, by_end = (cx - ax, cz - az), (dx - bx, dz - bz)
            if abs(by_start[0] - by_end[0]) < 0.001 and abs(by_start[1] - by_end[1]) < 0.001:
                return f"сдвинута на {_mm((by_start[0] ** 2 + by_start[1] ** 2) ** 0.5)} мм"
            was = ((bx - ax) ** 2 + (bz - az) ** 2) ** 0.5
            now = ((dx - cx) ** 2 + (dz - cz) ** 2) ** 0.5
            if abs(was - now) >= 0.001:
                return f"длина {_mm(was)} → {_mm(now)} мм"
            return "повёрнута или перенесена"
        if before.get("type") in ("window", "door"):
            was, now = before["position"], after["position"]
            parts = []
            if abs(now[0] - was[0]) >= 0.001:
                parts.append(f"сдвиг вдоль стены на {_mm(abs(now[0] - was[0]))} мм")
            if abs(now[1] - was[1]) >= 0.001:
                parts.append(f"по высоте {_mm(was[1])} → {_mm(now[1])} мм")
            if parts:
                return ", ".join(parts)
    except (KeyError, TypeError, IndexError, ValueError):
        pass
    return "изменён контур" if before.get("type") == "zone" else "перенесено"


def rooms_touched(comparison: Comparison, graph: dict[str, Any], mine: dict[str, Any]) -> set[str]:
    """Ids of the rooms whose furniture, light or finishes changed: their photos are redrawn."""
    out = set()
    for change in (*comparison.furnish, *comparison.finish):
        node = graph["nodes"].get(change.node_id) or mine["nodes"].get(change.node_id)
        if node is None:
            continue
        zone = node if node.get("type") == "zone" else zone_of(node, graph)
        if zone is not None:
            out.add(str(zone["id"]))
    return out


def _mm(value: Any) -> str:
    return f"{round(float(value) * 1000):d}"


def _size_story(before: dict[str, Any], after: dict[str, Any], keys: list[str]) -> str:
    parts = []
    for key in keys:
        numbers = isinstance(before.get(key), int | float) and isinstance(
            after.get(key), int | float
        )
        if key in _SIZE_LABELS and numbers:
            parts.append(f"{_SIZE_LABELS[key]} {_mm(before[key])} → {_mm(after[key])} мм")
    if any(k in _PLACE_KEYS for k in keys):
        parts.append(_shift(before, after))
    if any(k not in _SIZE_LABELS and k not in _PLACE_KEYS for k in keys):
        parts.append("изменено устройство")
    return ", ".join(parts)


def _sizes(node: dict[str, Any]) -> str:
    """The sizes of a node proposed or removed, for the issue: «900 × 2100 мм»."""
    width, height = node.get("width"), node.get("height")
    if isinstance(width, int | float) and isinstance(height, int | float):
        return f"{_mm(width)} × {_mm(height)} мм"
    start, end = node.get("start"), node.get("end")
    if isinstance(start, list) and isinstance(end, list):
        length = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        thick = node.get("thickness")
        tail = f", толщина {_mm(thick)} мм" if isinstance(thick, int | float) else ""
        return f"длина {_mm(length)} мм{tail}"
    return ""


def _unknown_material(value: Any, known: set[str]) -> bool:
    """Does the value point at a project material the portal does not have?"""
    if isinstance(value, str):
        return value.startswith(_OWN_MATERIAL) and value[len(_OWN_MATERIAL) :] not in known
    if isinstance(value, dict):
        return any(_unknown_material(v, known) for v in value.values())
    if isinstance(value, list):
        return any(_unknown_material(v, known) for v in value)
    return False


_ABSENT: Any = object()


def _carried_value(key: str, mine: Any, portal: Any, known: set[str]) -> Any:
    """The returned value of a look field without what cannot be carried: a slot painted with
    an unknown material keeps the portal's finish; any other such field stays the portal's."""
    if not _unknown_material(mine, known):
        return mine
    if key == "slots" and isinstance(mine, dict):
        theirs = portal if isinstance(portal, dict) else {}
        out = {}
        for slot, finish in mine.items():
            if not _unknown_material(finish, known):
                out[slot] = finish
            elif slot in theirs:
                out[slot] = theirs[slot]
        return out or _ABSENT
    return portal


def _materials(graph: dict[str, Any]) -> set[str]:
    return set(graph.get("materials") or {})


def _look_after(
    after: dict[str, Any], now: dict[str, Any] | None, keys: list[str], known: set[str]
) -> dict[str, Any]:
    """Look fields as they would be written (see `_carried_value`); `_ABSENT` = no field."""
    theirs = now or {}
    return {
        k: _carried_value(k, after.get(k, _ABSENT), theirs.get(k, _ABSENT), known) for k in keys
    }


def compare(
    base: dict[str, Any],
    mine: dict[str, Any],
    portal: dict[str, Any],
    names: dict[str, str] | None = None,
) -> Comparison:
    """What the returned file changes against the version given out, and what of it the
    portal changed meanwhile (by node id). `names`: the catalog's names of pieces in Russian."""
    b, m, p = base["nodes"], mine["nodes"], portal["nodes"]
    names = names or {}
    known = _materials(portal)
    furnish: list[Change] = []
    finish: list[Change] = []
    shell: list[Change] = []
    skipped: list[Change] = []
    for node_id in sorted(set(b) | set(m)):
        before, after = b.get(node_id), m.get(node_id)
        if before is not None and after is not None and not _changed(before, after):
            continue
        node = after or before
        assert node is not None
        kind = str(node.get("type") or "")
        now = p.get(node_id)
        moved_in_portal = (before or None) != (now or None)
        if is_carried(node):
            if before is None:
                detail = "добавлено"
            elif after is None:
                detail = "убрано"
            else:
                detail = "передвинуто или изменено"
            graph = mine if after is not None else base
            label = _label(node, graph, names)
            furnish.append(
                Change(
                    node_id,
                    "furnish",
                    label,
                    detail,
                    conflict=moved_in_portal and (after or None) != (now or None),
                    node_type=kind,
                    theirs="убрано" if now is None else "передвинуто или изменено",
                )
            )
            if after is not None and _unknown_material(after.get("slots"), known):
                skipped.append(Change(node_id, "skipped", label, OWN_COLOUR, node_type=kind))
            continue
        if before is None or after is None:
            sizes = _sizes(node)
            verb = "предложено добавить" if before is None else "предложено убрать"
            shell.append(
                Change(
                    node_id,
                    "shell",
                    _label(node, mine if after is not None else base, names),
                    f"{verb}: {sizes}" if sizes else verb,
                    node_type=kind,
                )
            )
            continue
        keys = _changed(before, after)
        look = [k for k in keys if _is_look(k)]
        size = [k for k in keys if k not in look]
        if look:
            label = _label(after, mine, names)
            written = _look_after(after, now, look, known)
            if any(written[k] is not after.get(k, _ABSENT) for k in look):
                skipped.append(Change(node_id, "skipped", label, OWN_COLOUR, node_type=kind))
            # what is left to write once the unknown materials are set aside
            theirs = now or {}
            look = [k for k in look if written[k] != theirs.get(k, _ABSENT) or now is None]
            look = [k for k in look if written[k] != before.get(k, _ABSENT)]
        if look:
            same_now = now is not None and all(now.get(k) == after.get(k) for k in look)
            touched = now is None or any(now.get(k) != before.get(k) for k in look)
            finish.append(
                Change(
                    node_id,
                    "finish",
                    _label(after, mine, names),
                    "отделка или название",
                    fields=look,
                    conflict=touched and not same_now,
                    node_type=kind,
                    theirs="убрано" if now is None else "отделка или название",
                )
            )
        if size:
            shell.append(
                Change(
                    node_id,
                    "shell",
                    _label(before, base, names),
                    _size_story(before, after, size),
                    fields=size,
                    node_type=kind,
                )
            )
    # The portal's own changes since the file was given out (the checkout mark aside).
    changed_since = set(b) != set(p) or any(_changed(b[k], p[k]) for k in b)
    return Comparison(
        furnish,
        finish,
        _own_issues(shell, base, mine),
        portal_changed_since=changed_since,
        skipped=skipped,
    )


def _own_issues(shell: list[Change], base: dict[str, Any], mine: dict[str, Any]) -> list[Change]:
    """Shell changes that are issues of their own: what follows from another change is folded
    into it (the openings of a wall added or removed; contours the editor redrew)."""
    b, m = base["nodes"], mine["nodes"]
    whole = {c.node_id for c in shell if not c.fields}  # added or removed as a whole
    walls_changed = any(c.node_type == "wall" for c in shell)
    out: list[Change] = []
    with_openings: dict[str, int] = {}
    for change in shell:
        node = m.get(change.node_id) or b.get(change.node_id) or {}
        host = node.get("wallId") or node.get("parentId")
        if not change.fields and host in whole:
            with_openings[host] = with_openings.get(host, 0) + 1
            continue
        redrawn = bool(node.get("autoFromWalls")) and set(change.fields) <= _DERIVED
        if walls_changed and redrawn:
            continue
        out.append(change)
    for change in out:
        count = with_openings.get(change.node_id)
        if count:
            inside = "проёмами" if change.node_type == "wall" else "тем, что внутри"
            change.detail += f", вместе с {inside} ({count})"
    return out


def merge(
    base: dict[str, Any],
    mine: dict[str, Any],
    portal: dict[str, Any],
    comparison: Comparison,
    keep_mine: set[str],
) -> tuple[dict[str, Any], list[str]]:
    """The portal's graph with the accepted changes; and pieces that found no place."""
    graph = copy.deepcopy(portal)
    nodes: dict[str, Any] = graph["nodes"]
    known = _materials(portal)
    collections = set(portal.get("collections") or {})
    lost: list[str] = []

    def detach(node_id: str) -> None:
        node = nodes.get(node_id)
        if node is None:
            return
        parent = nodes.get(node.get("parentId") or "")
        if parent is not None and node_id in (parent.get("children") or []):
            parent["children"] = [c for c in parent["children"] if c != node_id]

    def attach(node_id: str) -> None:
        node = nodes[node_id]
        parent = nodes.get(node.get("parentId") or "")
        children = parent.get("children") if parent is not None else None
        if isinstance(children, list) and node_id not in children:
            children.append(node_id)

    def drop(node_id: str) -> None:
        for child in list((nodes.get(node_id) or {}).get("children") or []):
            if child in nodes and is_carried(nodes[child]):
                drop(child)
        detach(node_id)
        nodes.pop(node_id, None)

    # Parents first: a piece added on a piece added (a lamp on a new table) waits for it.
    pending = [c for c in comparison.furnish if not (c.conflict and c.node_id not in keep_mine)]
    while pending:
        waiting = []
        for change in pending:
            after = mine["nodes"].get(change.node_id)
            if after is None:
                drop(change.node_id)
                continue
            if (after.get("parentId") or "") not in nodes:
                waiting.append(change)
                continue
            detach(change.node_id)
            node = copy.deepcopy(after)
            theirs = nodes.get(change.node_id) or {}
            if "slots" in node:
                slots = _carried_value("slots", node["slots"], theirs.get("slots", _ABSENT), known)
                if slots is _ABSENT:
                    del node["slots"]
                else:
                    node["slots"] = slots
            if isinstance(node.get("collectionIds"), list):
                node["collectionIds"] = [c for c in node["collectionIds"] if c in collections]
            if isinstance(node.get("children"), list):
                kept = (nodes.get(change.node_id) or {}).get("children") or []
                node["children"] = [c for c in node["children"] if c in nodes or c in mine["nodes"]]
                node["children"] += [c for c in kept if c in nodes and c not in node["children"]]
            nodes[change.node_id] = node
            attach(change.node_id)
        if len(waiting) == len(pending):
            lost.extend(c.label for c in waiting)
            break
        pending = waiting
    # children lists point only at nodes that exist
    for node in nodes.values():
        if isinstance(node.get("children"), list):
            node["children"] = [c for c in node["children"] if c in nodes]

    for change in comparison.finish:
        if change.conflict and change.node_id not in keep_mine:
            continue
        target, after = nodes.get(change.node_id), mine["nodes"][change.node_id]
        if target is None:
            lost.append(change.label)
            continue
        for key, value in _look_after(after, target, change.fields, known).items():
            if value is _ABSENT:
                target.pop(key, None)
            else:
                target[key] = copy.deepcopy(value)
    return graph, lost


def close(
    record_id: int, principal: Principal, state: str, result: dict[str, Any] | None = None
) -> None:
    with transaction() as conn:
        done = conn.execute(
            update(model_checkouts)
            .where(model_checkouts.c.id == record_id, model_checkouts.c.state == "out")
            .values(
                state=state,
                closed_by_name=principal.name,
                closed_at=_now(),
                result=result or {},
            )
        ).rowcount
    if not done:
        raise CheckoutError("Проект уже не на правке.")


def describe(comparison: Comparison) -> dict[str, Any]:
    def rows(changes: list[Change]) -> list[dict[str, Any]]:
        return [
            {
                "node_id": c.node_id,
                "label": c.label,
                "detail": c.detail,
                "conflict": c.conflict,
                **({"theirs": c.theirs} if c.conflict else {}),
            }
            for c in changes
        ]

    return {
        "furnish": rows(comparison.furnish),
        "finish": rows(comparison.finish),
        "shell": rows(comparison.shell),
        "skipped": rows(comparison.skipped),
        "portal_changed_since": comparison.portal_changed_since,
    }
