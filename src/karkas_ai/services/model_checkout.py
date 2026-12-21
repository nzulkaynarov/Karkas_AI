"""The Pascal project edited in a local stock editor and returned (plan К11).

Whoever may edit the model takes the master project for editing: the portal keeps the version
given out (``base.json``) and a one-time secret link from which the local stock editor imports
it (``/import?src=…``, a cross-origin fetch). The person works without the server and exports
the project from their editor («Export Scene (JSON)»: ``{nodes, rootNodeIds}``, node ids kept).

On return the portal compares three versions by node id: the one given out, the returned one
and the one in the portal now.

- Furniture, light and own models (``pascal_house.is_carried``) and finishes (material, finish
  and colour fields, names) go in as a new version of the project, written over the version
  read (``PUT /api/scenes/<id>`` with ``expectedVersion``: a save in between is refused, never
  overwritten).
- Walls, openings, floors and rooms never change this way: each change becomes an issue
  «было → станет» whose move goes to the ГИП (the sizes change only through a decision and a
  rebuild, as everywhere in the portal).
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
from karkas_ai.services.pascal_house import is_carried

MARKER = "karkasCheckout"
MAX_FILE_BYTES = 10 * 1024 * 1024  # the stock editor's own import limit

# Fields of a node that are its look, not its size: they go in with the return.
_FINISH = re.compile(r"material|finish|colou?r|paint|texture|surface", re.IGNORECASE)
_FREE = frozenset({"name"})
# Never compared: derived from parentId, or the portal's own bookkeeping.
_IGNORED = frozenset({"children", "metadata", "object"})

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
    kind: str  # furnish | finish | shell
    label: str
    detail: str
    fields: list[str] = field(default_factory=list)
    conflict: bool = False


@dataclass
class Comparison:
    furnish: list[Change]
    finish: list[Change]
    shell: list[Change]
    portal_changed_since: bool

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
    graph = data.get("graph") if isinstance(data.get("graph"), dict) else data
    if not isinstance(graph.get("nodes"), dict) or not isinstance(graph.get("rootNodeIds"), list):
        raise CheckoutError("Это не файл проекта: выгрузите его из редактора заново.")
    if record["id"] not in _marks(graph):
        raise CheckoutError(
            "Файл не от этой правки: выгрузите тот проект, который брали из портала."
        )
    return graph


def _changed(a: dict[str, Any], b: dict[str, Any]) -> list[str]:
    return sorted(k for k in set(a) | set(b) if k not in _IGNORED and a.get(k) != b.get(k))


def _label(node: dict[str, Any], graph: dict[str, Any]) -> str:
    kind = TYPE_LABELS.get(str(node.get("type")), "Элемент")
    if node.get("type") in ("zone", "item") and node.get("name"):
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
                return zone
    return None


def _room_of(node: dict[str, Any], graph: dict[str, Any]) -> str | None:
    zone = zone_of(node, graph)
    return str(zone["name"]) if zone else None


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
        parts.append("перенесено" if before.get("type") != "zone" else "изменён контур")
    if any(k not in _SIZE_LABELS and k not in _PLACE_KEYS for k in keys):
        parts.append("изменены другие размеры")
    return ", ".join(parts)


def compare(base: dict[str, Any], mine: dict[str, Any], portal: dict[str, Any]) -> Comparison:
    """What the returned file changes against the version given out, and what of it the
    portal changed meanwhile (by node id)."""
    b, m, p = base["nodes"], mine["nodes"], portal["nodes"]
    furnish: list[Change] = []
    finish: list[Change] = []
    shell: list[Change] = []
    for node_id in sorted(set(b) | set(m)):
        before, after = b.get(node_id), m.get(node_id)
        if before is not None and after is not None and not _changed(before, after):
            continue
        node = after or before
        assert node is not None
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
            furnish.append(
                Change(
                    node_id,
                    "furnish",
                    _label(node, graph),
                    detail,
                    conflict=moved_in_portal and (after or None) != (now or None),
                )
            )
            continue
        if before is None or after is None:
            shell.append(
                Change(
                    node_id,
                    "shell",
                    _label(node, mine if after is not None else base),
                    "предложено добавить" if before is None else "предложено убрать",
                )
            )
            continue
        keys = _changed(before, after)
        look = [k for k in keys if k in _FREE or _FINISH.search(k)]
        size = [k for k in keys if k not in look]
        if look:
            same_now = now is not None and all(now.get(k) == after.get(k) for k in look)
            touched = now is None or any(now.get(k) != before.get(k) for k in look)
            finish.append(
                Change(
                    node_id,
                    "finish",
                    _label(after, mine),
                    "отделка или название",
                    fields=look,
                    conflict=touched and not same_now,
                )
            )
        if size:
            shell.append(
                Change(
                    node_id,
                    "shell",
                    _label(before, base),
                    _size_story(before, after, size),
                    fields=size,
                )
            )
    # The portal's own changes since the file was given out (the checkout mark aside).
    changed_since = set(b) != set(p) or any(_changed(b[k], p[k]) for k in b)
    return Comparison(furnish, finish, shell, portal_changed_since=changed_since)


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
        for key in change.fields:
            if key in after:
                target[key] = copy.deepcopy(after[key])
            else:
                target.pop(key, None)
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
            {"node_id": c.node_id, "label": c.label, "detail": c.detail, "conflict": c.conflict}
            for c in changes
        ]

    return {
        "furnish": rows(comparison.furnish),
        "finish": rows(comparison.finish),
        "shell": rows(comparison.shell),
        "portal_changed_since": comparison.portal_changed_since,
    }
