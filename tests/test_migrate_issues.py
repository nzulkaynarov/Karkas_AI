"""Moving the issue store from SQLite to PostgreSQL: same ids, same values, verified."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from karkas_ai.services import issue_store
from karkas_ai.services.auth import Principal
from scripts.migrate_issues_to_postgres import MismatchError, migrate

# The SQLite schema as the store left it (user_version 4).
OLD_SCHEMA = """
CREATE TABLE issues (
    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open', ball_party TEXT,
    author_name TEXT NOT NULL, author_role TEXT NOT NULL, origin_domain TEXT NOT NULL,
    affected_domains TEXT NOT NULL DEFAULT '[]', red_zone INTEGER NOT NULL DEFAULT 0,
    room_num INTEGER, element_mark TEXT, plan_x_mm REAL, plan_y_mm REAL, sheet_pkg TEXT,
    sheet_file TEXT, sheet_page INTEGER, sheet_x REAL, sheet_y REAL, proposal_id TEXT,
    resolved_versions TEXT NOT NULL DEFAULT '[]', legacy_id TEXT UNIQUE,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, client_id TEXT, scene_point TEXT);
CREATE TABLE issue_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER NOT NULL, kind TEXT NOT NULL,
    author_name TEXT NOT NULL, author_role TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL);
CREATE TABLE issue_attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER NOT NULL, event_id INTEGER,
    stored_name TEXT NOT NULL UNIQUE, original_name TEXT NOT NULL, content_type TEXT NOT NULL,
    created_at TEXT NOT NULL);
CREATE TABLE issue_proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, issue_id INTEGER NOT NULL, kind TEXT NOT NULL,
    element_mark TEXT NOT NULL, record_id TEXT NOT NULL, changes TEXT NOT NULL,
    impacts TEXT NOT NULL DEFAULT '[]', red_zone_note TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '', author_name TEXT NOT NULL, author_role TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', job_id TEXT, error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, decided_at TEXT, decided_by TEXT);
"""
T0 = "2026-12-20T10:00:00.123456+00:00"


def _sqlite(path: Path) -> Path:
    db = path / "issues.sqlite3"
    conn = sqlite3.connect(db)
    conn.executescript(OLD_SCHEMA)
    conn.execute(
        """INSERT INTO issues (id, title, status, ball_party, author_name, author_role,
               origin_domain, affected_domains, red_zone, room_num, element_mark, plan_x_mm,
               proposal_id, resolved_versions, created_at, updated_at, client_id, scene_point)
           VALUES (7, 'О8: поднять низ', 'resolved', 'role:foreman', 'Прораб', 'foreman',
               'D01_Architecture_Layout', ?, 1, 6, 'О8', 1234.5, '3', ?, ?, ?, 'dev-1', ?)""",
        (
            json.dumps(["D01_Architecture_Layout", "D04_Custom_Fabrication"]),
            json.dumps(["PKG_03 v1.3"]),
            T0,
            T0,
            json.dumps(
                {"point": [1.0, 2.0, 0.5], "camera": {"position": [5, 5, 5], "target": [0, 0, 0]}}
            ),
        ),
    )
    conn.execute(
        """INSERT INTO issue_events (id, issue_id, kind, author_name, author_role, body, data,
               created_at) VALUES (11, 7, 'ball', 'ГИП', 'gip', '', ?, ?)""",
        (json.dumps({"to": "role:foreman", "label": "Прораб"}, ensure_ascii=False), T0),
    )
    conn.execute(
        """INSERT INTO issue_attachments (id, issue_id, event_id, stored_name, original_name,
               content_type, created_at) VALUES (2, 7, 11, 'issue7_ab.jpg', 'фото.jpg',
               'image/jpeg', ?)""",
        (T0,),
    )
    conn.execute(
        """INSERT INTO issue_proposals (id, issue_id, kind, element_mark, record_id, changes,
               impacts, author_name, author_role, status, created_at, decided_at, decided_by)
           VALUES (3, 7, 'update_opening', 'О8', 'EH-W08', ?, ?, 'Прораб', 'foreman',
               'applied', ?, ?, 'ГИП')""",
        (
            json.dumps([{"field": "sill_mm", "label": "низ", "before": 860, "after": 1000}]),
            json.dumps(["D04: фартук"], ensure_ascii=False),
            T0,
            T0,
        ),
    )
    conn.commit()
    conn.close()
    return db


def test_move_keeps_ids_and_values(tmp_path: Path, migrated_database: str) -> None:
    counts = migrate(_sqlite(tmp_path), migrated_database)
    assert counts == {
        "issues": 1,
        "issue_events": 1,
        "issue_proposals": 1,
        "issue_attachments": 1,
    }
    wip = tmp_path / "wip"
    issue = issue_store.get_issue(wip, 7)
    assert issue.title == "О8: поднять низ"
    assert issue.red_zone and issue.location.scene is not None
    assert issue.resolved_versions == ["PKG_03 v1.3"]
    assert issue.events[0].attachments[0].original_name == "фото.jpg"
    assert issue.proposals[0].changes[0].after == 1000
    assert issue.created_at.startswith("2026-12-20T10:00:00.123456")
    # New records continue after the moved ones.
    new = issue_store.create_issue(wip, Principal(name="ГИП", role="gip"), "Новое")
    assert new.id == 8


def test_move_refuses_to_mix_with_existing_rows(tmp_path: Path, migrated_database: str) -> None:
    db = _sqlite(tmp_path)
    migrate(db, migrated_database)
    with pytest.raises(MismatchError, match="already has rows"):
        migrate(db, migrated_database)
