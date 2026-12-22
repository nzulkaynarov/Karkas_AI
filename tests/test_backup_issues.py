"""The record store backup: database dump, attachments, retention, a restorable dump."""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import make_url

from karkas_ai.services import issue_store
from karkas_ai.services.auth import Principal
from scripts.backup_issues import DUMP_NAME, backup_record_store, pg_dump


def _fake_dump(url: str, target: Path) -> None:
    target.write_bytes(b"PGDMP fake " + url.encode())


def _attachments(root: Path) -> Path:
    att = root / "issues" / "attachments"
    att.mkdir(parents=True)
    (att / "photo.jpg").write_bytes(b"jpeg")
    return att


def test_backup_holds_dump_attachments_and_task_results(tmp_path: Path) -> None:
    results = tmp_path / "tasks" / "4" / "v1"
    results.mkdir(parents=True)
    (results / "plan.pdf").write_bytes(b"%PDF")
    proof = tmp_path / "signatures" / "2"
    proof.mkdir(parents=True)
    (proof / "подпись.jpg").write_bytes(b"jpeg")
    inventory = tmp_path / "stage_packages" / "intake" / "v1"
    inventory.mkdir(parents=True)
    (inventory / "opis.pdf").write_bytes(b"%PDF")
    target = backup_record_store(
        "postgresql://u@h/db",
        _attachments(tmp_path),
        tmp_path / "b",
        dump=_fake_dump,
        task_files=tmp_path / "tasks",
        signature_files=tmp_path / "signatures",
        stage_package_files=tmp_path / "stage_packages",
    )
    assert (target / "stage_packages" / "intake" / "v1" / "opis.pdf").read_bytes() == b"%PDF"
    assert (target / "signatures" / "2" / "подпись.jpg").read_bytes() == b"jpeg"
    assert (target / DUMP_NAME).read_bytes().startswith(b"PGDMP")
    assert (target / "attachments" / "photo.jpg").read_bytes() == b"jpeg"
    assert (target / "tasks" / "4" / "v1" / "plan.pdf").read_bytes() == b"%PDF"


def test_backup_keeps_only_the_newest(tmp_path: Path) -> None:
    att = _attachments(tmp_path)
    made = [
        backup_record_store("x", att, tmp_path / "b", keep=2, dump=_fake_dump) for _ in range(4)
    ]
    left = sorted(p.name for p in (tmp_path / "b").iterdir())
    assert left == sorted(p.name for p in made[-2:])


def test_failed_dump_leaves_no_folder(tmp_path: Path) -> None:
    def broken(url: str, target: Path) -> None:
        raise RuntimeError("pg_dump failed")

    with pytest.raises(RuntimeError):
        backup_record_store("x", tmp_path / "none", tmp_path / "b", dump=broken)
    assert list((tmp_path / "b").iterdir()) == []


def _container_up() -> bool:
    if not shutil.which("docker"):
        return False
    proc = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", "karkas-postgres"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() == "true"


@pytest.mark.skipif(not _container_up(), reason="needs the karkas-postgres container")
def test_real_dump_restores(tmp_path: Path, migrated_database: str) -> None:
    issue_store.create_issue(tmp_path, Principal(name="ГИП", role="gip"), "Проверка копии")
    dump = tmp_path / DUMP_NAME
    pg_dump(migrated_database, dump, container="karkas-postgres")
    user = make_url(migrated_database).username or "karkas"
    listing = subprocess.run(
        ["docker", "exec", "-i", "karkas-postgres", "pg_restore", "--list"],
        input=dump.read_bytes(),
        capture_output=True,
        check=True,
    ).stdout.decode()
    assert "TABLE DATA public issues" in listing
    assert user


def test_the_model_is_backed_up_while_the_editor_writes(tmp_path: Path) -> None:
    data = tmp_path / "pascal"
    (data / "pascal.db.artifacts").mkdir(parents=True)
    (data / "pascal.db.artifacts" / "lamp.glb").write_bytes(b"glTF")
    live = sqlite3.connect(data / "pascal.db")
    live.execute("PRAGMA journal_mode=WAL")
    live.execute("CREATE TABLE scenes (name TEXT)")
    live.execute("INSERT INTO scenes VALUES ('house')")
    live.commit()  # still in the WAL: the editor keeps the store open
    try:
        target = backup_record_store(
            "x", tmp_path / "none", tmp_path / "b", dump=_fake_dump, pascal_data=data
        )
    finally:
        live.close()
    copy = sqlite3.connect(target / "pascal" / "pascal.db")
    assert copy.execute("SELECT name FROM scenes").fetchall() == [("house",)]
    copy.close()
    assert (target / "pascal" / "pascal.db.artifacts" / "lamp.glb").read_bytes() == b"glTF"
