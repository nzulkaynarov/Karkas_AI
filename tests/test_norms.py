"""Norms as data (plan package 3.9, decision Р17).

What the law asks for the object's class lives in its template, each with a reference to
the norm or «Нужно проверить по нормам». A condition resting on an unchecked norm is never
counted as done by itself; control points are assignments signed by independent control.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services.object_template import (
    NORM_UNVERIFIED,
    NORM_VERIFIED,
    TemplateError,
    load_template,
)

REPO = Path(__file__).resolve().parents[1]
OBJECTS = REPO / "templates" / "objects"
TEMPLATES = [p for p in sorted(OBJECTS.glob("*.json")) if p.name != "classes.json"]
GIP_TOKEN = "gip-token-0123456789abcdef0123"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.stem)
def test_every_normative_condition_has_a_reference_or_the_mark(path: Path) -> None:
    template = load_template(path)
    assert template.norms, "the class's legal conditions are data"
    for norm in template.norms:
        assert (norm.status == NORM_VERIFIED and norm.ref) or norm.status == NORM_UNVERIFIED
    for key in template.stage_keys():
        if template.stage_norms(key):
            assert "norms_verified" in template.stage_gates(key), key
    # Work signed by an outside body rests on a norm.
    for task in template.tasks:
        if task.signed_by in {"control", "state"}:
            assert template.norm(task.norm) is not None, task.key


def test_the_private_house_has_the_control_section_and_six_control_points() -> None:
    template = load_template(OBJECTS / "private_house.json")
    assert ("control", "Строительный контроль") in template.sections  # Н1
    points = [t for t in template.tasks if t.stage == "build" and t.signed_by == "control"]
    assert [t.title.split(": ")[1] for t in points] == [  # Н2
        "котлован",
        "фундамент",
        "каркас",
        "стены",
        "кровля",
        "инженерные работы и фасад",
    ]
    assert [n.key for n in template.stage_norms("project")] == ["state_approval"]  # Н3
    assert [n.key for n in template.stage_norms("documents")] == ["control_contract"]  # Н4
    assert [n.key for n in template.stage_norms("handover")] == [  # Н5
        "control_conclusion",
        "cadastral_passport",
        "occupancy_permit",
    ]


def test_a_checked_norm_needs_its_reference_and_tasks_name_known_norms(tmp_path: Path) -> None:
    data = json.loads((OBJECTS / "private_house.json").read_text("utf-8"))
    data["norms"][0] |= {"status": NORM_VERIFIED, "ref": None}
    bad = tmp_path / "t.json"
    bad.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    with pytest.raises(TemplateError, match="without a reference"):
        load_template(bad)
    data = json.loads((OBJECTS / "private_house.json").read_text("utf-8"))
    data["tasks"][-1]["norm"] = "nowhere"
    bad.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    with pytest.raises(TemplateError, match="unknown norms"):
        load_template(bad)


def test_an_unchecked_norm_holds_the_gate_and_shows_on_the_control_point(
    tmp_path: Path,
) -> None:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text("# Паспорт\n", "utf-8")
    cfg = Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN}",
        auth_disabled=False,
        object_template=OBJECTS / "private_house.json",
    )
    with TestClient(create_app(cfg)) as client:
        gate = client.get("/api/object/gates/build", headers=GIP).json()
        norms = next(g for g in gate["gates"] if g["key"] == "norms_verified")
        assert norms["state"] == "wait"
        assert norms["detail"].startswith(f"{NORM_UNVERIFIED}: Освидетельствование котлована")

        issued = client.post("/api/tasks/stages/build/issue", headers=GIP)
        assert issued.status_code == 200, issued.text
        point = next(t for t in issued.json() if t["title"] == "Точка контроля 2: фундамент")
        assert point["signed_by"] == "control"
        detail = client.get(f"/api/tasks/{point['id']}", headers=GIP).json()
        assert detail["norm_checked"] is False and detail["norm_ref"] == ""
        assert detail["norm_text"].startswith("Освидетельствование фундамента")
