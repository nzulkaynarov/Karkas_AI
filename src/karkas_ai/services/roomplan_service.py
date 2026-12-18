"""Apple RoomPlan (iPhone LiDAR) Scan-to-BIM puzzle matcher and eh_table updater."""

from __future__ import annotations

import io
import json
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

POKA_YOKE_NOTICE = (
    "LiDAR iPhone (±20 мм): точность достаточна для планировки, PKG_01 (электрика), "
    "PKG_02 (ОВ/ВК) и PKG_04 (общестрой). Перед заказом окон и мебели в цех (PKG_03) "
    "обязателен контрольный замер лазерной рулеткой."
)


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


def _extract_sill_mm(entry: dict[str, Any], height_mm: float, is_door: bool) -> float:
    if is_door:
        return 0.0
    if "sill_m" in entry:
        return max(0.0, round(float(entry["sill_m"]) * 1000.0))
    if "sill_mm" in entry:
        return max(0.0, round(float(entry["sill_mm"])))
    tf = entry.get("transform")
    if isinstance(tf, list):
        # RoomPlan exports either flat 16-float column-major matrix or 4x4 nested list
        center_y_m: float | None = None
        if len(tf) == 16 and all(isinstance(v, (int, float)) for v in tf):
            center_y_m = float(tf[13])
        elif len(tf) == 4 and isinstance(tf[3], list) and len(tf[3]) >= 2:
            center_y_m = float(tf[3][1])
        if center_y_m is not None:
            sill_mm = center_y_m * 1000.0 - height_mm / 2.0
            return max(0.0, round(sill_mm))
    return 0.0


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
        return data, None

    if lower.endswith(".usdz"):
        usdz_saved = f"{scan_id}_{Path(filename).name}"
        (scans_dir / usdz_saved).write_bytes(content)
        return None, usdz_saved

    if lower.endswith(".zip"):
        parsed_json: dict[str, Any] | None = None
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                member_name = Path(member.filename).name
                if not member_name or ".." in member.filename:
                    continue
                if member_name.lower().endswith(".json") and parsed_json is None:
                    raw = zf.read(member)
                    candidate = json.loads(raw.decode("utf-8"))
                    if isinstance(candidate, dict) and any(
                        k in candidate for k in ("walls", "windows", "doors", "openings")
                    ):
                        parsed_json = candidate
                elif member_name.lower().endswith(".usdz") and usdz_saved is None:
                    usdz_saved = f"{scan_id}_{member_name}"
                    (scans_dir / usdz_saved).write_bytes(zf.read(member))
        return parsed_json, usdz_saved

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
        is_door = kind == "door"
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


def parse_roomplan_upload(
    filename: str,
    content: bytes,
    room_num: int | None,
    repo_root: Path,
) -> RoomPlanPuzzleReport:
    """Parse an Apple RoomPlan scan and generate a SketchUp-vs-LiDAR puzzle diff report."""
    scan_id = f"lidar-{uuid.uuid4().hex[:8]}"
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

        win_candidates = [o for o in target_openings if o.fill_kind == "окно"]
        door_candidates = [
            o for o in target_openings if "двер" in o.fill_kind or "вход" in o.fill_kind
        ]

        matches.extend(_match_openings(data.get("windows") or [], "window", win_candidates))
        matches.extend(_match_openings(data.get("doors") or [], "door", door_candidates))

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
    )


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
