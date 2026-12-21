"""Plan К2: an edit of the object template the portal could not read.

The portal keeps working by the last version that read; the ГИП sees why the edit was
refused, above every page and once in notifications, until the file reads again. A restart
never goes ahead while the file does not read: a fresh process would have nothing to work by.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import notifications
from karkas_ai.services.auth import required_role
from karkas_ai.services.object_template import load_template, refusal

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "templates" / "objects" / "private_house.json"
GIP_TOKEN = "gip-token-0123456789abcdef0123"
FOREMAN_TOKEN = "foreman-token-0123456789abcdef"
GIP = {"Authorization": f"Bearer {GIP_TOKEN}"}
FOREMAN = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}


def _copy(tmp_path: Path) -> Path:
    path = tmp_path / "templates" / "objects" / "private_house.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
    return path


def _edit(path: Path, text: str, step: int) -> None:
    """Write the file as a new edit: its time moves on even on a coarse file system."""
    stat = path.stat()
    path.write_text(text, encoding="utf-8")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + step * 1_000_000_000))


def _data() -> dict[str, Any]:
    return dict(json.loads(TEMPLATE.read_text(encoding="utf-8")))


def _object(tmp_path: Path) -> Settings:
    for rel in ("00_MASTER_CONTEXT", "01_BASE_GEOMETRY", "02_WORK_IN_PROGRESS", "99_ARCHIVE"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "00_MASTER_CONTEXT" / "project_passport.md").write_text("# Паспорт\n", "utf-8")
    return Settings(
        repo_root=tmp_path,
        auth_tokens=f"gip:Алишер Юсупов:{GIP_TOKEN};foreman:Бахтиёр Каримов:{FOREMAN_TOKEN}",
        auth_disabled=False,
        object_template=_copy(tmp_path),
    )


def test_a_refused_edit_says_why_in_words_and_clears_when_the_file_reads(
    tmp_path: Path,
) -> None:
    path = _copy(tmp_path)
    first = load_template(path)
    assert refusal(path) is None
    good_since = path.stat().st_mtime_ns

    # A typo: where it is, in words.
    broken = TEMPLATE.read_text(encoding="utf-8").replace('"key": "intake",', '"key": "intake"', 1)
    _edit(path, broken, 1)
    assert load_template(path) is first
    found = refusal(path)
    assert found is not None and not found.missing
    assert found.reason.startswith("В файле ошибка около строки ")
    assert "пропущена запятая" in found.reason
    assert found.good_since is not None
    assert abs(found.good_since.timestamp() - good_since / 1e9) < 1e-5
    assert found.changed_at > found.good_since

    # A gate kind this portal does not know: the stage by its name, and what to do.
    data = _data()
    data["stages"][3]["gates"].insert(0, "budget_ok")
    _edit(path, json.dumps(data, ensure_ascii=False), 2)
    found = refusal(path)
    assert found is not None
    stage = data["stages"][3]["name"]
    assert found.reason == (
        f"Стадия «{stage}» называет условие ворот «budget_ok», которого портал не знает. "
        "Если условие новое, портал нужно обновить."
    )

    # A norm marked checked without a reference.
    data = _data()
    data["norms"][0]["status"] = "Проверено"
    data["norms"][0]["ref"] = ""
    _edit(path, json.dumps(data, ensure_ascii=False), 3)
    found = refusal(path)
    assert found is not None
    assert (
        found.reason.startswith("Норма «") and "«Проверено» без ссылки на документ" in found.reason
    )

    # The file gone: the portal still works by the version it read.
    path.unlink()
    assert load_template(path) is first
    found = refusal(path)
    assert found is not None and found.missing and found.reason == "Файл удалён или переименован."

    # Fixed: nothing refused, and the fixed version is the one in use.
    _copy(tmp_path)
    assert refusal(path) is None
    assert load_template(path) is not first


def test_without_an_earlier_version_the_refusal_says_so(tmp_path: Path) -> None:
    path = tmp_path / "t.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError):
        load_template(path)
    found = refusal(path)
    assert found is not None and found.good_since is None
    assert found.reason.startswith("В файле ошибка около строки 1")


def test_only_the_gip_reads_what_was_refused(tmp_path: Path) -> None:
    assert required_role("GET", "/api/object/template") == "gip"
    cfg = _object(tmp_path)
    with TestClient(create_app(cfg)) as client:
        assert client.get("/api/object/template", headers=GIP).json() == {"refused": None}
        assert client.get("/api/object/template", headers=FOREMAN).status_code == 403

        _edit(cfg.object_template_path, "{ not json", 1)
        refused = client.get("/api/object/template", headers=GIP).json()["refused"]
        assert refused["file"] == "templates/objects/private_house.json"
        assert refused["missing"] is False and refused["good_since"] is not None
        assert refused["reason"].startswith("В файле ошибка около строки 1")
        # The rest of the portal works by the earlier version.
        assert client.get("/api/object/stage", headers=FOREMAN).status_code == 200


def test_the_gip_hears_of_each_refused_edit_once(tmp_path: Path) -> None:
    cfg = _object(tmp_path)

    def tick() -> None:
        asyncio.run(notifications.tick(cfg))

    def mine(headers: dict[str, str]) -> list[dict[str, Any]]:
        items = client.get("/api/notifications", headers=headers).json()["items"]
        return [n for n in items if "шаблон" in n["title"]]

    with TestClient(create_app(cfg)) as client:
        tick()
        assert mine(GIP) == []
        _edit(cfg.object_template_path, "{ not json", 1)
        tick()
        tick()
        (one,) = mine(GIP)
        assert one["title"] == "Правка шаблона объекта не принята"
        assert one["body"].endswith("Портал работает по прежней версии шаблона.")
        assert one["link"] == "/overview"
        assert mine(FOREMAN) == []

        # The next unreadable edit is news again; the file gone is told apart.
        _edit(cfg.object_template_path, "[]", 2)
        tick()
        assert len(mine(GIP)) == 2
        cfg.object_template_path.unlink()
        tick()
        assert mine(GIP)[0]["title"] == "Файл шаблона объекта не найден"


def test_a_restart_waits_for_a_template_that_reads(tmp_path: Path) -> None:
    bad = tmp_path / "t.json"
    bad.write_text('{"stages": [}', encoding="utf-8")
    script = REPO / "scripts" / "deploy_desk.py"
    check = (
        "import sys; sys.path.insert(0, sys.argv[1]); import deploy_desk; "
        "print(deploy_desk.template_problem())"
    )
    env = {**os.environ, "KARKAS_OBJECT_TEMPLATE": str(bad)}
    out = subprocess.run(
        [sys.executable, "-c", check, str(script.parent)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert (
        out.stdout.strip()
        == f"{bad}: В файле ошибка около строки 1: пропущено значение или стоит лишняя запятая."
    )
    env["KARKAS_OBJECT_TEMPLATE"] = str(TEMPLATE)
    out = subprocess.run(
        [sys.executable, "-c", check, str(script.parent)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == "None"


def test_deploy_with_restart_stops_before_anything_while_the_template_does_not_read(
    tmp_path: Path,
) -> None:
    bad = tmp_path / "t.json"
    bad.write_text("[]", encoding="utf-8")
    env = {
        **os.environ,
        "KARKAS_OBJECT_TEMPLATE": str(bad),
        # Nothing listens here: had the check let it through, no portal would be told.
        "KARKAS_PORT": "1",
    }
    out = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "deploy_desk.py"), "--restart", "--skip-build"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 3, out.stderr
    assert "not restarted: the object template does not read" in out.stderr
    assert "announced" not in out.stdout
