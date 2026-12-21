"""The «Что изменилось» feed for the Today screen.

Built only from records that already exist (package metadata, the base-geometry import
report, LiDAR scan reports and closed issues), so every line points at a real change.
"""

from __future__ import annotations

import json
from pathlib import Path

from karkas_ai.models import ActivityItem
from karkas_ai.services import issue_store
from karkas_ai.services.deliverables_service import PACKAGE_TITLE_MAP
from karkas_ai.services.roomplan_service import list_scans

DEFAULT_LIMIT = 12


def _read_json(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _package_items(deliverables_dir: Path) -> list[ActivityItem]:
    items: list[ActivityItem] = []
    for meta_path in sorted(deliverables_dir.glob("PKG_*/package_meta.json")):
        meta = _read_json(meta_path)
        version = meta.get("current_version")
        updated = meta.get("updated_at")
        if not isinstance(version, str) or not isinstance(updated, str):
            continue
        pkg = meta_path.parent.name
        approved = meta.get("approved_version") == version
        admitted = meta.get("admitted_version") == version
        items.append(
            ActivityItem(
                kind="package",
                title=f"{PACKAGE_TITLE_MAP.get(pkg, pkg)} · {version}",
                detail="Подписан снаружи"
                if approved
                else ("Допущен к подписи" if admitted else "Выпущен черновик"),
                at=updated,
                link=f"/documents/{pkg}",
            )
        )
    return items


def _geometry_item(base_dir: Path) -> list[ActivityItem]:
    report = _read_json(base_dir / "geometry_report.json")
    imported = report.get("imported_at")
    if not isinstance(imported, str):
        return []
    return [
        ActivityItem(
            kind="geometry",
            title="Модель дома пересобрана",
            detail="модель участка и дома",  # people's words, not file names
            at=imported,
            link="/model",
        )
    ]


def _scan_items(repo_root: Path) -> list[ActivityItem]:
    items: list[ActivityItem] = []
    for scan in list_scans(repo_root):
        if scan.demo or not scan.applied_at:
            continue
        room = f"пом. {scan.room_num}" if scan.room_num is not None else "несколько помещений"
        items.append(
            ActivityItem(
                kind="scan",
                title="Применён обмер сканером",
                detail=f"{room} · стен: {scan.walls_count}",
                at=scan.applied_at,
                link=f"/source?tab=measurements&scan={scan.scan_id}",
            )
        )
    return items


def _issue_items(wip_dir: Path) -> list[ActivityItem]:
    items: list[ActivityItem] = []
    for issue in issue_store.list_issues(wip_dir):
        if issue.status not in ("resolved", "rejected"):
            continue
        items.append(
            ActivityItem(
                kind="issue",
                title=f"{issue.number} {issue.title}",
                detail="Решено" if issue.status == "resolved" else "Отклонено",
                at=issue.updated_at,
                link=f"/issues/{issue.id}",
            )
        )
    return items


def list_activity(
    repo_root: Path,
    base_dir: Path,
    wip_dir: Path,
    deliverables_dir: Path,
    limit: int = DEFAULT_LIMIT,
) -> list[ActivityItem]:
    items = [
        *_package_items(deliverables_dir),
        *_geometry_item(base_dir),
        *_scan_items(repo_root),
        *_issue_items(wip_dir),
    ]
    return sorted(items, key=lambda item: item.at, reverse=True)[:limit]
