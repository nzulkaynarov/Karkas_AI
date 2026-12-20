"""Apple RoomPlan (iPhone LiDAR) Scan-to-BIM puzzle matcher and eh_table updater."""

from __future__ import annotations

import io
import json
import logging
import re
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.models import (
    EhOpeningItem,
    RoomPlanOpeningMatch,
    RoomPlanPuzzleReport,
    RoomPlanWallSummary,
)
from karkas_ai.services.eh_table_service import (
    ROOM_OPENINGS_MAP,
    list_eh_openings,
    update_eh_openings,
)

# RoomPlan room-folder name fragments -> EH room numbers (пом. 1..8)
ROOM_LABEL_HINTS: tuple[tuple[str, tuple[int, ...]], ...] = (
    ("детск", (1,)),
    ("ванн", (2,)),
    ("мастер", (3,)),
    ("спальн", (3,)),
    ("холл", (4,)),
    ("зал", (5,)),
    ("гостин", (5,)),
    ("котельн", (6,)),
    ("санузел", (7,)),
    ("душ", (7,)),
    ("кухн", (8,)),
)

POKA_YOKE_NOTICE = (
    "LiDAR iPhone (±20 мм): точность достаточна для планировки, PKG_01 (электрика), "
    "PKG_02 (ОВ/ВК) и PKG_04 (общестрой). Перед заказом окон и мебели в цех (PKG_03) "
    "обязателен контрольный замер лазерной рулеткой."
)


logger = logging.getLogger(__name__)


def _scans_dir(repo_root: Path) -> Path:
    path = repo_root / "02_WORK_IN_PROGRESS" / "D01_Architecture_Layout" / "lidar_scans"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _extract_confidence(val: Any) -> str:
    if isinstance(val, str):
        return val.lower()
    if isinstance(val, dict):
        for k in ("high", "medium", "low"):
            if k in val:
                return k
    return "medium"


def _center_y_m(tf: Any) -> float | None:
    """Vertical (ARKit Y-up) center of a RoomPlan transform, in metres."""
    if not isinstance(tf, list):
        return None
    if len(tf) == 16 and all(isinstance(v, (int, float)) for v in tf):
        return float(tf[13])
    if len(tf) == 4 and isinstance(tf[3], list) and len(tf[3]) >= 2:
        return float(tf[3][1])
    return None


def _floor_y_mm(data: dict[str, Any]) -> float:
    """Floor elevation in ARKit coordinates (mm).

    ARKit Y=0 is the camera height at session start, NOT the floor. Real RoomPlan v2
    exports place the floor at roughly -1.2..-1.8 m, so sills must be measured from it.
    Falls back to wall bottoms, then to 0.0 for synthetic fixtures without floors.
    """
    for floor in data.get("floors") or []:
        cy = _center_y_m(floor.get("transform"))
        if cy is not None:
            return cy * 1000.0
    bottoms: list[float] = []
    for wall in data.get("walls") or []:
        cy = _center_y_m(wall.get("transform"))
        dims = wall.get("dimensions") or []
        if cy is not None and len(dims) >= 2:
            bottoms.append(cy * 1000.0 - float(dims[1]) * 500.0)
    return sum(bottoms) / len(bottoms) if bottoms else 0.0


def _extract_sill_mm(
    entry: dict[str, Any], height_mm: float, is_door: bool, floor_y_mm: float = 0.0
) -> float:
    if is_door:
        return 0.0
    if "sill_m" in entry:
        return max(0.0, round(float(entry["sill_m"]) * 1000.0))
    if "sill_mm" in entry:
        return max(0.0, round(float(entry["sill_mm"])))
    center_y_m = _center_y_m(entry.get("transform"))
    if center_y_m is not None:
        sill_mm = center_y_m * 1000.0 - height_mm / 2.0 - floor_y_mm
        return max(0.0, round(sill_mm))
    return 0.0


def _decode_zip_name(info: zipfile.ZipInfo) -> str:
    """Decode macOS Finder zips that store UTF-8 names without the UTF-8 flag (CP437)."""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def _normalize_room(data: dict[str, Any], room_label: str) -> dict[str, Any]:
    """Pre-compute floor-referenced sills so rooms with different ARKit origins can be merged."""
    floor_y = _floor_y_mm(data)
    for cat in ("windows", "doors", "openings"):
        for entry in data.get(cat) or []:
            dims = entry.get("dimensions") or [0.0, 0.0]
            if len(dims) < 2 or "sill_mm" in entry or "sill_m" in entry:
                continue
            h_mm = float(dims[1]) * 1000.0
            entry["sill_mm"] = _extract_sill_mm(entry, h_mm, is_door=False, floor_y_mm=floor_y)
            entry["room_label"] = room_label
    return data


def _rooms_for_label(label: str) -> list[int]:
    """Map a RoomPlan folder name (e.g. 'Кухня', 'Мастер спальня+детская') to EH rooms."""
    low = label.lower()
    found: list[int] = []
    for hint, nums in ROOM_LABEL_HINTS:
        if hint in low:
            found.extend(n for n in nums if n not in found)
    return found


def _group_by_room(
    data: dict[str, Any], room_num: int | None
) -> list[tuple[list[int], dict[str, Any]]]:
    """Split merged scan entries by source room folder for room-scoped matching."""
    if room_num is not None:
        return [([room_num] if room_num in ROOM_OPENINGS_MAP else [], data)]
    buckets: dict[str, dict[str, list[Any]]] = {}
    for cat in ("windows", "doors", "openings"):
        for entry in data.get(cat) or []:
            label = str(entry.get("room_label") or "")
            bucket = buckets.setdefault(label, {"windows": [], "doors": [], "openings": []})
            bucket[cat].append(entry)
    return [(_rooms_for_label(label), dict(payload)) for label, payload in buckets.items()]


def _merge_rooms(rooms: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not rooms:
        return None
    if len(rooms) == 1:
        return rooms[0]
    merged: dict[str, Any] = {"walls": [], "windows": [], "doors": [], "openings": []}
    for room in rooms:
        for key in merged:
            merged[key].extend(room.get(key) or [])
    return merged


def _read_roomplan_payload(
    filename: str,
    content: bytes,
    scans_dir: Path,
    scan_id: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Read CapturedRoom JSON and optional USDZ from .json, .zip, or .usdz upload."""
    lower = filename.lower()
    usdz_saved: str | None = None

    if lower.endswith(".json"):
        data = json.loads(content.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("CapturedRoom JSON root must be an object.")
        return _normalize_room(data, Path(filename).stem), None

    if lower.endswith(".usdz"):
        usdz_saved = f"{scan_id}_{Path(filename).name}"
        (scans_dir / usdz_saved).write_bytes(content)
        return None, usdz_saved

    if lower.endswith(".zip"):
        rooms: list[dict[str, Any]] = []
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                decoded = _decode_zip_name(member)
                parts = Path(decoded).parts
                member_name = parts[-1] if parts else ""
                if (
                    not member_name
                    or ".." in parts
                    or "__MACOSX" in parts
                    or member_name.startswith("._")
                ):
                    continue
                room_label = parts[-2].strip() if len(parts) >= 2 else Path(member_name).stem
                if member_name.lower().endswith(".json"):
                    candidate = json.loads(zf.read(member).decode("utf-8"))
                    if isinstance(candidate, dict) and any(
                        k in candidate for k in ("walls", "windows", "doors", "openings")
                    ):
                        rooms.append(_normalize_room(candidate, room_label))
                elif member_name.lower().endswith(".usdz") and usdz_saved is None:
                    usdz_saved = f"{scan_id}_{member_name}"
                    (scans_dir / usdz_saved).write_bytes(zf.read(member))
        return _merge_rooms(rooms), usdz_saved

    raise ValueError("Поддерживаются только файлы RoomPlan: .json, .usdz или .zip.")


def _match_openings(
    scanned: list[dict[str, Any]],
    kind: str,
    candidates: list[EhOpeningItem],
) -> list[RoomPlanOpeningMatch]:
    """Pair scanned RoomPlan openings with closest existing eh_table openings by width."""
    remaining = list(candidates)
    matches: list[RoomPlanOpeningMatch] = []

    for idx, entry in enumerate(scanned, start=1):
        dims = entry.get("dimensions") or [0.0, 0.0, 0.0]
        if len(dims) < 2:
            continue
        width_mm = round(float(dims[0]) * 1000.0)
        height_mm = round(float(dims[1]) * 1000.0)
        is_door = kind in {"door", "opening"}
        sill_mm = _extract_sill_mm(entry, height_mm, is_door=is_door)
        conf = _extract_confidence(entry.get("confidence"))
        scan_elem_id = str(entry.get("identifier") or f"{kind}-{idx}")

        best: EhOpeningItem | None = None
        if remaining:
            best = min(remaining, key=lambda c: abs(c.width_mm - width_mm))
            remaining.remove(best)

        warning = ""
        if conf == "low":
            warning = "Низкая уверенность LiDAR — обязателен замер рулеткой"
        elif best is not None and abs(best.width_mm - width_mm) > 180:
            warning = f"Большое расхождение ширины ({width_mm - best.width_mm:+.0f} мм)"

        matches.append(
            RoomPlanOpeningMatch(
                scan_id=scan_elem_id,
                kind=kind,  # type: ignore[arg-type]
                matched_record_id=best.record_id if best else None,
                matched_mark=best.mark if best else None,
                element_name=best.element_name if best else None,
                before_width_mm=best.width_mm if best else None,
                after_width_mm=width_mm,
                delta_width_mm=round(width_mm - best.width_mm, 1) if best else None,
                before_height_mm=best.height_mm if best else None,
                after_height_mm=height_mm,
                delta_height_mm=round(height_mm - best.height_mm, 1) if best else None,
                before_sill_mm=best.sill_mm if best else None,
                after_sill_mm=sill_mm,
                delta_sill_mm=round(sill_mm - best.sill_mm, 1) if best else None,
                confidence=conf,
                warning=warning,
            )
        )
    return matches


DEMO_SCAN_ID = "lidar-00000000"


def parse_roomplan_upload(
    filename: str,
    content: bytes,
    room_num: int | None,
    repo_root: Path,
    demo: bool = False,
) -> RoomPlanPuzzleReport:
    """Parse an Apple RoomPlan scan and generate a SketchUp-vs-LiDAR puzzle diff report."""
    # The bundled demo always lands in one file, so repeated demos (and E2E runs) don't pile up.
    scan_id = DEMO_SCAN_ID if demo else f"lidar-{uuid.uuid4().hex[:8]}"
    scans_dir = _scans_dir(repo_root)
    data, usdz_saved = _read_roomplan_payload(filename, content, scans_dir, scan_id)

    all_openings = list_eh_openings(repo_root)
    if room_num is not None and room_num in ROOM_OPENINGS_MAP:
        allowed = set(ROOM_OPENINGS_MAP[room_num])
        target_openings = [o for o in all_openings if o.element_name in allowed]
    else:
        target_openings = all_openings

    walls: list[RoomPlanWallSummary] = []
    matches: list[RoomPlanOpeningMatch] = []

    if data is not None:
        for idx, w in enumerate(data.get("walls") or [], start=1):
            dims = w.get("dimensions") or [0.0, 0.0, 0.0]
            if len(dims) < 3:
                continue
            walls.append(
                RoomPlanWallSummary(
                    identifier=str(w.get("identifier") or f"wall-{idx}"),
                    length_mm=round(float(dims[0]) * 1000.0),
                    height_mm=round(float(dims[1]) * 1000.0),
                    thickness_mm=round(float(dims[2]) * 1000.0),
                    confidence=_extract_confidence(w.get("confidence")),
                )
            )

        for rooms_hint, room_data in _group_by_room(data, room_num):
            pool = target_openings
            if rooms_hint:
                elems = {e for n in rooms_hint for e in ROOM_OPENINGS_MAP.get(n, [])}
                walls_in_room = {o.wall_id for o in all_openings if o.element_name in elems}
                pool = [
                    o
                    for o in all_openings
                    if o.element_name in elems
                    or (o.fill_kind == "нет" and o.wall_id in walls_in_room)
                ]
            wins = [o for o in pool if o.fill_kind == "окно"]
            doors = [o for o in pool if "двер" in o.fill_kind or "вход" in o.fill_kind]
            passages = [o for o in pool if o.fill_kind == "нет"]
            matches.extend(_match_openings(room_data.get("windows") or [], "window", wins))
            matches.extend(_match_openings(room_data.get("doors") or [], "door", doors))
            matches.extend(_match_openings(room_data.get("openings") or [], "opening", passages))

    report = RoomPlanPuzzleReport(
        scan_id=scan_id,
        filename=filename,
        room_num=room_num,
        walls_count=len(walls),
        walls=walls,
        matches=matches,
        usdz_saved_name=usdz_saved,
        poka_yoke_notice=POKA_YOKE_NOTICE,
        created_at=datetime.now(UTC).isoformat(),
        demo=demo,
    )
    (scans_dir / f"{scan_id}.json").write_text(
        report.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return report


def load_demo_roomplan(repo_root: Path) -> RoomPlanPuzzleReport:
    """Parse the bundled KRK-001 Kitchen (пом. 8) demo RoomPlan scan."""
    sample_path = (
        repo_root
        / "00_MASTER_CONTEXT"
        / "inputs_measurements"
        / "facts"
        / "sample_roomplan_kitchen_pom8.json"
    )
    if not sample_path.is_file():
        raise FileNotFoundError(f"Demo RoomPlan fixture missing: {sample_path}")
    return parse_roomplan_upload(
        filename=sample_path.name,
        content=sample_path.read_bytes(),
        room_num=8,
        repo_root=repo_root,
        demo=True,
    )


def list_scans(repo_root: Path) -> list[RoomPlanPuzzleReport]:
    """All stored scan reports, newest first (unreadable files are skipped)."""
    reports: list[RoomPlanPuzzleReport] = []
    for path in _scans_dir(repo_root).glob("lidar-*.json"):
        try:
            reports.append(RoomPlanPuzzleReport.model_validate_json(path.read_text("utf-8")))
        except ValueError:
            logger.warning("Skipping unreadable scan report %s", path.name)
    return sorted(reports, key=lambda r: r.created_at, reverse=True)


def get_scan(scan_id: str, repo_root: Path) -> RoomPlanPuzzleReport:
    report_path = _scans_dir(repo_root) / f"{_safe_scan_id(scan_id)}.json"
    if not report_path.is_file():
        raise FileNotFoundError(f"RoomPlan scan not found: {scan_id}")
    return RoomPlanPuzzleReport.model_validate_json(report_path.read_text(encoding="utf-8"))


def dismiss_scan(scan_id: str, repo_root: Path) -> RoomPlanPuzzleReport:
    """Record the ГИП's decision not to apply a scan (the file itself is kept)."""
    report = get_scan(scan_id, repo_root)
    report.dismissed_at = datetime.now(UTC).isoformat()
    (_scans_dir(repo_root) / f"{report.scan_id}.json").write_text(
        report.model_dump_json(indent=2), encoding="utf-8"
    )
    return report


def mark_scan_applied(scan_id: str, repo_root: Path) -> RoomPlanPuzzleReport:
    """Record that the scan reached the base geometry (called after a successful rebuild)."""
    report = get_scan(scan_id, repo_root)
    report.applied_at = datetime.now(UTC).isoformat()
    (_scans_dir(repo_root) / f"{report.scan_id}.json").write_text(
        report.model_dump_json(indent=2), encoding="utf-8"
    )
    return report


def _safe_scan_id(scan_id: str) -> str:
    if not re.fullmatch(r"lidar-[0-9a-f]{8}", scan_id):
        raise FileNotFoundError(f"RoomPlan scan not found: {scan_id}")
    return scan_id


def apply_roomplan_scan(
    scan_id: str,
    selected_elements: list[str] | None,
    repo_root: Path,
) -> list[dict[str, Any]]:
    """Apply matched RoomPlan openings into eh_table.csv with valid status='замер'."""
    report_path = _scans_dir(repo_root) / f"{scan_id}.json"
    if not report_path.is_file():
        raise FileNotFoundError(f"RoomPlan scan not found: {scan_id}")
    report = RoomPlanPuzzleReport.model_validate_json(report_path.read_text(encoding="utf-8"))

    allowed = set(selected_elements) if selected_elements else None
    updates: list[dict[str, Any]] = []
    for m in report.matches:
        if not m.matched_record_id:
            continue
        if allowed is not None and (
            m.element_name not in allowed
            and m.matched_mark not in allowed
            and m.matched_record_id not in allowed
        ):
            continue
        updates.append(
            {
                "record_id": m.matched_record_id,
                "element_name": m.element_name,
                "mark": m.matched_mark,
                "width_mm": m.after_width_mm,
                "height_mm": m.after_height_mm,
                "sill_mm": m.after_sill_mm,
                "status": "замер",
                "source": f"iPhone LiDAR RoomPlan ({scan_id})",
                "note": "LiDAR ±20 мм; перед заказом окон/мебели PKG_03 проверить рулеткой",
            }
        )
    if not updates:
        return []
    return update_eh_openings(repo_root, updates, run_check=True)
