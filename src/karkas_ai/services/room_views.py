"""Design and visualisation (plan package 2.9).

The designer hands in a view of every room of the model (and of the house from the street)
as a result version of the design assignment: their own picture, or a photo of the model.
Calculation checks that no room is missing; the lead engineer approves; the client is shown
only approved views, and only once every room has one. Finish quantities come from the
rooms of the model.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from sqlalchemy import insert, select, update

from karkas_ai.db import transaction
from karkas_ai.db.schema import client_showings, task_results, tasks
from karkas_ai.models import (
    DesignMaterials,
    DesignViews,
    FinishRow,
    RoomView,
    RoomViewPhoto,
    TaskDetail,
    TaskViewSlot,
)
from karkas_ai.services import pascal_house, photo_render, task_store
from karkas_ai.services.auth import Principal
from karkas_ai.services.pascal_scene import photo_views

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAX_VIEW_BYTES = 25 * 1024 * 1024
STREET = "street-s"
SHOWING = "views"


class ViewsError(ValueError):
    pass


def live_checks(repo_root: Path, scene: dict[str, Any]) -> task_store.LiveChecks:
    """Checks against the model now: the house's sizes are as the last build left them."""
    recorded = pascal_house.recorded_shell(repo_root)
    if recorded is None:
        sizes = (False, "Неизвестно, из каких размеров собран дом в модели: нужна пересборка")
    elif pascal_house.shell_fingerprint(scene) != recorded:
        sizes = (
            False,
            "Стены или проёмы в редакторе изменены. Размеры меняются только через замечание",
        )
    else:
        sizes = (True, "Как после последней сборки дома")
    return {"model_sizes": sizes}


def required(scene: dict[str, Any]) -> list[tuple[str, str]]:
    """The views a design result must have: the house from the street and every room."""
    out = []
    for v in photo_views(scene):
        if v["id"] == STREET:
            out.append((STREET, "Дом с улицы"))
        elif v["id"].startswith("room-"):
            out.append((v["id"], v["label"].removeprefix("Внутри: ")))
    return out


def _photo_label(scene: dict[str, Any]) -> dict[str, str]:
    return {v["id"]: v["label"] for v in photo_views(scene)}


def _photos_by_view(wip_dir: Path, scene: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    labels = _photo_label(scene)
    by_label = {label: key for key, label in labels.items()}
    out: dict[str, list[dict[str, Any]]] = {}
    for rec in photo_render.list_photos(wip_dir, limit=200):
        if rec.get("status") != "done":
            continue
        key = rec.get("view_id") or by_label.get(rec.get("variant", ""))
        if key:
            out.setdefault(key, []).append(rec)
    return out


def _safe(label: str, ext: str) -> str:
    """The file name as the task store keeps it (its own cleaning), so the record matches."""
    return task_store.safe_name(f"Вид {label}{ext}")


def _results(task_id: int) -> list[dict[str, Any]]:
    with transaction() as conn:
        return [
            dict(r)
            for r in conn.execute(
                select(task_results)
                .where(task_results.c.task_id == task_id)
                .order_by(task_results.c.version.desc())
            ).mappings()
        ]


def design_task_id() -> int | None:
    """The latest assignment whose result is room views."""
    with transaction() as conn:
        return conn.execute(
            select(tasks.c.id)
            .where(tasks.c.checks.contains(["room_views"]))
            .order_by(tasks.c.id.desc())
            .limit(1)
        ).scalar()


# ---------- the assignment's panel ----------


def task_slots(
    ctx: task_store.TaskContext, task_id: int, scene: dict[str, Any]
) -> list[TaskViewSlot]:
    latest = next(iter(_results(task_id)), None)
    items = ((latest or {}).get("views") or {}).get("items") or {}
    photos = _photos_by_view(ctx.wip_dir, scene)
    out = []
    for key, label in required(scene):
        item = items.get(key)
        out.append(
            TaskViewSlot(
                key=key,
                label=label,
                file=item["file"] if item else None,
                version=latest["version"] if item and latest else None,
                image_url=(
                    f"/api/tasks/{task_id}/results/{latest['version']}/files/{item['file']}"
                    if item and latest
                    else None
                ),
                photos=[
                    RoomViewPhoto(
                        id=p["id"],
                        at=p.get("finished_at") or p.get("requested_at") or "",
                        image_url=f"/api/furnish-photos/{p['id']}/photo.png",
                    )
                    for p in photos.get(key, [])[:6]
                ],
            )
        )
    return out


def submit(
    ctx: task_store.TaskContext,
    task_id: int,
    principal: Principal,
    scene: dict[str, Any],
    *,
    repo_root: Path,
    uploads: dict[str, tuple[str, bytes]],
    photos: dict[str, str],
    note: str = "",
) -> TaskDetail:
    """A new result version: a view for each room — new, from a model photo, or the previous."""
    need = required(scene)
    keys = {k for k, _ in need}
    unknown = (set(uploads) | set(photos)) - keys
    if unknown:
        raise ViewsError("Такой комнаты в модели нет.")
    latest = next(iter(_results(task_id)), None)
    previous = ((latest or {}).get("views") or {}).get("items") or {}
    files: list[tuple[str, bytes]] = []
    items: dict[str, dict[str, str]] = {}
    for key, label in need:
        if key in uploads:
            name, data = uploads[key]
            ext = Path(name).suffix.lower()
            if ext not in IMAGE_EXT:
                raise ViewsError(f"Вид «{label}»: нужна картинка PNG, JPG или WEBP.")
            if len(data) > MAX_VIEW_BYTES:
                raise ViewsError(f"Вид «{label}» больше 25 МБ.")
        elif key in photos:
            try:
                data = photo_render.photo_image(ctx.wip_dir, photos[key]).read_bytes()
            except photo_render.PhotoNotFoundError as exc:
                raise ViewsError(f"Фото для «{label}» ещё не готово.") from exc
            ext = ".png"
        elif key in previous and latest is not None:
            old = ctx.files_root / str(task_id) / f"v{latest['version']}" / previous[key]["file"]
            if not old.is_file():
                continue
            data, ext = old.read_bytes(), old.suffix.lower()
        else:
            continue
        name = _safe(label, ext)
        files.append((name, data))
        items[key] = {"file": name, "label": label}
    missing = [label for key, label in need if key not in items]
    return task_store.submit_result(
        ctx,
        task_id,
        principal,
        files=files,
        note=note,
        views={"items": items, "missing": missing},
        live=live_checks(repo_root, scene),
    )


# ---------- the views of the project, and the client showing ----------


def _showing() -> dict[str, Any] | None:
    with transaction() as conn:
        row = (
            conn.execute(
                select(client_showings)
                .where(client_showings.c.what == SHOWING, client_showings.c.closed_at.is_(None))
                .order_by(client_showings.c.id.desc())
                .limit(1)
            )
            .mappings()
            .first()
        )
    return dict(row) if row else None


def board(
    ctx: task_store.TaskContext, scene: dict[str, Any], principal: Principal | None
) -> DesignViews:
    need = required(scene)
    showing = _showing()
    task_id = design_task_id()
    guest = principal is None or principal.role == "guest"
    if task_id is None:
        return DesignViews(total=len(need), shown=bool(showing))
    detail = task_store.get_task(ctx, task_id, None)
    results = _results(task_id)
    approved = next((r for r in results if r["status"] == "approved"), None)
    pending = next((r for r in results if r["status"] == "submitted"), None)
    current = {i.key: i.version for i in detail.inputs}
    approved_items = ((approved or {}).get("views") or {}).get("items") or {}
    pending_items = ((pending or {}).get("views") or {}).get("items") or {}

    def outdated(result: dict[str, Any] | None) -> bool:
        made = (result or {}).get("inputs") or {}
        return any(current.get(k) not in (None, v) for k, v in made.items())

    items: list[RoomView] = []
    for key, label in need:
        if not guest and key in pending_items and pending is not None:
            r, state = pending, "review"
        elif key in approved_items and approved is not None:
            r, state = approved, "approved"
        else:
            items.append(RoomView(key=key, label=label, state="none"))
            continue
        items.append(
            RoomView(
                key=key,
                label=label,
                state=state,  # type: ignore[arg-type]
                version=r["version"],
                image_url=f"/api/design/views/{key}/image?v={r['version']}",
                outdated=outdated(r),
            )
        )
    n_approved = sum(1 for k, _ in need if k in approved_items)
    view = DesignViews(
        task_id=task_id,
        task_title=detail.title,
        made_by=(approved or pending or {}).get("made_by"),
        items=items,
        approved=n_approved,
        total=len(need),
        can_change=principal is not None and principal.role == "gip",
        shown=bool(showing),
        shown_at=showing["created_at"].isoformat() if showing else None,
        shown_by=showing["by_name"] if showing else None,
    )
    view.can_show = view.can_change and not view.shown and n_approved == len(need) > 0
    if guest:
        # The client sees approved views only, and only once they are shown.
        view.items = [i for i in items if i.state == "approved"] if showing else []
        view.task_id = view.task_title = None
    return view


def show(ctx: task_store.TaskContext, scene: dict[str, Any], principal: Principal) -> DesignViews:
    view = board(ctx, scene, principal)
    if not view.can_change:
        raise ViewsError("Показ заказчику открывает тот, кто ведёт объект.")
    if view.shown:
        return view
    if not view.can_show:
        raise ViewsError(f"Утверждено видов {view.approved} из {view.total}: показ закрыт.")
    with transaction() as conn:
        conn.execute(
            insert(client_showings).values(
                what=SHOWING,
                by_name=principal.name,
                versions={i.key: i.version for i in view.items},
            )
        )
    return board(ctx, scene, principal)


def close_showing(principal: Principal) -> None:
    if principal.role != "gip":
        raise ViewsError("Показ заказчику закрывает тот, кто ведёт объект.")
    with transaction() as conn:
        conn.execute(
            update(client_showings)
            .where(client_showings.c.what == SHOWING, client_showings.c.closed_at.is_(None))
            .values(closed_at=task_store._now())
        )


def image(
    ctx: task_store.TaskContext,
    scene: dict[str, Any],
    principal: Principal | None,
    key: str,
    version: int | None,
) -> Path:
    view = board(ctx, scene, principal)
    item = next((i for i in view.items if i.key == key and i.version is not None), None)
    task_id = design_task_id()
    if item is None or task_id is None:
        raise ViewsError("Вида нет или он ещё не показан.")
    guest = principal is None or principal.role == "guest"
    use = item.version if guest or version is None else version
    result = next((r for r in _results(task_id) if r["version"] == use), None)
    entry = ((result or {}).get("views") or {}).get("items", {}).get(key)
    if entry is None:
        raise ViewsError("Вида нет в этой версии.")
    return task_store.result_file(ctx, task_id, int(use), entry["file"])  # type: ignore[arg-type]


# ---------- finishes from the model ----------


def _area(polygon: list[list[float]]) -> float:
    return (
        abs(
            sum(
                polygon[i][0] * polygon[(i + 1) % len(polygon)][1]
                - polygon[(i + 1) % len(polygon)][0] * polygon[i][1]
                for i in range(len(polygon))
            )
        )
        / 2
    )


def _perimeter(polygon: list[list[float]]) -> float:
    return sum(math.dist(polygon[i], polygon[(i + 1) % len(polygon)]) for i in range(len(polygon)))


def materials(scene: dict[str, Any]) -> DesignMaterials:
    """Floor, wall and ceiling finish of each room of the model, summed by finish."""
    nodes: dict[str, Any] = scene["nodes"]
    rooms = [
        n
        for n in nodes.values()
        if n.get("type") == "zone"
        and len(n.get("polygon") or []) >= 3
        and n.get("spaceRole", "room") == "room"
    ]
    sums: dict[tuple[str, str], tuple[float, list[str]]] = {}
    bare: list[str] = []
    for room in rooms:
        name = str(room.get("name") or "Помещение")
        polygon = room["polygon"]
        floor = _area(polygon)
        height = float(room.get("ceilingHeight") or 2.7)
        openings = 0.0
        for wall_id in room.get("boundaryWallIds") or []:
            for child in (nodes.get(wall_id) or {}).get("children") or []:
                node = nodes.get(child) or {}
                if node.get("type") in {"window", "door"}:
                    openings += float(node.get("width") or 0) * float(node.get("height") or 0)
        walls = max(_perimeter(polygon) * height - openings, 0.0)
        finishes = {
            "Пол": (str(room.get("floorFinish") or ""), floor),
            "Стены": (str(room.get("wallFinish") or ""), walls),
            "Потолок": (str(room.get("ceilingFinish") or ""), floor),
        }
        if not all(f for f, _ in finishes.values()):
            bare.append(name)
        for surface, (finish, area) in finishes.items():
            total, where = sums.get((surface, finish), (0.0, []))
            sums[(surface, finish)] = (total + area, [*where, name])
    order = {"Пол": 0, "Стены": 1, "Потолок": 2}
    rows = [
        FinishRow(
            surface=surface,  # type: ignore[arg-type]
            finish=finish or "не выбрана",
            chosen=bool(finish),
            rooms=sorted(where),
            area_m2=round(area, 1),
        )
        for (surface, finish), (area, where) in sorted(
            sums.items(), key=lambda kv: (order[kv[0][0]], not kv[0][1], kv[0][1])
        )
    ]
    return DesignMaterials(rows=rows, rooms=len(rooms), rooms_without_finish=sorted(bare))
