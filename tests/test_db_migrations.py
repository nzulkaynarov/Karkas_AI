"""The record store's schema: migrations roll back and forward, and match the code."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from karkas_ai.db import get_engine
from karkas_ai.db.schema import metadata

REPO_ROOT = Path(__file__).resolve().parents[1]


def _cfg(url: str) -> Config:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


def _tables(url: str) -> set[str]:
    return set(inspect(get_engine(url)).get_table_names()) - {"alembic_version"}


def test_migrations_roll_back_and_forward(migrated_database: str) -> None:
    expected = {t.name for t in metadata.sorted_tables}
    assert _tables(migrated_database) == expected
    command.downgrade(_cfg(migrated_database), "base")
    assert _tables(migrated_database) == set()
    command.upgrade(_cfg(migrated_database), "head")
    assert _tables(migrated_database) == expected


def test_schema_in_code_matches_the_migrations(migrated_database: str) -> None:
    with get_engine(migrated_database).connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), metadata)
    assert diff == []
