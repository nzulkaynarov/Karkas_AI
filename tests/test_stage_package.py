"""The stage package and the outside signature of the stage result (plan package 3.3).

The gate closes only by a signature from outside, on the frozen version of the package the
portal assembled; a document changed after sending makes that version stale; the record of
the signature tells exactly what was signed. The firm sends, it never signs or moves.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.db import transaction
from karkas_ai.db.schema import object_stage_events, stage_packages

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
TOKENS = f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Прораб Бахтиёр:{FOREMAN_TOKEN}"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
PROOF = [("files", ("подпись.jpg", b"\xff\xd8\xff", "image/jpeg"))]
PASSPORT = "".join(
    f"- **{label}:** {value}\n"
    for label, value in (
        ("Object Name", "Дом у реки"),
        ("Project Code", "KRK-009"),
        ("Project Owner / Architect (ГИП)", "Алишер Юсупов"),
        ("Location / Region", "Ташкентская область"),
        ("Building & Engineering Standards", "ШНК 2.08.01"),
        ("Total Budget Cap", "55 000 $"),
    )
)


def _object(tmp_path: Path, template: Path = TEMPLATE) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        f"# Паспорт\n\n{PASSPORT}", "utf-8"
    )
    return Settings(
        repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False, object_template=template
    )


def _client_member(client: TestClient) -> dict:
    res = client.post(
        "/api/team/members",
        headers=GIP,
        json={
            "name": "Азиз Рахимов",
            "works_as": "Заказчик",
            "access": "client",
            "signs_as": "client",
        },
    )
    assert res.status_code == 200, res.text
    return next(m for m in res.json()["members"] if m["name"] == "Азиз Рахимов")


def _enter(client: TestClient, stage: str, **data: str) -> object:
    return client.post(
        f"/api/object/gates/{stage}/sign",
        headers=GIP,
        data={"signer": "client", "via": "paper", "on": "2026-12-21", **data},
        files=PROOF,
    )


def test_the_gate_closes_only_by_the_outside_signature_on_the_sent_version(
    tmp_path: Path,
) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        gate = client.get("/api/object/gates/intake", headers=GIP).json()
        assert gate["number"] == 0 and gate["state"] == "current"
        assert gate["next_name"] == "Задание" and gate["can_send"] is True
        (signer,) = gate["signers"]
        assert signer["state"] == "no_member"  # «Команда» does not say who signs yet
        assert [p["label"] for p in gate["parts"]] == ["Паспорт объекта"]

        assert client.post("/api/object/gates/intake/send", headers=FOREMAN).status_code == 403
        sent = client.post("/api/object/gates/intake/send", headers=GIP)
        assert sent.status_code == 200, sent.text
        package = sent.json()["package"]
        assert package["version"] == 1 and package["status"] == "sent"
        assert package["parts"][0]["files"][0]["sha256"]
        inventory = client.get(package["inventory_url"], headers=GIP)
        assert inventory.status_code == 200 and inventory.content.startswith(b"%PDF")
        again = client.post("/api/object/gates/intake/send", headers=GIP)
        assert again.status_code == 409 and "уже на подписи" in again.json()["detail"]

        no_one = _enter(client, "intake", decision="signed")
        assert no_one.status_code == 409 and "«Команде»" in no_one.json()["detail"]
        _client_member(client)
        gate = client.get("/api/object/gates/intake", headers=GIP).json()
        (signer,) = gate["signers"]
        assert signer["member_name"] == "Азиз Рахимов" and signer["state"] == "waiting"
        assert signer["can_enter"] is True and signer["can_sign"] is False
        assert "не работает в портале" in signer["how"]

        # The firm never signs: the foreman cannot, and nobody signs without proof.
        foreman = client.post(
            "/api/object/gates/intake/sign",
            headers=FOREMAN,
            data={"signer": "client", "decision": "signed"},
        )
        assert foreman.status_code == 403
        bare = client.post(
            "/api/object/gates/intake/sign",
            headers=GIP,
            data={"signer": "client", "decision": "signed", "via": "paper", "on": "2026-12-21"},
        )
        assert bare.status_code == 409 and "подтверждение" in bare.json()["detail"]

        # A return with notes becomes an issue; the next version goes for signing.
        back = _enter(client, "intake", decision="returned", note="Укажите адрес полностью")
        assert back.status_code == 200, back.text
        gate = back.json()
        assert gate["package"]["status"] == "returned" and gate["can_send"] is True
        assert gate["signers"][0]["state"] == "returned"
        (issue,) = client.get("/api/issues", headers=GIP).json()
        assert issue["title"] == "Ворота 0: замечания — заказчик"
        stage = client.get("/api/object/stage", headers=GIP).json()
        assert stage["current"] == "intake"

        v2 = client.post("/api/object/gates/intake/send", headers=GIP).json()
        assert v2["package"]["version"] == 2 and v2["signers"][0]["state"] == "waiting"
        signed = _enter(client, "intake", decision="signed")
        assert signed.status_code == 200, signed.text
        gate = signed.json()
        assert gate["package"]["status"] == "signed" and gate["state"] == "done"
        sig = gate["signers"][0]["signature"]
        assert sig["signer_name"] == "Азиз Рахимов" and sig["how"].startswith("Внёс Алишер Юсупов")

        # Code moved the object on and recorded who signed.
        stage = client.get("/api/object/stage", headers=GIP).json()
        assert stage["current"] == "brief"
        assert stage["history"][0]["by_name"] == "Заказчик: Азиз Рахимов"
        assert stage["history"][0]["from_stage"] == "intake"

        # The record of the signature tells exactly what was signed.
        with transaction() as conn:
            row = (
                conn.execute(
                    select(stage_packages).where(
                        stage_packages.c.stage == "intake", stage_packages.c.version == 2
                    )
                )
                .mappings()
                .one()
            )
        (part,) = row["manifest"]["parts"]
        assert part["files"][0]["path"] == "00_MASTER_CONTEXT/project_passport.md"


def test_a_document_changed_after_sending_makes_the_package_stale(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        _client_member(client)
        assert client.post("/api/object/gates/intake/send", headers=GIP).status_code == 200
        passport = tmp_path / "00_MASTER_CONTEXT" / "project_passport.md"
        passport.write_text(passport.read_text("utf-8") + "- **Notes:** веранда\n", "utf-8")

        gate = client.get("/api/object/gates/intake", headers=GIP).json()
        assert gate["package"]["stale"] is True and gate["package"]["status_label"] == "Устарел"
        assert gate["package"]["stale_reasons"] == ["«Паспорт объекта» изменился после отправки"]
        assert gate["signers"][0]["state"] == "no_package" and gate["can_send"] is True
        outcome = next(g for g in gate["gates"] if g["key"] == "outcome_signed")
        assert "устарел" in outcome["detail"]
        refused = _enter(client, "intake", decision="signed")
        assert refused.status_code == 409 and "устарел" in refused.json()["detail"]

        fresh = client.post("/api/object/gates/intake/send", headers=GIP).json()
        assert fresh["package"]["version"] == 2 and fresh["package"]["stale"] is False


def test_work_signed_with_the_stage_is_signed_by_the_stage_signature(tmp_path: Path) -> None:
    # A template where the foreman does the layout and the ГИП admits it.
    data = json.loads(TEMPLATE.read_text("utf-8"))
    for task in data["tasks"]:
        if task["key"] == "layout":
            task |= {"assignee": "role:foreman", "approver": "role:gip", "checks": ["result_files"]}
            task["inputs"] = []
    template = tmp_path / "template.json"
    template.write_text(json.dumps(data, ensure_ascii=False), "utf-8")

    with TestClient(create_app(_object(tmp_path, template))) as client:
        with transaction() as conn:
            conn.execute(
                insert(object_stage_events).values(
                    stage="concept",
                    from_stage="brief",
                    by_name="Заказчик: Азиз Рахимов",
                    by_role="signature",
                    note="",
                    gates=[],
                )
            )
        _client_member(client)
        (layout,) = client.post("/api/tasks/stages/concept/issue", headers=GIP).json()
        assert layout["signed_by"] == "stage" and layout["steps"] == 8
        tid = layout["id"]
        handed = client.post(
            f"/api/tasks/{tid}/results",
            headers=FOREMAN,
            files=[("files", ("plan.png", b"\x89PNG\r\n\x1a\n", "image/png"))],
        ).json()
        admitted = client.post(
            f"/api/tasks/{tid}/approve", headers=GIP, data={"version": handed["latest_version"]}
        ).json()
        assert admitted["state"] == "approved" and admitted["step"] == 6  # waits for the stage

        gate = client.post("/api/object/gates/concept/send", headers=GIP)
        assert gate.status_code == 200, gate.text
        part = next(p for p in gate.json()["package"]["parts"] if p["kind"] == "task")
        assert part["files"][0]["name"] == "plan.png"
        assert _enter(client, "concept", decision="signed").status_code == 200

        task = client.get(f"/api/tasks/{tid}", headers=GIP).json()
        assert task["state"] == "signed" and task["step"] == 8
        assert task["results"][0]["signature"]["signer_name"] == "Азиз Рахимов"
        assert client.get("/api/object/stage", headers=GIP).json()["current"] == "project"
