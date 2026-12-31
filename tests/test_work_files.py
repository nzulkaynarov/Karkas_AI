"""«Файлы для работы»: take the files, return them, see the difference, write it in."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ezdxf
import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.routes import work_files
from karkas_ai.services import (
    base_plan,
    base_return,
    ceilings,
    section_files,
    section_return,
    sections,
)
from karkas_ai.services.ceilings import Ceiling
from karkas_ai.services.section_files import Row
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS
from tests.test_proposals import FOREMAN_TOKEN, GIP_TOKEN
from tests.test_section_return import ROOM, _now, _table, repo  # noqa: F401

GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}


def _client(root: Path) -> TestClient:
    settings = Settings(
        _env_file=None,
        repo_root=root,
        auth_tokens=TOKENS,
        host_max_load_per_core=1000,
        host_min_free_mem_mb=0,
    )
    return TestClient(create_app(settings))


def _done(client: TestClient, job: dict[str, Any]) -> dict[str, Any]:
    for _ in range(200):
        job = client.get(f"/api/jobs/{job['id']}", headers=GIP).json()
        if job["status"] in ("succeeded", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError(f"the job did not finish: {job}")


def test_plural() -> None:
    said = [work_files.plural(n, "точка", "точки", "точек") for n in (1, 4, 11, 21, 122, 125)]
    assert said == ["1 точка", "4 точки", "11 точек", "21 точка", "122 точки", "125 точек"]


def test_the_sections_give_their_files(repo: Path) -> None:  # noqa: F811
    with _client(repo) as client:
        parts = client.get("/api/work-files", headers=FOREMAN).json()["sections"]
        base, electrics, water, ceiling = parts
        assert (ceiling["title"], ceiling["files"]) == ("Потолки", [])
        assert (base["key"], base["files"], base["accepts"]) == ("base", [], [".ifc"])
        assert electrics["note"].startswith("4 точки.") and electrics["several"]
        assert [f["name"] for f in electrics["files"]] == list(work_files.ELECTRICS_FILES)
        assert [f["view"] for f in electrics["files"]] == [False, False, True]
        assert electrics["waiting"] is None and electrics["last_applied"] is None
        assert water["files"] == [] and water["accepts"] == []
        # what the page of the standard tells of every part, with a table or not yet
        told = client.get("/api/work-files", headers=FOREMAN).json()
        assert told["base_layers"] == ["АР_Стены", "АР_Проёмы", "АР_Помещения"]
        assert told["columns"][:4] == ["номер", "помещение", "прибор", "где"]
        assert (base["leads"], base["returns"]) == ("один автор", "выгрузку IFC")
        assert (electrics["leads"], electrics["makes"]) == (
            "«Электрика»",
            "листы ЭО, пакет «Электрика»",
        )
        assert electrics["returns"] == water["returns"] == "таблицу, чертёж или оба"
        assert "ЭО_Розетки" in electrics["layers"] and "ОВ_Отопление" in water["layers"]
        assert (ceiling["leads"], ceiling["returns"], ceiling["makes"], ceiling["layers"]) == (
            "«Общестрой» или «Дизайн и визуализация»",
            "таблицу",
            "листы ПТ, пакет «Общестрой»",
            [],
        )
        sent = client.get(electrics["files"][0]["url"], headers=FOREMAN)
        assert sent.status_code == 200 and sent.content[:2] == b"PK"
        assert client.get("/api/work-files/file/.env", headers=FOREMAN).status_code == 404
        # the team's work: the client neither sees the files nor returns one
        assert client.get("/api/work-files", headers=GUEST).status_code == 403
        assert client.get(electrics["files"][0]["url"], headers=GUEST).status_code == 403
        # the plan of the house alone, for a part that has no drawing yet: no points on it
        (repo / base_plan.PLAN).write_text(
            json.dumps(
                {
                    **json.loads((repo / base_plan.PLAN).read_text("utf-8")),
                    "sources": {"dream_home.ifc": "6a709515ffff"},
                }
            ),
            encoding="utf-8",
        )
        section_return.issue_plan(repo)
        base = client.get("/api/work-files", headers=FOREMAN).json()["sections"][0]
        assert [f["name"] for f in base["files"]] == ["План_дома.dxf"]
        drawing = ezdxf.readfile(repo / section_return.OUT / "План_дома.dxf")
        assert [name for name, _ in drawing.header.custom_vars] == ["Основа"]
        assert drawing.header.custom_vars.get("Основа") == "6a709515"
        assert not drawing.modelspace().query("INSERT")
        # the test house has no cut of its walls: openings and rooms are what is drawn
        assert {e.dxf.layer for e in drawing.modelspace()} == {"АР_Проёмы", "АР_Помещения"}
        assert "АР_Стены" in drawing.layers


def test_a_returned_table_is_shown_and_written_in_on_the_gips_word(
    repo: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def edit(ws: Any) -> None:
        ws["G2"] = 1100

    def rebuild(before_rebuild: Callable[[], object], **_: Any) -> dict[str, Any]:
        before_rebuild()
        return {"packages_rebuilt": ["PKG_01_Electrical (v9.9)"]}

    monkeypatch.setattr(work_files, "refresh_eh_derived_artifacts", rebuild)
    monkeypatch.setattr(work_files, "own_programs", lambda root, pkg: True)  # the pilot
    back = _table(repo, edit)
    with _client(repo) as client:
        files = [("files", ("ЭО_точки.xlsx", back.read_bytes()))]
        assert client.post("/api/section/returns", headers=GUEST, files=files).status_code == 403
        bad = client.post(
            "/api/section/returns", headers=FOREMAN, files=[("files", ("a.txt", b"x"))]
        )
        assert bad.status_code == 400
        sent = client.post("/api/section/returns", headers=FOREMAN, files=files)
        assert sent.status_code == 200, sent.text
        came = sent.json()
        assert (came["section"], came["number"], came["by"]) == ("electrics", 1, "Прораб")
        assert came["parts"][0] == {
            "key": "changed",
            "title": "Изменено",
            "lines": ["№ 1 Розетка, мест 2, Кухня: высота 300 → 1100"],
        }
        assert came["blocked"] == "" and came["applied"] is None
        kept = client.get(came["files"][0]["url"], headers=FOREMAN)
        assert kept.status_code == 200 and kept.content == back.read_bytes()
        electrics = client.get("/api/work-files", headers=FOREMAN).json()["sections"][1]
        assert electrics["waiting"]["number"] == 1
        assert _now(repo)[1].height == 300  # receiving changes nothing
        # only the one who leads the object writes it in
        url = "/api/section/returns/1/apply"
        assert client.post(url, headers=FOREMAN, json={}).status_code == 403
        job = _done(client, client.post(url, headers=GIP, json={}).json())
        assert job["status"] == "succeeded", job
        assert job["result"] == {"packages_rebuilt": ["PKG_01_Electrical (v9.9)"]}
        assert _now(repo)[1].height == 1100
        electrics = client.get("/api/work-files", headers=FOREMAN).json()["sections"][1]
        assert electrics["waiting"] is None and electrics["last_applied"]["applied"]["by"] == "ГИП"
        assert client.post(url, headers=GIP, json={}).status_code == 409


def test_an_object_without_programs_of_its_own_gets_its_package_from_the_table(
    repo: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def rebuild(**_: Any) -> dict[str, Any]:
        raise AssertionError("no package is counted by a program this object does not have")

    def edit(ws: Any) -> None:
        ws["G2"] = 1100

    monkeypatch.setattr(work_files, "refresh_eh_derived_artifacts", rebuild)
    back = _table(repo, edit)
    with _client(repo) as client:
        files = [("files", ("ЭО_точки.xlsx", back.read_bytes()))]
        assert client.post("/api/section/returns", headers=FOREMAN, files=files).status_code == 200
        job = _done(
            client, client.post("/api/section/returns/1/apply", headers=GIP, json={}).json()
        )
        assert job["status"] == "succeeded", job
        assert job["result"] == {"packages_rebuilt": ["PKG_01_Electrical (v1.0)"]}
        assert _now(repo)[1].height == 1100
        made = sorted(
            p.name for p in (repo / "03_DELIVERABLES/PKG_01_Electrical").glob("*_v1.0.pdf")
        )
        assert made == [
            "01_TZ_and_RFQ_v1.0.pdf",
            "02_Drawings_v1.0.pdf",
            "03_Schematics_Bindings_v1.0.pdf",
        ]


def test_ceilings_are_taken_and_returned_in_the_same_place(
    repo: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []

    def rebuild(before_rebuild: Callable[[], object], **kw: Any) -> dict[str, Any]:
        before_rebuild()
        asked.append(kw["only_package"])
        return {"packages_rebuilt": ["PKG_04_General_Works (v9.9)"]}

    monkeypatch.setattr(work_files, "refresh_eh_derived_artifacts", rebuild)
    monkeypatch.setattr(work_files, "own_programs", lambda root, pkg: True)  # the pilot
    (repo / ceilings.TABLE).parent.mkdir(parents=True, exist_ok=True)
    (repo / ceilings.TABLE).write_text(
        ceilings.rows_csv([Ceiling(ROOM, "gkl", 2600)]), encoding="utf-8"
    )
    ceilings.issue(repo)
    lower = ceilings.table_xlsx([Ceiling(ROOM, "gkl", 2550)])
    with _client(repo) as client:
        part = client.get("/api/work-files", headers=FOREMAN).json()["sections"][3]
        assert part["note"].startswith("1 помещение.") and part["note"].endswith("таблица.")
        assert [f["name"] for f in part["files"]] == ["ПТ_потолки.xlsx", "ПТ_листы.pdf"]
        assert (part["accepts"], part["several"]) == ([".xlsx", ".csv"], False)
        came = client.post(
            "/api/section/returns",
            headers=FOREMAN,
            data={"section": "ceilings"},
            files=[("files", ("ПТ_потолки.xlsx", lower))],
        )
        assert came.status_code == 200, came.text
        assert came.json()["parts"][0]["lines"] == [f"{ROOM}: отметка 2600 → 2550"]
        # the builder's package is counted from it: that package alone is rebuilt
        job = _done(
            client, client.post("/api/section/returns/1/apply", headers=GIP, json={}).json()
        )
        assert job["status"] == "succeeded", job
        assert job["result"] == {"packages_rebuilt": ["PKG_04_General_Works (v9.9)"]}
        assert asked == ["PKG_04_General_Works"]
        assert ceilings.load(repo).rows[0].level == 2550
        part = client.get("/api/work-files", headers=FOREMAN).json()["sections"][3]
        assert part["last_applied"]["applied"]["by"] == "ГИП"


def test_an_edit_that_runs_into_another_part_opens_an_issue_for_the_gip(
    repo: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def rebuild(before_rebuild: Callable[[], object], **_: Any) -> dict[str, Any]:
        before_rebuild()
        return {"packages_rebuilt": []}

    monkeypatch.setattr(work_files, "refresh_eh_derived_artifacts", rebuild)
    monkeypatch.setattr(work_files, "own_programs", lambda root, pkg: True)  # the pilot
    socket = _now(repo)[1]  # the plumber sets a radiator over the electrician's socket
    over = Row(
        0, socket.room, "radiator", socket.place, socket.along, length=1000, x=socket.x, y=socket.y
    )
    water = repo / sections.WATER.table
    water.parent.mkdir(parents=True, exist_ok=True)
    water.write_text(section_files.rows_csv([]), encoding="utf-8")
    with _client(repo) as client:
        came = client.post(
            "/api/section/returns",
            headers=FOREMAN,
            data={"section": "water"},
            files=[("files", ("ВК_точки.csv", section_files.rows_csv([over]).encode()))],
        )
        assert came.status_code == 200, came.text
        met = came.json()["parts"][-1]
        assert met["title"] == "Пересечения с другими разделами и домом"
        assert len(met["lines"]) == 1 and "закрыт прибором" in met["lines"][0]
        before = len(client.get("/api/issues", headers=GIP).json())
        job = _done(
            client, client.post("/api/section/returns/1/apply", headers=GIP, json={}).json()
        )
        assert job["status"] == "succeeded", job
        issues = client.get("/api/issues", headers=GIP).json()
        assert len(issues) == before + 1
        assert issues[0]["title"] == "Пересечения после правки раздела «Вода и отопление»"


def test_a_return_the_gip_does_not_take_stays_kept(repo: Path) -> None:  # noqa: F811
    def edit(ws: Any) -> None:
        ws["G2"] = 1100

    back = _table(repo, edit)
    with _client(repo) as client:
        files = [("files", ("ЭО_точки.xlsx", back.read_bytes()))]
        client.post("/api/section/returns", headers=FOREMAN, files=files)
        url = "/api/section/returns/1/dismiss"
        assert client.post(url, headers=FOREMAN).status_code == 403
        left = client.post(url, headers=GIP).json()
        assert left["dismissed"]["by"] == "ГИП" and left["applied"] is None
        electrics = client.get("/api/work-files", headers=FOREMAN).json()["sections"][1]
        assert electrics["waiting"] is None
        assert _now(repo)[1].height == 300
        assert (repo / section_return.RETURNS / "1" / "ЭО_точки.xlsx").is_file()


def test_the_base_is_written_in_only_with_the_confirmation(tmp_path: Path) -> None:
    record = {
        "number": 1, "file": "дом.ifc", "by": "Владелец", "at": "2026-12-23T10:00:00+00:00",
        "sha256": "", "base_sha256": "",
        "checks": [{"ok": True, "text": "Файл читается"}],
        "changes": [{
            "name": "EH_E1_Door_03", "title": "Дверь 03 · Котельная — улица",
            "lines": ["Ниже на 300 мм."], "needs": [],
            "table": [{"record": "EH_E1_Door_03", "field": "порог", "was": "0", "now": "-300"}],
            "new_opening": [{"record": "EH_E1_W_12", "field": "ширина", "was": "", "now": "846"}],
        }],
        "rooms": [], "missing": [], "outside": [{"name": "Colin", "count": 1}],
        "derived_absent": {"openings": 0, "spaces": 0},
        "plot": {
            "objects": 3, "changes": [], "names": [], "groups": {"Двор": 2},
            "missing": [{"name": "Дерево 10", "place": "Двор", "lines": []}],
            "new": [{"name": "Основание веранды", "size": [1, 2, 3]}],
        },
    }  # fmt: skip
    (tmp_path / base_return.RETURNS / "1").mkdir(parents=True)
    base_return._store(tmp_path, record)
    with _client(tmp_path) as client:
        base = client.get("/api/work-files", headers=FOREMAN).json()["sections"][0]
        came = base["waiting"]
        assert came["choices"] == {
            "remove_missing": False, "windows": True, "new": ["Основание веранды"], "missing": 1,
        }  # fmt: skip
        assert [p["key"] for p in came["parts"]] == [
            "changed",
            "windows",
            "missing",
            "new",
            "outside",
        ]
        assert came["parts"][0]["lines"] == ["Дверь 03 · Котельная — улица. Ниже на 300 мм."]
        assert came["blocked"] == ""
        url = "/api/base/returns/1/apply"
        assert client.post(url, headers=FOREMAN, json={}).status_code == 403
        assert client.post(url, headers=GIP, json={}).status_code == 428
        left = client.post("/api/base/returns/1/dismiss", headers=GIP).json()
        assert left["dismissed"]["by"] == "ГИП"
        assert (
            client.get("/api/work-files", headers=FOREMAN).json()["sections"][0]["waiting"] is None
        )
