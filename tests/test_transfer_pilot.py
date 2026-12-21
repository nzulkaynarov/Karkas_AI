"""Moving the pilot onto the reference stages (plan package 3.10, decision Р16)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.db import transaction

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}

_spec = importlib.util.spec_from_file_location(
    "transfer_pilot_stage", REPO / "scripts" / "transfer_pilot_stage.py"
)
assert _spec and _spec.loader
transfer_pilot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(transfer_pilot)


def test_passed_gates_are_recorded_once_and_the_object_stands_on_its_stage(
    tmp_path: Path,
) -> None:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text("# Паспорт\n", "utf-8")
    cfg = Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN}",
        auth_disabled=False,
        object_template=TEMPLATE,
    )
    template = transfer_pilot.load_template(TEMPLATE)
    with TestClient(create_app(cfg)) as client:
        with transaction() as conn:
            moves = transfer_pilot.transfer(conn, template, "concept")
        assert moves == [("intake", "brief"), ("brief", "concept")]
        stage = client.get("/api/object/stage", headers=GIP).json()
        assert stage["current"] == "concept"
        notes = [h["note"] for h in stage["history"]]
        assert notes == [transfer_pilot.NOTE] * 2
        # Nothing was signed: the concept result is signed from outside in the portal.
        gate = client.get("/api/object/gates/concept", headers=GIP).json()
        assert next(g for g in gate["gates"] if g["key"] == "outcome_signed")["state"] == "sign"

        with transaction() as conn, pytest.raises(transfer_pilot.TransferError):
            transfer_pilot.transfer(conn, template, "concept")
    with pytest.raises(transfer_pilot.TransferError):
        transfer_pilot.plan(template, "nowhere")
