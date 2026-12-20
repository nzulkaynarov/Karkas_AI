#!/usr/bin/env python3
"""Move the issue store from SQLite (issues.sqlite3) into the record store (PostgreSQL).

Plan package 2.2. Ids are kept, so links like «замечание №1» and attachment names stay
valid; identity counters are moved past the largest id. After copying, every row is read
back from both sides and compared field by field; any difference rolls the whole move
back. The SQLite file is left in place and renamed only with --retire after a clean check.

    uv run python scripts/migrate_issues_to_postgres.py [--sqlite PATH] [--retire]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Table, func, insert, select, text

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from karkas_ai.db import get_engine  # noqa: E402
from karkas_ai.db.schema import (  # noqa: E402
    issue_attachments,
    issue_events,
    issue_proposals,
    issues,
)

DEFAULT_SQLITE = REPO_ROOT / "02_WORK_IN_PROGRESS" / "issues" / "issues.sqlite3"
# Parent tables first: events point at issues, attachments at events.
TABLES: tuple[Table, ...] = (issues, issue_events, issue_proposals, issue_attachments)
JSON_COLUMNS = {
    "affected_domains",
    "resolved_versions",
    "scene_point",
    "data",
    "changes",
    "impacts",
}
BOOL_COLUMNS = {"red_zone"}
TIME_COLUMNS = {"created_at", "updated_at", "decided_at"}


class MismatchError(RuntimeError):
    """The copy does not equal the source."""


def _convert(column: str, value: Any) -> Any:
    if value is None:
        return None
    if column in JSON_COLUMNS:
        return json.loads(value) if isinstance(value, str) else value
    if column in BOOL_COLUMNS:
        return bool(value)
    if column in TIME_COLUMNS:
        return datetime.fromisoformat(value) if isinstance(value, str) else value
    return value


def _normal(row: dict[str, Any]) -> dict[str, Any]:
    """Comparable form of a row from either side."""
    out: dict[str, Any] = {}
    for key, value in row.items():
        value = _convert(key, value)
        if isinstance(value, datetime):
            value = value.isoformat()
        out[key] = value
    return out


def _source_rows(src: sqlite3.Connection, table: Table) -> list[dict[str, Any]]:
    cols = [c.name for c in table.columns]
    present = {r[1] for r in src.execute(f"PRAGMA table_info({table.name})")}
    picked = [c for c in cols if c in present]
    rows = src.execute(f"SELECT {', '.join(picked)} FROM {table.name} ORDER BY id").fetchall()
    return [dict(zip(picked, r, strict=True)) for r in rows]


def _target_rows(conn: Connection, table: Table, columns: list[str]) -> list[dict[str, Any]]:
    query = select(*(table.c[c] for c in columns)).order_by(table.c.id)
    return [dict(r) for r in conn.execute(query).mappings()]


def migrate(sqlite_path: Path, url: str | None = None) -> dict[str, int]:
    """Copy and verify in one transaction; returns rows per table."""
    src = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    counts: dict[str, int] = {}
    try:
        with get_engine(url).begin() as conn:
            for table in TABLES:
                if conn.execute(select(func.count()).select_from(table)).scalar_one():
                    raise MismatchError(f"{table.name} already has rows: refusing to mix data")
            source: dict[str, list[dict[str, Any]]] = {}
            for table in TABLES:
                rows = _source_rows(src, table)
                source[table.name] = rows
                if rows:
                    conn.execute(
                        insert(table),
                        [{k: _convert(k, v) for k, v in r.items()} for r in rows],
                    )
                    conn.execute(
                        text(
                            f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                            f"(SELECT max(id) FROM {table.name}))"
                        )
                    )
                counts[table.name] = len(rows)
            for table in TABLES:
                rows = source[table.name]
                cols = list(rows[0].keys()) if rows else ["id"]
                copied = _target_rows(conn, table, cols)
                if [_normal(r) for r in rows] != [_normal(r) for r in copied]:
                    raise MismatchError(f"{table.name}: copy differs from the source")
    finally:
        src.close()
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sqlite", type=Path, default=DEFAULT_SQLITE)
    parser.add_argument(
        "--retire", action="store_true", help="rename the SQLite file after a clean move"
    )
    args = parser.parse_args()
    if not args.sqlite.is_file():
        print(f"No SQLite store at {args.sqlite}; nothing to move.")
        return 0
    counts = migrate(args.sqlite)
    print("Moved and verified:", ", ".join(f"{k} {v}" for k, v in counts.items()))
    if args.retire:
        retired = args.sqlite.with_name(args.sqlite.name + ".migrated")
        args.sqlite.rename(retired)
        print(f"SQLite file kept as {retired}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
