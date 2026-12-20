"""Team as data (plan package 2.7).

A new specialist and a new section are added from the interface without code changes;
a participant signs in by a personal link; under each access level the pages a person can
open answer without a refusal.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services.auth import required_role

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
TOKENS = f"gip:Алишер Юсупов:{GIP_TOKEN}"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}

# What each page of the workspace reads: the pages a team member can open.
PAGE_READS = (
    "/api/auth/me",
    "/api/passport",
    "/api/issues",
    "/api/issues/parties",
    "/api/activity",
    "/api/tasks",
    "/api/tasks/board",
    "/api/ai/desk",
    "/api/object/stage",
    "/api/team",
    "/api/packages",
    "/api/budget",
)


def _object(tmp_path: Path) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text(
        "# Паспорт\n\n- **Object Name:** Дом у реки\n", "utf-8"
    )
    return Settings(
        repo_root=tmp_path, auth_tokens=TOKENS, auth_disabled=False, object_template=TEMPLATE
    )


def _member(client: TestClient, **fields: object) -> dict:
    body = {"kind": "person", "access": "section", **fields}
    response = client.post("/api/team/members", headers=GIP, json=body)
    assert response.status_code == 200, response.text
    return next(m for m in response.json()["members"] if m["name"] == fields["name"])


def _join(client: TestClient, member_id: int, name: str) -> TestClient:
    link = client.post(f"/api/team/members/{member_id}/invite", headers=GIP).json()["link"]
    token = link.rsplit("/join/", 1)[1]
    client.cookies.clear()
    info = client.get(f"/api/auth/invite/{token}")  # public: no sign-in yet
    assert info.status_code == 200, info.text
    assert info.json()["object_name"] == "Дом у реки"
    joined = client.post("/api/auth/join", json={"token": token, "name": name})
    assert joined.status_code == 200, joined.text
    return client


def test_a_new_section_and_specialist_from_the_interface(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        view = client.get("/api/team", headers=GIP).json()
        names = [s["name"] for s in view["sections"]]
        assert names[:2] == ["Общестрой", "Электрика"] and "Дизайн и визуализация" in names
        assert view["members"][0]["source"] == "ai"
        assert any(m["name"] == "Алишер Юсупов" and m["access"] == "lead" for m in view["members"])

        added = client.post("/api/team/sections", headers=GIP, json={"name": "Ландшафт"})
        assert added.status_code == 200
        landscape = next(s for s in added.json()["sections"] if s["name"] == "Ландшафт")
        assert landscape["origin"] == "added" and landscape["members"] == 0
        again = client.post("/api/team/sections", headers=GIP, json={"name": "ландшафт"})
        assert again.status_code == 409

        kamila = _member(
            client,
            name="Камила Ахмедова",
            works_as="Дизайнер-визуализатор",
            sections=["design", landscape["key"]],
        )
        assert kamila["section_names"] == ["Дизайн и визуализация", "Ландшафт"]
        assert kamila["access_label"] == "Ведёт раздел" and not kamila["signed_in"]

        # The new section and the new person are parties a move can go to.
        parties = {
            p["key"]: p["label"] for p in client.get("/api/issues/parties", headers=GIP).json()
        }
        assert parties[f"domain:{landscape['key']}"] == "Ландшафт"
        assert parties[kamila["party"]] == "Камила Ахмедова"

        # An assignment in the new section, given to her section: her move once she signs in.
        task = client.post(
            "/api/tasks",
            headers=GIP,
            json={
                "title": "Виды участка",
                "domain": landscape["key"],
                "stage": "project",
                "assignee": f"domain:{landscape['key']}",
            },
        )
        assert task.status_code == 200, task.text
        assert task.json()["domain_label"] == "Ландшафт"

        _join(client, kamila["id"], "Камила Ахмедова")
        me = client.get("/api/auth/me").json()
        assert me["name"] == "Камила Ахмедова" and me["role_label"] == "Ведёт раздел"
        assert me["party"] == kamila["party"]
        mine = client.get("/api/tasks?mine=true").json()
        assert [t["title"] for t in mine] == ["Виды участка"] and mine[0]["my_turn"]
        # She works in the portal, but the team is changed by the one who leads the object.
        assert client.post("/api/team/sections", json={"name": "Бассейн"}).status_code == 403

        view = client.get("/api/team", headers=GIP).json()
        assert next(m for m in view["members"] if m["id"] == kamila["id"])["signed_in"] is True

        # Taken off the object: her session ends at once.
        body = {
            **{k: kamila[k] for k in ("kind", "name", "works_as", "sections")},
            "access": "section",
            "active": False,
        }
        assert (
            client.put(f"/api/team/members/{kamila['id']}", headers=GIP, json=body).status_code
            == 200
        )
        client.headers.pop("Authorization", None)
        assert client.get("/api/auth/me").status_code == 401


def test_the_link_is_personal_single_use_and_not_for_everyone(tmp_path: Path) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        timur = _member(client, name="Тимур Алиев", works_as="Конструктор", sections=["structure"])
        link = client.post(f"/api/team/members/{timur['id']}/invite", headers=GIP).json()["link"]
        token = link.rsplit("/join/", 1)[1]
        assert (
            client.post("/api/auth/join", json={"token": token, "name": "Тимур Алиев"}).status_code
            == 200
        )
        client.cookies.clear()
        second = client.post("/api/auth/join", json={"token": token, "name": "Кто-то"})
        assert second.status_code == 410 and "уже вошли" in second.json()["detail"]
        assert client.get("/api/auth/invite/not-a-real-link-0123456789").status_code == 410

        # A new link replaces the unused one.
        first = client.post(f"/api/team/members/{timur['id']}/invite", headers=GIP).json()["link"]
        client.post(f"/api/team/members/{timur['id']}/invite", headers=GIP)
        old = first.rsplit("/join/", 1)[1]
        assert (
            client.post("/api/auth/join", json={"token": old, "name": "Тимур Алиев"}).status_code
            == 410
        )

        client_row = _member(client, name="Азиз Рахимов", works_as="Заказчик", access="client")
        refused = client.post(f"/api/team/members/{client_row['id']}/invite", headers=GIP)
        assert refused.status_code == 409 and "Согласование" in refused.json()["detail"]

        no_proxy = client.post(
            "/api/team/members",
            headers=GIP,
            json={"kind": "company", "name": "Цех «Мебель-Мастер»", "access": "none"},
        )
        assert no_proxy.status_code == 409
        shop = _member(
            client,
            kind="company",
            name="Цех «Мебель-Мастер»",
            contact_name="Фаррух Валиев",
            access="none",
            proxy_id=timur["id"],
            sections=["D04_Custom_Fabrication"],
        )
        assert shop["proxy_name"] == "Тимур Алиев" and shop["access_label"] == "Без доступа"
        assert client.post(f"/api/team/members/{shop['id']}/invite", headers=GIP).status_code == 409

    assert required_role("GET", "/api/team") == "foreman"
    assert required_role("POST", "/api/team/members") == "gip"
    assert required_role("GET", "/api/auth/invite/abcdefghijklmnopqrstuvwxyz") is None
    assert required_role("POST", "/api/auth/join") is None


@pytest.mark.parametrize("access", ["lead", "section", "reviewer", "executor"])
def test_every_access_level_opens_its_pages_without_a_refusal(tmp_path: Path, access: str) -> None:
    with TestClient(create_app(_object(tmp_path))) as client:
        member = _member(client, name=f"Участник {access}", works_as="Специалист", access=access)
        _join(client, member["id"], member["name"])
        for path in PAGE_READS:
            response = client.get(path)
            assert response.status_code == 200, (access, path, response.status_code)
        can_edit = client.get("/api/team").json()["can_edit"]
        assert can_edit is (access == "lead")
