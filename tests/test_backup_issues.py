"""The issue store backup: consistent SQLite copy, attachments, retention."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from scripts.backup_issues import backup_issue_store


def _store(root: Path) -> Path:
    issues = root / "issues"
    (issues / "attachments").mkdir(parents=True)
    conn = sqlite3.connect(issues / "issues.sqlite3")
    conn.execute("CREATE TABLE issues (id INTEGER PRIMARY KEY, title TEXT)")
    conn.execute("INSERT INTO issues (title) VALUES ('О8: фартук')")
    conn.commit()
    conn.close()
    (issues / "attachments" / "photo.jpg").write_bytes(b"jpeg")
    return issues


def test_backup_copies_database_and_attachments(tmp_path: Path) -> None:
    issues = _store(tmp_path)
    target = backup_issue_store(issues, tmp_path / "backups")
    assert target is not None
    rows = sqlite3.connect(target / "issues.sqlite3").execute("SELECT title FROM issues").fetchall()
    assert rows == [("О8: фартук",)]
    assert (target / "attachments" / "photo.jpg").read_bytes() == b"jpeg"


def test_backup_keeps_only_the_newest(tmp_path: Path) -> None:
    issues = _store(tmp_path)
    made = [backup_issue_store(issues, tmp_path / "backups", keep=2) for _ in range(4)]
    left = sorted(p.name for p in (tmp_path / "backups").iterdir())
    assert left == sorted(p.name for p in made[-2:] if p)


def test_no_store_means_no_backup(tmp_path: Path) -> None:
    assert backup_issue_store(tmp_path / "missing", tmp_path / "backups") is None
    assert not (tmp_path / "backups").exists()
