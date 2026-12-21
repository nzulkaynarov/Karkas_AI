"""Proposals «было → станет» on EH openings, tied to issues.

Drafting reads the current values from eh_table.csv and writes nothing. Accepting runs
the eh_table.csv edit and the full rebuild in one transaction (`rebuild_tx`), so a failed
rebuild also undoes the edit; the outcome is recorded on the issue.
"""

from __future__ import annotations

import importlib.util
import json
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from karkas_ai.glossary import domain_name, package_name
from karkas_ai.models import (
    EhOpeningItem,
    IssueProposal,
    ProposalChange,
    ProposalEffect,
    ProposalImpactRow,
)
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
    "изменение должен подтвердить конструктор: нужна подпись инженера."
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
            ProposalChange(field=field, label=FIELD_LABELS[field], before=before, after=after)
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


# ---------- «Что изменится»: a trial recalculation, nothing is written ----------

FABRICATION_CALC = Path("02_WORK_IN_PROGRESS/D04_Custom_Fabrication/calc_fabrication_yangibazar.py")
#: The reserve the consolidated budget adds on top of the lines (scripts/build_master_budget.py).
BUDGET_RESERVE = 0.15
SCHEDULE_NOTE = "графика работ пока нет: срок не считается"
_DOMAIN_CHECKS: dict[str, tuple[str, str]] = {
    "D02_Electrical_Automation": (
        "Розетки и выключатели у проёма",
        "Сверить привязки по новому размеру",
    ),
    "D03_MEP_HVAC_Plumbing": ("Трубы и вентиляция у проёма", "Сверить трассы по новому размеру"),
    "D05_Visuals_Landscape": ("Виды и снимки участка", "Пересоберутся с новым проёмом"),
}
_calc_lock = threading.Lock()
_calc_modules: dict[Path, ModuleType] = {}


def _fabrication_calc(repo_root: Path) -> ModuleType | None:
    path = (repo_root / FABRICATION_CALC).resolve()
    if not path.is_file():
        return None
    with _calc_lock:
        module = _calc_modules.get(path)
        if module is None:
            spec = importlib.util.spec_from_file_location(
                f"_fabrication_calc_{len(_calc_modules)}", path
            )
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _calc_modules[path] = module
    return module


def _with_changes(item: EhOpeningItem, changes: list[ProposalChange]) -> EhOpeningItem:
    return item.model_copy(update={c.field: c.after for c in changes})


def _area_m2(item: EhOpeningItem) -> float:
    return round(item.width_mm * item.height_mm / 1_000_000.0, 2)


def _budget_delta(
    repo_root: Path, openings: list[EhOpeningItem], changed: EhOpeningItem
) -> float | None:
    """The fabrication lines with the proposed size against the current ones."""
    calc = _fabrication_calc(repo_root)
    if calc is None:
        return None
    trial = [changed if o.record_id == changed.record_id else o for o in openings]
    with _calc_lock:  # the calc reads module-level paths; one trial at a time
        before = calc.compute_summary(openings=openings)
        after = calc.compute_summary(openings=trial)
    return round(float(after["bom_estimated_usd"]) - float(before["bom_estimated_usd"]), 2)


def _packages(repo_root: Path) -> tuple[list[str], int]:
    names: list[str] = []
    issued = 0
    for pkg in PACKAGE_TITLE_MAP:
        meta_path = repo_root / "03_DELIVERABLES" / pkg / "package_meta.json"
        if not meta_path.is_file():
            continue
        names.append(package_name(pkg))
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}
        if meta.get("approved_version"):
            issued += 1
    return names, issued


def proposal_effect(
    repo_root: Path,
    proposal: IssueProposal,
    affected_domains: Sequence[str],
    red_zone: bool,
) -> ProposalEffect:
    """«Что изменится», если принять: rows by section, budget by a trial recalculation."""
    openings = list_eh_openings(repo_root)
    current = next((o for o in openings if o.record_id == proposal.record_id), None)
    if current is None:
        raise ProposalDraftError(f"Opening has no record in eh_table.csv: {proposal.element_mark}")
    changed = _with_changes(current, proposal.changes)
    kind = (
        "окно"
        if current.mark.startswith("О")
        else "дверь"
        if current.mark.startswith("Д")
        else "проём"
    )
    rooms = ", ".join(f"пом. {n}" for n in current.room_nums)

    delta = _budget_delta(repo_root, openings, changed)
    area_before, area_after = _area_m2(current), _area_m2(changed)
    if delta is None:
        basis = "расчёт изделий недоступен"
    elif delta == 0:
        basis = f"{kind} {current.mark} в смете считается штукой: цена не меняется"
    else:
        basis = f"{kind} {current.mark}: {area_before:.2f} → {area_after:.2f} м²".replace(".", ",")

    packages, issued = _packages(repo_root)
    rows = [
        ProposalImpactRow(
            what="Модель дома, план и проект Pascal",
            domain=domain_name("D01_Architecture_Layout"),
            effect="Пересоберутся по новому размеру",
        ),
        ProposalImpactRow(
            what="Ведомость окон и дверей",
            domain=domain_name("D04_Custom_Fabrication"),
            effect=(
                f"{current.mark}: новый размер"
                + (
                    f", площадь {area_before:.2f} → {area_after:.2f} м²".replace(".", ",")
                    if area_before != area_after
                    else ""
                )
            ),
        ),
    ]
    if red_zone or proposal.red_zone_note:
        rows.append(
            ProposalImpactRow(
                what="Проём в стене: перемычка и кладка",
                domain="Конструкции",
                effect="Нужна подпись инженера",
                needs_signature=True,
            )
        )
    for code in affected_domains:
        if code in _DOMAIN_CHECKS:
            what, effect = _DOMAIN_CHECKS[code]
            rows.append(ProposalImpactRow(what=what, domain=domain_name(code), effect=effect))
    if packages:
        rows.append(
            ProposalImpactRow(
                what="Документы: " + ", ".join(packages),
                domain="Все разделы",
                effect="Выйдут новые версии черновиком",
            )
        )
    fmt = "{:.0f} × {:.0f} мм"
    return ProposalEffect(
        rows=rows,
        budget_delta_usd=delta,
        budget_delta_with_reserve_usd=(
            None if delta is None else round(delta * (1 + BUDGET_RESERVE), 2)
        ),
        budget_basis=basis,
        schedule_days=None,
        schedule_note=SCHEDULE_NOTE,
        packages=packages,
        packages_issued=issued,
        size_now=fmt.format(current.width_mm, current.height_mm)
        + (f", низ {current.sill_mm:.0f} мм" if current.mark.startswith("О") else ""),
        size_source=provenance(current.status),
        element_label=f"{current.mark} · {kind}" + (f", {rooms}" if rooms else ""),
    )


def provenance(status: str) -> str:
    """People's words for where a size comes from (the same as on the plan)."""
    if status == "замер":
        return "Замер на объекте"
    if status == "решение":
        return "Решение ГИПа"
    return "Предварительно, без замера"
