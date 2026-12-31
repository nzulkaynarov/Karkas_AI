"""The first screen by what a person does: their part, the decisions, the purchase."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook
from pypdf import PdfWriter
from sqlalchemy import insert

from karkas_ai.db import transaction
from karkas_ai.db.schema import task_results, tasks
from karkas_ai.services import (
    base_plan,
    ceilings,
    purchase,
    release,
    section_files,
    section_return,
    sections,
    start,
    task_store,
)
from karkas_ai.services.auth import Principal
from karkas_ai.services.ceilings import Ceiling
from tests.test_clashes import ROOM, WIRES, _repo
from tests.test_release import _bom
from tests.test_section_return import _table
from tests.test_work_files import FOREMAN, GIP, GUEST, _client

PKG = "PKG_02_MEP_HVAC"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = _repo(tmp_path)
    table = root / sections.ELECTRICS.table
    table.write_text(section_files.rows_csv(WIRES[3:5]), encoding="utf-8")  # one clash stands
    for path in release.BASE[:2]:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("ISO-10303-21;", encoding="utf-8")
    _bom(root, 5)
    section_return.issue(root)
    return root


def _higher(ws: Any) -> None:
    ws["G2"] = 1100


def _member(name: str, *led: str) -> Principal:
    acts = tuple(f"domain:{key}" for key in led)
    return Principal(name=name, role="foreman", acts_for=acts, access="section")


def test_the_one_who_leads_a_part_sees_its_files_returns_and_clashes(repo: Path) -> None:
    back = _table(repo, _higher)
    section_return.receive(repo, [back], "Электрик", sections.ELECTRICS)
    section_return.receive(repo, [back], "Другой", sections.ELECTRICS)
    (mine,) = start.own(repo, _member("Электрик", "D02_Electrical_Automation"))
    assert (mine["key"], mine["title"], mine["fresh"]) == ("electrics", "Электрика", True)
    assert mine["given_at"] and [r["number"] for r in mine["returned"]] == [1]
    assert mine["returned"][0]["state"] == "waiting"
    assert len(mine["clashes"]) == 1 and "закрыт прибором" in mine["clashes"][0]
    # the other part of the same clash sees it too; a part without a drawing has no mark
    (water,) = start.own(repo, _member("Сантехник", "D03_MEP_HVAC_Plumbing"))
    assert water["key"] == "water" and water["clashes"] == mine["clashes"]
    assert water["returned"] == []
    assert [p["key"] for p in start.own(repo, _member("Дизайнер", "design"))] == ["ceilings"]
    assert start.own(repo, _member("Прораб")) == []
    # the house went on since the files were made
    plan = json.loads((repo / base_plan.PLAN).read_text(encoding="utf-8"))
    (repo / base_plan.PLAN).write_text(json.dumps({**plan, "sources": {"a": "b"}}), "utf-8")
    electrician = _member("Электрик", "D02_Electrical_Automation")
    assert start.own(repo, electrician)[0]["fresh"] is False
    # files made before the house was kept beside them: nothing is said about the house
    for kept in (repo / section_return.ISSUED).glob("*.base.json"):
        kept.unlink()
    assert start.own(repo, electrician)[0]["fresh"] is None
    # and the table went on
    (repo / sections.ELECTRICS.table).write_text(section_files.rows_csv(WIRES[4:5]), "utf-8")
    assert start.own(repo, electrician)[0]["fresh"] is False


def test_the_gip_sees_what_waits_what_gathered_and_what_to_buy(repo: Path) -> None:
    back = _table(repo, _higher)
    with _client(repo) as client:
        assert client.get("/api/start", headers=GUEST).status_code == 403
        nothing = {"own": [], "decisions": None, "next_release": None, "purchase": None}
        assert client.get("/api/start", headers=FOREMAN).json() == nothing
        files = [("files", ("ЭО_точки.xlsx", back.read_bytes()))]
        assert client.post("/api/section/returns", headers=FOREMAN, files=files).status_code == 200
        seen = client.get("/api/start", headers=GIP).json()
        # nobody of the team answers for a part: the one who leads the object leads them all
        assert {(p["key"], p["stand_in"]) for p in seen["own"]} == {
            ("electrics", True),
            ("water", True),
            ("ceilings", True),
        }
        (waits,) = seen["decisions"]
        assert (waits["section"], waits["title"], waits["number"]) == ("electrics", "Электрика", 1)
        assert (waits["by"], waits["check"]) == ("Прораб", None)
        assert waits["summary"][0] == "Изменено: 1"
        # raised above the radiator, the socket no longer stands behind it
        assert waits["summary"][-2:] == ["Новых пересечений нет", "Уйдёт пересечений: 1"]
        assert seen["next_release"] == {
            "number": 1, "previous": None, "packages": ["Отопление и вода v1.5"],
            "changed": [], "clashes": 1,
        }  # fmt: skip
        # nobody answers for supply: the one who leads the object buys
        assert seen["purchase"] == {"number": None}
        assert client.get("/api/purchase/xlsx", headers=GIP).status_code == 404

        assert client.post("/api/releases", headers=GIP, json={}).status_code == 200
        bought = client.get("/api/start", headers=GIP).json()["purchase"]
        assert (bought["number"], bought["previous"], bought["money"]) == (1, None, 680.0)
        assert bought["packages"] == [
            {"key": PKG, "title": "Отопление и вода", "version": "v1.5", "lines": 2, "money": 680.0}
        ]
        assert bought["changed"] == []
        assert [(a["key"], a["release"], a["handed"]) for a in bought["handed"]] == [
            ("client", 1, None),
            (PKG, 1, None),
        ]
        # the album went to the contractor
        mark = {"album": PKG, "release": 1}
        assert client.post("/api/handed", headers=GUEST, json=mark).status_code == 403
        wrong = client.post("/api/handed", headers=FOREMAN, json={"album": "x", "release": 1})
        assert wrong.status_code == 404
        marked = client.post("/api/handed", headers=FOREMAN, json=mark).json()
        assert marked[1]["handed"]["by"] == "Прораб" and marked[1]["newer"] is False
        assert len(client.post("/api/handed", headers=FOREMAN, json=mark).json()) == 2
        assert len(json.loads((repo / purchase.HANDED).read_text("utf-8"))) == 1  # once
        assert release.verify(repo, 1) == []  # the release itself is not touched

        # the work goes on: another quantity and another ceiling
        _bom(repo, 8)
        (repo / ceilings.TABLE).write_text(
            ceilings.rows_csv([Ceiling(ROOM, "gkl", 2500)]), encoding="utf-8"
        )
        coming = client.get("/api/start", headers=GIP).json()["next_release"]
        assert (coming["number"], coming["previous"]) == (2, 1)
        assert coming["changed"] == ["Отопление и вода v1.5 → v1.8", "Потолки (таблица)"]
        assert client.post("/api/releases", headers=GIP, json={}).status_code == 200
        bought = client.get("/api/start", headers=GIP).json()["purchase"]
        assert bought["changed"] == [
            {
                "package": "Отопление и вода",
                "name": "Радиатор",
                "was": 5.0,
                "now": 8.0,
                "money": 360.0,
            }
        ]
        album = bought["handed"][1]
        assert (album["release"], album["handed"]["release"], album["newer"]) == (2, 1, True)
        after = client.get("/api/start", headers=GIP).json()["next_release"]
        assert (after["number"], after["changed"]) == (3, [])
        sent = client.get("/api/purchase/xlsx", headers=FOREMAN)
        assert sent.status_code == 200 and "%D0%97" in sent.headers["content-disposition"]
        rows = list(
            load_workbook(io.BytesIO(sent.content)).worksheets[0].iter_rows(values_only=True)
        )
        assert rows[0][4:8] == (
            "Количество",
            "Цена, USD (оценка)",
            "Сумма, USD",
            "Количество в выпуске 1",
        )
        assert rows[1][:8] == ("Отопление и вода v1.8", "R", "Радиатор", "шт", 8, 120, "=E2*F2", 5)
        assert rows[2][7] in ("", None)  # the pipe is as it was
        assert rows[3][0] == "Итого" and rows[3][6] == "=SUM(G2:G3)"

        # a release that leaves a package as it was gives its contractor nothing new
        assert client.post("/api/releases", headers=GIP, json={}).status_code == 200
        client.post("/api/handed", headers=FOREMAN, json={"album": PKG, "release": 2})
        (repo / release.BASE[0]).write_text("ISO-10303-21; moved", encoding="utf-8")
        assert client.get("/api/start", headers=GIP).json()["next_release"]["changed"] == [
            "Дом и участок"
        ]
        assert client.post("/api/releases", headers=GIP, json={}).status_code == 200
        albums = client.get("/api/start", headers=GIP).json()["purchase"]["handed"]
        assert (albums[1]["release"], albums[1]["handed"]["release"], albums[1]["newer"]) == (
            4,
            2,
            False,
        )
        # a list of materials somebody edited by hand without a new version is named too
        book = load_workbook(repo / release.PACKAGES / PKG / purchase.BOM)
        book.worksheets[0]["D2"] = 9
        book.save(repo / release.PACKAGES / PKG / purchase.BOM)
        assert client.get("/api/start", headers=GIP).json()["next_release"]["changed"] == [
            "Отопление и вода v1.8: файлы пакета изменились"
        ]

        client.delete(f"/api/handed/{PKG}/2", headers=FOREMAN)
        gone = client.delete(f"/api/handed/{PKG}/1", headers=FOREMAN).json()
        assert gone[1]["handed"] is None


def _sheets(root: Path, pages: int) -> None:
    out = PdfWriter()
    for _ in range(pages):
        out.add_blank_page(width=1191, height=842)
    with (root / release.PACKAGES / PKG / "02_Drawings.pdf").open("wb") as file:
        out.write(file)


def test_a_handed_album_opens_by_its_link_without_signing_in(repo: Path) -> None:
    _sheets(repo, 2)
    with _client(repo) as client:
        assert client.post("/api/releases", headers=GIP, json={}).status_code == 200
        albums = client.get("/api/start", headers=GIP).json()["purchase"]["handed"]
        assert [a["link"] for a in albums] == [None, None]  # nothing was handed over yet
        assert client.get("/api/site/abc").status_code == 404
        assert client.post(f"/api/handed/{PKG}/link", headers=FOREMAN).status_code == 409

        mark = {"album": PKG, "release": 1}
        link = client.post("/api/handed", headers=FOREMAN, json=mark).json()[1]["link"]
        assert link["url"] == "https://192.168.88.241:8443" + link["path"]
        assert link["opened_at"] is None
        code = link["path"].removeprefix("/s/")
        # the one who holds the link sees this album alone, without signing in
        shown = client.get(f"/api/site/{code}").json()
        assert shown == {
            "title": "Отопление и вода",
            "release": 1,
            "made_at": shown["made_at"],
            "replaced_at": None,
            "pages": 2,
            "sheets": True,
            "url": f"/api/site/{code}/album",
        }
        assert client.get("/api/start").status_code == 401
        sent = client.get(shown["url"])
        assert sent.content[:4] == b"%PDF" and "inline" in sent.headers["content-disposition"]
        again = client.get("/api/start", headers=GIP).json()["purchase"]["handed"][1]["link"]
        assert again["path"] == link["path"] and again["opened_at"]  # the giver sees it was read
        # the same link as a code for a camera: the team's alone
        assert client.get(f"/api/handed/{PKG}/code").status_code == 401
        assert client.get(f"/api/handed/{PKG}/code", headers=GUEST).status_code == 403
        picture = client.get(f"/api/handed/{PKG}/code", headers=FOREMAN)
        assert picture.content[:4] == b"\x89PNG"
        assert client.get("/api/handed/client/code", headers=FOREMAN).status_code == 404

        # a release with other sheets is handed over: the same link, the new sheets
        _bom(repo, 8)
        _sheets(repo, 3)
        assert client.post("/api/releases", headers=GIP, json={}).status_code == 200
        assert client.get(f"/api/site/{code}").json()["release"] == 1  # not handed over yet
        client.post("/api/handed", headers=FOREMAN, json={"album": PKG, "release": 2})
        shown = client.get(f"/api/site/{code}").json()
        assert (shown["release"], shown["pages"], bool(shown["replaced_at"])) == (2, 3, True)

        # another link: the earlier one opens nothing
        fresh = client.post(f"/api/handed/{PKG}/link", headers=FOREMAN).json()[1]["link"]
        assert fresh["path"] != link["path"] and fresh["opened_at"] is None
        assert client.get(f"/api/site/{code}").status_code == 404
        assert client.get(f"/api/site/{code}/album").status_code == 404
        code = fresh["path"].removeprefix("/s/")
        assert client.get(f"/api/site/{code}").status_code == 200
        # no mark, no sheets by the link
        client.delete(f"/api/handed/{PKG}/2", headers=FOREMAN)
        assert client.get(f"/api/site/{code}").json()["release"] == 1
        client.delete(f"/api/handed/{PKG}/1", headers=FOREMAN)
        gone = client.get(f"/api/site/{code}")
        assert gone.status_code == 404 and "Попросите новую" in gone.json()["detail"]
        assert release.verify(repo, 1) == [] and release.verify(repo, 2) == []


def test_a_check_of_the_ai_gip_is_shown_beside_the_return_it_read(repo: Path) -> None:
    section_return.receive(repo, [_table(repo, _higher)], "Электрик", sections.ELECTRICS)
    assert start.decisions(repo)[0]["check"] is None
    who = {"issued_by_name": "ГИП", "issued_by_role": "gip", "approver": "role:gip"}
    with transaction() as conn:
        for key, state in (("ai:return_check#1", "approved"), ("ai:return_check", "approval")):
            conn.execute(
                insert(tasks).values(
                    title="Проверить возвращённые файлы",
                    domain="D01_Architecture_Layout",
                    stage="concept",
                    template_key=key,
                    assignee=task_store.AI_PARTY,
                    state=state,
                    **who,
                )  # fmt: skip
            )
        for task, read in ((1, "нет"), (2, "№ 1, № 7")):
            conn.execute(
                insert(task_results).values(
                    task_id=task,
                    version=1,
                    note="Правка  одна,\nместа проверены.",
                    made_by=task_store.AI_PARTY,
                    entered_by_name="ИИ-ГИП",
                    entered_by_role="ai",
                    inputs={"returns": read},
                )  # fmt: skip
            )
    assert start.decisions(repo)[0]["check"] == {
        "task": 2,
        "state": "approval",
        "state_label": task_store.STATE_LABELS["approval"],
        "excerpt": "Правка одна, места проверены.",
    }
    # an answer that ends with its advice is shown by the advice, of this return
    said = (
        "Возврат № 7.\nЧто изменил: много.\n\nСовет: вернуть с вопросом.\n\n"
        "Возврат № 1.\nЧто изменил: одну точку.\n\nСовет: внести,\nпосле сверки с кухней.\n\n"
        "Источники: таблица."
    )
    assert start._advice(said, 1) == "внести, после сверки с кухней."
    assert start._advice(said, 7) == "вернуть с вопросом."
    long = start._advice("слово " * 80, 1)
    assert len(long) <= 221 and long.endswith("слово…")
