"""A release: the object's files frozen with their fingerprints, checked and compared."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pypdf import PdfReader
from sqlalchemy import insert

from karkas_ai.db import transaction
from karkas_ai.db.schema import task_results, tasks
from karkas_ai.services import album, release, section_files, sections, task_store
from tests.test_clashes import WATER, WIRES, _repo
from tests.test_work_files import FOREMAN, GIP, GUEST, _client

BOM = Path("03_DELIVERABLES/PKG_02_MEP_HVAC/04_BOM_Spec.xlsx")


def _bom(root: Path, radiators: int) -> None:
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.append(["Артикул", "Наименование позиции", "Ед. изм.", "Количество (Qty)", "Цена, USD"])
    sheet.append(["R", "Радиатор", "шт", radiators, 120])
    sheet.append(["P", "Труба", "м", 40, 2])
    (root / BOM).parent.mkdir(parents=True, exist_ok=True)
    book.save(root / BOM)
    meta = json.dumps({"current_version": f"v1.{radiators}"})
    (root / BOM.parent / "package_meta.json").write_text(meta, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = _repo(tmp_path)
    for path in release.BASE[:2]:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("ISO-10303-21;", encoding="utf-8")
    _bom(root, 5)
    return root


def test_a_release_keeps_the_files_with_their_fingerprints(repo: Path) -> None:
    record = release.make(repo, "ГИП", " Перед электромонтажом ")
    assert (record["number"], record["by"], record["note"]) == (1, "ГИП", "Перед электромонтажом")
    assert record["packages"] == {"PKG_02_MEP_HVAC": "v1.5"} and record["clashes"] == []
    kept = {f["path"]: f for f in record["files"]}
    assert kept[sections.WATER.table.as_posix()]["group"] == "Таблицы"
    assert kept[BOM.as_posix()]["group"] == "Пакеты" and len(kept[BOM.as_posix()]["sha256"]) == 64
    assert release.verify(repo, 1) == []
    # the object goes on; the release stays as it was
    (repo / sections.WATER.table).write_text(section_files.rows_csv(WATER[:1]), encoding="utf-8")
    assert release.verify(repo, 1) == []
    copy = release.file_of(repo, 1, sections.WATER.table.as_posix())
    assert len(section_files.parse_csv(copy.read_text("utf-8"))) == 2
    # a copy somebody rewrote is named
    copy.write_text("x", encoding="utf-8")
    assert release.verify(repo, 1) == [f"{sections.WATER.table.as_posix()}: изменён после выпуска"]
    with pytest.raises(release.ReleaseError, match="Такого файла"):
        release.file_of(repo, 1, "../../.env")


def test_the_standing_clashes_are_written_into_the_release(repo: Path) -> None:
    table = repo / sections.ELECTRICS.table
    table.write_text(section_files.rows_csv(WIRES[3:5]), encoding="utf-8")
    record = release.make(repo, "ГИП")
    assert len(record["clashes"]) == 1 and "закрыт прибором" in record["clashes"][0]


def test_the_client_is_shown_the_views_and_the_model_of_the_latest_release(repo: Path) -> None:
    for path, data in ((release.RENDERS / "01_air.png", b"png"), (release.MODEL, b"glTF")):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(data)
    titles = json.dumps([{"filename": "01_air.png", "title": "Участок сверху"}])
    (repo / release.RENDER_TITLES).write_text(titles, encoding="utf-8")
    release.make(repo, "ГИП")
    (repo / release.RENDERS / "01_air.png").write_bytes(b"newer")  # the work goes on
    seen = release.shown(repo)
    assert seen is not None
    assert seen["views"] == [{"name": "01_air.png", "title": "Участок сверху"}]
    assert seen["model"] == "preview.glb"
    assert release.shown_file(repo, "01_air.png").read_bytes() == b"png"
    assert release.shown_file(repo, "preview.glb").read_bytes() == b"glTF"
    for name in ("visuals_manifest.json", "../release.json", "dream_home.ifc"):
        with pytest.raises(release.ReleaseError):
            release.shown_file(repo, name)


def test_no_release_without_the_base(tmp_path: Path) -> None:
    with pytest.raises(release.ReleaseError, match="Нет файлов основы"):
        release.make(_repo(tmp_path), "ГИП")
    assert release.listing(tmp_path) == []


def test_two_releases_are_compared_by_files_and_by_money(repo: Path) -> None:
    release.make(repo, "ГИП")
    _bom(repo, 8)
    release.make(repo, "ГИП")
    says = release.compare(repo, 1, 2)
    assert [f["path"] for f in says["files"]] == [
        BOM.as_posix(),
        (BOM.parent / "package_meta.json").as_posix(),
    ]
    assert says["lines"] == [
        {"package": "PKG_02_MEP_HVAC", "name": "Радиатор", "was": 5.0, "now": 8.0, "money": 360.0}
    ]
    assert says["money"] == 360.0 and says["packages"] == {"PKG_02_MEP_HVAC": ["v1.5", "v1.8"]}
    assert [r["number"] for r in release.listing(repo)] == [2, 1]


def _answer(over: str, status: str, text: str) -> None:
    """An answer of the ИИ-ГИП to «Текст к альбому», written over this release."""
    with transaction() as conn:
        task = conn.execute(
            insert(tasks)
            .values(
                title="Текст к альбому",
                domain="D01_Architecture_Layout",
                stage="concept",
                template_key=f"ai:album_text#{over}{status}{len(text)}",
                assignee=task_store.AI_PARTY,
                approver="role:gip",
                issued_by_name="ГИП",
                issued_by_role="gip",
                state="approved" if status == "approved" else "approval",
            )  # fmt: skip
            .returning(tasks.c.id)
        ).scalar_one()
        conn.execute(
            insert(task_results).values(
                task_id=task,
                version=1,
                note=text,
                made_by=task_store.AI_PARTY,
                entered_by_name="ИИ-ГИП",
                entered_by_role="ai",
                status=status,
                inputs={"release": over},
                approved_by="Алишер" if status == "approved" else None,
            )  # fmt: skip
        )


def test_a_text_becomes_paragraphs_lists_and_headings() -> None:
    made = album._words(
        "Черновик ИИ-ГИП, пока его не допустил человек.\n\n"
        "Что это за дом\n**Дом** на `104` м² (Паспорт объекта, 14e6cfd7).\nОдин этаж (первый).\n\n"
        "## Что решено\n1. Кухня\n- Зал <b>\n\n"
        "Источники: паспорт.\n\nДля сведения ГИПа: сверить сумму.\nИ площадь."
    )
    assert made == (
        "<h2>Что это за дом</h2><p>Дом на 104 м². Один этаж (первый).</p>"
        "<h2>Что решено</h2><ul><li>Кухня</li><li>Зал &lt;b&gt;</li></ul>"
    )


def test_only_the_gip_makes_a_release_and_the_team_reads_it(repo: Path) -> None:
    with _client(repo) as client:
        client_: TestClient = client
        assert client_.post("/api/releases", headers=FOREMAN, json={}).status_code == 403
        assert client_.get("/api/shown", headers=GUEST).json() == {"number": None}
        assert client_.get("/api/shown/album", headers=GUEST).status_code == 404
        coming = client_.get("/api/releases/next", headers=FOREMAN).json()
        assert (coming["number"], coming["packages"]) == (1, {"PKG_02_MEP_HVAC": "v1.5"})
        assert coming["clashes"] == [] and coming["titles"]["PKG_02_MEP_HVAC"] == "Отопление и вода"
        made = client_.post("/api/releases", headers=GIP, json={"note": "Первый"})
        assert made.status_code == 200, made.text
        assert made.json()["number"] == 1
        listed = client_.get("/api/releases", headers=FOREMAN).json()
        assert listed[0]["note"] == "Первый" and isinstance(listed[0]["files"], int)
        assert listed[0]["broken"] == []
        assert listed[0]["albums"] == [{"key": "PKG_02_MEP_HVAC", "title": "Отопление и вода"}]
        # the client sees the release and nothing of the work in progress
        seen = client_.get("/api/shown", headers=GUEST).json()
        assert seen["number"] == 1 and seen["views"] == [] and seen["model"] == ""
        assert seen["rooms"][0] == {"number": 1, "name": "Кухня", "area_m2": 12.0}
        assert client_.get("/api/shown/album", headers=GUEST).content[:4] == b"%PDF"
        assert client_.get("/api/shown/file/base_plan.json", headers=GUEST).status_code == 404
        assert client_.get("/api/releases/next", headers=GUEST).status_code == 403
        one = client_.get("/api/releases/1", headers=FOREMAN).json()
        assert one["broken"] == [] and one["files"][0]["group"] == "Основа"
        sent = client_.get(f"/api/releases/1/file/{BOM.as_posix()}", headers=FOREMAN)
        assert sent.status_code == 200 and sent.content[:2] == b"PK"
        assert client_.get("/api/releases/1/file/.env", headers=FOREMAN).status_code == 404
        assert client_.get("/api/releases/7", headers=FOREMAN).status_code == 404
        assert client_.get("/api/releases", headers=GUEST).status_code == 403
        # the album of a release is made from its kept files, once
        first = client_.get("/api/releases/1/album/client", headers=FOREMAN)
        assert first.status_code == 200 and first.content[:4] == b"%PDF"
        text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(first.content)).pages)
        assert "Альбом для заказчика" in text and "Выпуск 1 от" in text and "1. Кухня" in text
        assert client_.get("/api/releases/1/album/client", headers=FOREMAN).content == first.content
        assert client_.get("/api/releases/1/album/PKG_09", headers=FOREMAN).status_code == 404
        assert client_.get("/api/releases/1/album/client", headers=GUEST).status_code == 403
        # a text about the project goes in once a person admitted one written over this release
        _answer("выпуск 1", "submitted", "Никто не допустил.")
        _answer("выпуск 2", "approved", "Про другой выпуск.")
        assert client_.get("/api/releases/1/album/client", headers=FOREMAN).content == first.content
        _answer(
            "выпуск 1", "approved", "Дом на 104 м².\n\n- Кухня\n- Котельная\n\nИсточники: выпуск."
        )
        with_text = client_.get("/api/shown/album", headers=GUEST)
        said = "".join(p.extract_text() for p in PdfReader(io.BytesIO(with_text.content)).pages)
        assert "О проекте" in said and "Дом на 104 м²." in said and "Источники" not in said
        assert "допустил: Алишер" in said and "Никто не допустил" not in said
        assert "Про другой выпуск" not in said
        client_.post("/api/releases", headers=GIP, json={})
        assert client_.get("/api/releases/1/compare/2", headers=FOREMAN).json()["files"] == []
