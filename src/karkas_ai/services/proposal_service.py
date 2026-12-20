"""Proposals «было → станет» on EH openings, tied to issues.

Drafting reads the current values from eh_table.csv and writes nothing. Accepting runs
the eh_table.csv edit and the full rebuild in one transaction (`rebuild_tx`), so a failed
rebuild also undoes the edit; the outcome is recorded on the issue.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.models import ProposalChange
from karkas_ai.services import issue_store
from karkas_ai.services.deliverables_service import PACKAGE_TITLE_MAP
from karkas_ai.services.eh_table_service import (
    list_eh_openings,
    refresh_eh_derived_artifacts,
    resolve_opening_record_id,
    update_eh_openings,
)

FIELD_LABELS: dict[str, str] = {"width_mm": "ширина", "height_mm": "высота", "sill_mm": "низ"}
DECISION_STATUS = "решение"
RED_ZONE_NOTE = (
    "Меняется проём в стене: это правка базовой геометрии дома. Если стена несущая, "
    "изменение должен подтвердить конструктор (Красная зона)."
)


class ProposalDraftError(ValueError):
    """Raised when a proposal cannot be drafted (unknown element, nothing changes)."""


@dataclass(frozen=True)
class OpeningDraft:
    element_mark: str
    record_id: str
    changes: list[ProposalChange]
    impacts: list[str]
    red_zone_note: str


def _package_lines(deliverables_dir: Path) -> list[str]:
    lines: list[str] = []
    for pkg, title in PACKAGE_TITLE_MAP.items():
        meta = deliverables_dir / pkg / "package_meta.json"
        if meta.is_file():
            lines.append(title)
    return lines


def draft_opening_proposal(
    repo_root: Path,
    element_mark: str,
    width_mm: float | None,
    height_mm: float | None,
    sill_mm: float | None,
) -> OpeningDraft:
    """Compare requested values with eh_table.csv and describe what accepting would do."""
    record_id = resolve_opening_record_id(repo_root, element_mark.strip())
    if not record_id:
        raise ProposalDraftError(f"Unknown opening: {element_mark}")
    current = {item.record_id: item for item in list_eh_openings(repo_root)}.get(record_id)
    if current is None:
        raise ProposalDraftError(f"Opening has no record in eh_table.csv: {element_mark}")

    requested = {"width_mm": width_mm, "height_mm": height_mm, "sill_mm": sill_mm}
    changes: list[ProposalChange] = []
    for field, after in requested.items():
        if after is None:
            continue
        before = float(getattr(current, field))
        if round(after) == round(before):
            continue
        changes.append(
            ProposalChange(field=field, label=FIELD_LABELS[field], before=before, after=after)  # type: ignore[arg-type]
        )
    if not changes:
        raise ProposalDraftError("Новые размеры совпадают с текущими: менять нечего.")

    packages = _package_lines(repo_root / "03_DELIVERABLES")
    impacts = [
        f"Модель дома: проём {current.mark} в dream_home.ifc, план и 3D-превью пересоберутся.",
        f"Таблица проёмов: {current.mark} получит статус «{DECISION_STATUS}» "
        "со ссылкой на это замечание.",
    ]
    if packages:
        impacts.append(
            "Документы перевыпустятся черновиками на новой подоснове: " + ", ".join(packages) + "."
        )
    impacts.append(
        "Проект Pascal: дом пересоберётся по новым размерам; расстановка и свои модели "
        "останутся на местах."
    )
    impacts.append("Сводная смета пересчитается.")
    return OpeningDraft(
        element_mark=current.mark,
        record_id=record_id,
        changes=changes,
        impacts=impacts,
        red_zone_note=RED_ZONE_NOTE,
    )


def apply_opening_proposal(
    *,
    repo_root: Path,
    wip_dir: Path,
    issue_id: int,
    proposal_id: int,
    freecad_cmd: Path,
    blender_cmd: Path,
    status_base_url: str,
    progress_cb: Any = None,
    pascal_scene: str | None = None,
) -> dict[str, Any]:
    """Job body: edit eh_table.csv and rebuild in one transaction, then record the outcome."""
    proposal = issue_store.get_proposal(wip_dir, issue_id, proposal_id)
    payload: dict[str, Any] = {
        "record_id": proposal.record_id,
        "status": DECISION_STATUS,
        "source": f"Решение ГИПа по замечанию {issue_store.issue_number(issue_id)}",
        "note": proposal.note[:200],
    }
    for change in proposal.changes:
        payload[change.field] = change.after
    try:
        result = refresh_eh_derived_artifacts(
            repo_root=repo_root,
            freecad_cmd=freecad_cmd,
            blender_cmd=blender_cmd,
            status_base_url=status_base_url,
            packages_only=False,
            progress_cb=progress_cb,
            before_rebuild=lambda: update_eh_openings(repo_root, [payload], run_check=True),
            bump_versions=True,
            pascal_scene=pascal_scene,
        )
    except Exception as exc:
        issue_store.finish_proposal(wip_dir, issue_id, proposal_id, ok=False, error=str(exc))
        raise
    versions = [str(v) for v in result.get("packages_rebuilt", [])]
    issue_store.finish_proposal(wip_dir, issue_id, proposal_id, ok=True, versions=versions)
    return result
