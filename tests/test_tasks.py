"""Assignments (plan package 2.6): six steps, checks, who made, entered and approved."""

from __future__ import annotations

import io
import json
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from karkas_ai.app import create_app
from karkas_ai.config import Settings

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
GUEST_TOKEN = "guest-token-0123456789abcdef01"
TOKENS = (
    f"gip:Алишер Юсупов:{GIP_TOKEN};"
    f"foreman:Прораб Бахтиёр:{FOREMAN_TOKEN};"
    f"guest:Заказчик:{GUEST_TOKEN}"
)
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}


def _pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _bom() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Наименование", "Кол-во", "Цена"])
    ws.append(["Кабель ВВГнг 3×2,5", 120, 1.2])
    ws.append(["Итого", "=SUM(B2:B2)", None])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _client(tmp_path: Path) -> TestClient:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text("# Паспорт", "utf-8")
    (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("house v1", "utf-8")
    for pkg in ("PKG_01_Electrical", "PKG_02_MEP_HVAC", "PKG_03_Fabrication"):
        (tmp_path / "03_DELIVERABLES" / pkg).mkdir(parents=True)
        (tmp_path / "03_DELIVERABLES" / pkg / "package_meta.json").write_text(
            json.dumps({"current_version": "v1.4"}), "utf-8"
        )
    cfg = Settings(
        repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False, object_template=TEMPLATE
    )
    return TestClient(create_app(cfg))


def _task(client: TestClient, key: str) -> dict:
    tasks = client.get("/api/tasks", headers=GIP).json()
    return next(t for t in tasks if t["template_key"] == key)


def test_assignment_goes_through_six_steps_and_lands_in_documents(tmp_path: Path) -> None:
    client = _client(tmp_path)

    # The stage's assignments come from the object template, once.
    board = client.get("/api/tasks/board", headers=GIP).json()
    project = next(s for s in board["stages"] if s["key"] == "project")
    assert project["issued"] == 0 and len(project["not_issued"]) == project["template_tasks"] == 5
    assert client.post("/api/tasks/stages/project/issue", headers=FOREMAN).status_code == 403
    issued = client.post("/api/tasks/stages/project/issue", headers=GIP)
    assert issued.status_code == 200, issued.text
    assert len(issued.json()) == 5
    assert len(client.post("/api/tasks/stages/project/issue", headers=GIP).json()) == 5

    # Internal work: the client does not see assignments; the foreman does.
    assert client.get("/api/tasks", headers=GUEST).status_code == 403
    assert client.get("/api/tasks", headers=FOREMAN).status_code == 200

    # Step 1 → 2: issued to «Электрика», waiting for the inputs to be received.
    task = _task(client, "electrical")
    tid = task["id"]
    assert task["state"] == "inputs" and task["step"] == 1
    assert task["ball"]["label"] == "Электрика"
    detail = client.get(f"/api/tasks/{tid}", headers=GIP).json()
    assert [i["label"] for i in detail["inputs"]] == [
        "Модель дома по обмерам",
        "Пакет «Электрика»",
    ]
    assert detail["inputs"][1]["version"] == "v1.4"

    # The foreman is not the assignee; the ГИП enters for the section.
    assert client.post(f"/api/tasks/{tid}/inputs/confirm", headers=FOREMAN).status_code == 403
    confirmed = client.post(f"/api/tasks/{tid}/inputs/confirm", headers=GIP).json()
    assert confirmed["state"] == "work" and confirmed["step"] == 2
    assert confirmed["inputs_confirmed_by"] == "Алишер Юсупов"

    # Step 4 → 5: a result without the BOM fails the check; the move returns to the assignee.
    bad = client.post(
        f"/api/tasks/{tid}/results",
        data={"note": "Черновик", "made_by": "Дильшод Юсупов"},
        files=[("files", ("02_Drawings.pdf", _pdf(), "application/pdf"))],
        headers=GIP,
    ).json()
    assert bad["state"] == "check_failed" and bad["step"] == 4
    failed = {c["key"]: c["ok"] for c in bad["results"][0]["checks"]}
    assert failed == {
        "result_files": True,
        "inputs_current": True,
        "pdf_readable": True,
        "bom_formulas": False,
    }
    assert bad["ball"]["key"] == "domain:D02_Electrical_Automation"

    # v2 passes every check and goes to the approver.
    good = client.post(
        f"/api/tasks/{tid}/results",
        data={"note": "С ведомостью", "made_by": "Дильшод Юсупов"},
        files=[
            ("files", ("02_Drawings.pdf", _pdf(), "application/pdf")),
            ("files", ("04_BOM_Spec.xlsx", _bom(), "application/octet-stream")),
        ],
        headers=GIP,
    ).json()
    assert good["state"] == "approval" and good["step"] == 5
    assert good["latest_version"] == 2 and all(c["ok"] for c in good["results"][0]["checks"])
    assert good["results"][1]["status"] == "superseded"
    assert good["ball"]["key"] == "role:gip" and good["can_decide"] is True

    # Step 6: only the approver decides.
    no = client.post(f"/api/tasks/{tid}/approve", data={"version": 2}, headers=FOREMAN)
    assert no.status_code == 403
    stale = client.post(f"/api/tasks/{tid}/approve", data={"version": 1}, headers=GIP)
    assert stale.status_code == 400
    done = client.post(f"/api/tasks/{tid}/approve", data={"version": 2}, headers=GIP).json()
    assert done["state"] == "approved" and done["step"] == 6 and done["ball"] is None
    kinds = [e["kind"] for e in done["events"]]
    assert kinds == ["issued", "inputs_confirmed", "result", "result", "approved"]

    # In the documents: who made it, who entered it, who approved it.
    results = client.get("/api/tasks/results", headers=FOREMAN).json()
    assert len(results) == 1
    archived = results[0]
    assert archived["task_title"] == "Электрика" and archived["version"] == 2
    assert archived["made_by"] == "Дильшод Юсупов"
    assert archived["entered_by"] == "Алишер Юсупов"
    assert archived["how"] == "Внёс Алишер Юсупов"
    assert archived["approved_by"] == "Алишер Юсупов"
    files = {f["name"]: f["url"] for f in archived["files"]}
    download = client.get(files["04_BOM_Spec.xlsx"], headers=FOREMAN)
    assert download.status_code == 200 and download.content.startswith(b"PK")

    board = client.get("/api/tasks/board", headers=GIP).json()
    project = next(s for s in board["stages"] if s["key"] == "project")
    assert project["approved"] == 1 and project["not_issued"] == []


def test_changed_inputs_fail_the_check_until_received_again(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/tasks/stages/project/issue", headers=GIP)
    tid = _task(client, "site_views")["id"]
    client.post(f"/api/tasks/{tid}/inputs/confirm", headers=GIP)

    # The house model is rebuilt after the inputs were received.
    (tmp_path / "01_BASE_GEOMETRY" / "dream_home.ifc").write_text("house v2", "utf-8")
    detail = client.get(f"/api/tasks/{tid}", headers=GIP).json()
    assert detail["inputs"][0]["changed"] is True

    view = [("files", ("aerial.png", b"\x89PNG\r\n\x1a\n", "image/png"))]
    sent = client.post(f"/api/tasks/{tid}/results", files=view, headers=GIP).json()
    assert sent["state"] == "check_failed"
    inputs_check = next(c for c in sent["results"][0]["checks"] if c["key"] == "inputs_current")
    assert inputs_check["ok"] is False and "Модель дома по обмерам" in inputs_check["detail"]

    client.post(f"/api/tasks/{tid}/inputs/confirm", headers=GIP)
    again = client.post(f"/api/tasks/{tid}/results", files=view, headers=GIP).json()
    assert again["state"] == "approval"

    # Returned for rework: back to work, the version keeps the note.
    back = client.post(f"/api/tasks/{tid}/return", data={"note": "Нужен вид двора"}, headers=GIP)
    assert back.status_code == 200
    body = back.json()
    assert body["state"] == "work" and body["results"][0]["status"] == "returned"
    assert body["results"][0]["return_note"] == "Нужен вид двора"


def test_inputs_must_be_ready_and_own_assignment_flow(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/tasks/stages/survey/issue", headers=GIP)
    model = _task(client, "house_model")
    not_ready = client.post(f"/api/tasks/{model['id']}/inputs/confirm", headers=GIP)
    assert not_ready.status_code == 400
    assert "Результат задания «Обмер дома»" in not_ready.json()["detail"]

    # A task issued by hand to the foreman: he confirms, hands in and it is his own result.
    payload = {
        "title": "Фото узлов перекрытия",
        "brief": "Сфотографировать опирание плит",
        "domain": "D01_Architecture_Layout",
        "stage": "project",
        "assignee": "role:foreman",
        "inputs": [{"kind": "passport"}],
    }
    assert client.post("/api/tasks", json=payload, headers=FOREMAN).status_code == 403
    created = client.post("/api/tasks", json=payload, headers=GIP)
    assert created.status_code == 200, created.text
    tid = created.json()["id"]
    mine = client.get("/api/tasks?mine=true", headers=FOREMAN).json()
    # The survey from the template waits on the foreman too.
    assert [t["title"] for t in mine] == ["Обмер дома", "Фото узлов перекрытия"]
    assert all(t["my_turn"] for t in mine)

    client.post(f"/api/tasks/{tid}/inputs/confirm", headers=FOREMAN)
    photo = [("files", ("узел.png", b"\x89PNG\r\n\x1a\n", "image/png"))]
    sent = client.post(f"/api/tasks/{tid}/results", files=photo, headers=FOREMAN).json()
    assert sent["state"] == "approval"
    assert sent["results"][0]["made_by"] == "Прораб Бахтиёр"
    assert sent["results"][0]["how"] == "Сдан в портале"
    asked = client.post(
        f"/api/tasks/{tid}/comments", data={"body": "Сколько узлов?"}, headers=FOREMAN
    )
    assert asked.json()["events"][-1]["body"] == "Сколько узлов?"
    done = client.post(f"/api/tasks/{tid}/approve", data={"version": 1}, headers=GIP).json()
    assert done["state"] == "approved"
