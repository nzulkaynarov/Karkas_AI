"""The class of object and the accuracy of the estimate (plan package 3.6).

The calculation proposes the class from the passport's sizes, the one who leads the object
confirms it, and the class picks the object template. The steps never change with the
class: an object of class «Лёгкое строение» goes through all eight stages with the same
code as a private house. Every sum carries its accuracy class, read from the records.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings

REPO = Path(__file__).resolve().parents[1]
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
TOKENS = f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Прораб Бахтиёр:{FOREMAN_TOKEN}"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
PROOF = [("files", ("подпись.jpg", b"\xff\xd8\xff", "image/jpeg"))]


def _object(tmp_path: Path, **sizes: str) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    fields = {
        "Object Name": "Беседка у пруда",
        "Project Code": "KRK-010",
        "Project Owner / Architect (ГИП)": "Алишер Юсупов",
        "Location / Region": "Ташкентская область",
        "Building & Engineering Standards": "ШНК 2.08.01",
        "Total Budget Cap": "6 000 $",
        "Floor Area (m²)": sizes.get("area", "18"),
        "Floors": sizes.get("floors", "1"),
        "Building Height (m)": sizes.get("height", "3,2"),
    }
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        "# Паспорт\n\n" + "".join(f"- **{k}:** {v}\n" for k, v in fields.items()), "utf-8"
    )
    # No KARKAS_OBJECT_TEMPLATE: the confirmed class picks the template.
    return Settings(repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False)


def test_the_calculation_proposes_the_class_and_the_lead_confirms_it(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path, area="148", height="6,2"))) as client:
        view = client.get("/api/object/class", headers=GIP).json()
        assert view["proposed"] == "private_house" and view["confirmed"] is None
        assert view["reason"] == "148 м², этажей 1, высота 6,2 м"
        assert view["can_change"] is True
        assert {o["key"]: o["available"] for o in view["options"]} == {
            "light": True,
            "private_house": True,
            "large": False,
        }
        # Not confirmed yet: the first gate waits for it.
        gate = client.get("/api/object/gates/intake", headers=GIP).json()
        passport = next(g for g in gate["gates"] if g["key"] == "passport_filled")
        assert passport["state"] == "wait" and "класс объекта" in passport["detail"]

        assert (
            client.put(
                "/api/object/class", headers=FOREMAN, json={"object_class": "light"}
            ).status_code
            == 403
        )
        large = client.put("/api/object/class", headers=GIP, json={"object_class": "large"})
        assert large.status_code == 409 and "шаблона пока нет" in large.json()["detail"]
        ok = client.put("/api/object/class", headers=GIP, json={"object_class": "private_house"})
        assert ok.status_code == 200 and ok.json()["confirmed_name"] == "Частный дом"
        passport_md = (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").read_text("utf-8")
        assert "- **Object Class:** private_house" in passport_md
        assert "Беседка у пруда" in passport_md  # nothing else touched


def _issue_and_finish(client: TestClient, stage: str) -> None:
    for task in client.post(f"/api/tasks/stages/{stage}/issue", headers=GIP).json():
        tid = task["id"]
        assert client.post(f"/api/tasks/{tid}/inputs/confirm", headers=FOREMAN).is_success
        handed = client.post(
            f"/api/tasks/{tid}/results",
            headers=FOREMAN,
            files=[("files", ("лист.pdf", b"%PDF-1.4 sheet", "application/pdf"))],
        ).json()
        assert handed["state"] == "approval", handed
        admitted = client.post(
            f"/api/tasks/{tid}/approve", headers=GIP, data={"version": handed["latest_version"]}
        )
        assert admitted.json()["state"] == "approved", admitted.text


def test_a_light_structure_goes_through_all_eight_stages_with_the_same_code(
    tmp_path: Path,
) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        view = client.get("/api/object/class", headers=GIP).json()
        assert view["proposed"] == "light"
        client.put("/api/object/class", headers=GIP, json={"object_class": "light"})
        stage = client.get("/api/object/stage", headers=GIP).json()
        assert [s["name"] for s in stage["stages"]][4] == "Документация и договор"
        assert len(stage["stages"]) == 8

        # Who signs: the client and the independent control, both entered for by the ГИП.
        for name, signs_as in (("Азиз Рахимов", "client"), ("Олег Ли", "control")):
            res = client.post(
                "/api/team/members",
                headers=GIP,
                json={"name": name, "works_as": name, "access": "client", "signs_as": signs_as},
            )
            assert res.status_code == 200, res.text

        # The estimate: the passport budget first (class 5), then a bill of quantities of
        # a draft package built from the model (class 4).
        budget = client.get("/api/budget", headers=GIP).json()
        assert budget["accuracy_class"] == 5 and budget["accuracy_range"] == "−30…+50 %"

        # Р17: a norm nobody checked keeps its condition from counting as done.
        gate = client.get("/api/object/gates/intake", headers=GIP).json()
        norms = next(g for g in gate["gates"] if g["key"] == "norms_verified")
        assert norms["state"] == "wait"
        assert norms["detail"].startswith("Нужно проверить по нормам: ")
        # Once a lawyer checked them, the norms are data with their reference.
        data = json.loads((REPO / "templates" / "objects" / "light_structure.json").read_text())
        for n in data["norms"]:
            n.update(status="Проверено", ref="[ASSUMPTION] ссылка на норму для теста")
        own = tmp_path / "templates" / "objects"
        own.mkdir(parents=True, exist_ok=True)
        (own / "light_structure.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        gate = client.get("/api/object/gates/intake", headers=GIP).json()
        norms = next(g for g in gate["gates"] if g["key"] == "norms_verified")
        assert norms["state"] == "ok" and "ссылка на норму" in norms["detail"]

        keys = [s["key"] for s in stage["stages"]]
        for key in keys[:-1]:
            if key == "documents":
                folder = tmp_path / "03_DELIVERABLES" / "PKG_04_General_Works"
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "package_meta.json").write_text(
                    '{"current_version": "v1.0", "draft_version": "v1.0"}', "utf-8"
                )
                summary = tmp_path / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json"
                summary.parent.mkdir(exist_ok=True)
                summary.write_text(
                    json.dumps(
                        {
                            "grand_total_usd": 5200,
                            "packages": [
                                {
                                    "pkg": "PKG_04_General_Works",
                                    "title": "Общестрой",
                                    "total_usd": 4500,
                                }
                            ],
                        }
                    ),
                    "utf-8",
                )
            _issue_and_finish(client, key)
            gate = client.get(f"/api/object/gates/{key}", headers=GIP).json()
            waiting = [g["title"] for g in gate["gates"] if g["state"] != "ok"]
            assert waiting == [gate["gates"][-1]["title"]], (key, waiting)
            sent = client.post(f"/api/object/gates/{key}/send", headers=GIP)
            assert sent.status_code == 200, (key, sent.text)
            for signer in sent.json()["signers"]:
                signed = client.post(
                    f"/api/object/gates/{key}/sign",
                    headers=GIP,
                    data={
                        "signer": signer["key"],
                        "decision": "signed",
                        "via": "paper",
                        "on": "2026-12-21",
                    },
                    files=PROOF,
                )
                assert signed.status_code == 200, (key, signed.text)
            now = client.get("/api/object/stage", headers=GIP).json()["current"]
            assert now == keys[keys.index(key) + 1]

        assert client.get("/api/object/stage", headers=GIP).json()["current"] == "warranty"
        final = client.get("/api/budget", headers=GIP).json()
        assert final["accuracy_class"] == 4, (final["accuracy_basis"], final["packages"])
