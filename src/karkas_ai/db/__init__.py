"""The portal's record store: PostgreSQL through SQLAlchemy 2.0 (plan package 2.2).

Records (issues and their threads, later assignments, participants, AI instructions) live
in one database; files (attachments, photos, models) stay on disk and the records point
at them. The schema changes only through Alembic migrations (`migrations/`).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Connection, Engine, create_engine

from karkas_ai.config import get_settings


class DatabaseNotConfigured(RuntimeError):
    """KARKAS_DATABASE_URL is empty."""


@lru_cache(maxsize=4)
def _engine_for(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


def get_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    if not url:
        raise DatabaseNotConfigured(
            "KARKAS_DATABASE_URL is not set: the record store (PostgreSQL) is required."
        )
    return _engine_for(url)


@contextmanager
def transaction(url: str | None = None) -> Iterator[Connection]:
    """One database transaction: committed on success, rolled back on any error."""
    with get_engine(url).begin() as conn:
        yield conn
