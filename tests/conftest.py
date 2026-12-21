"""Test-wide setup: the record store is a real PostgreSQL database of its own.

The suite never touches the working database. Its URL comes from KARKAS_TEST_DATABASE_URL
(CI sets it to the job's PostgreSQL service); locally it is the working URL from .env
with the database `karkas_test` (created by docker/postgres-init). The schema is built by
the Alembic migrations, and every test starts with empty tables.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import make_url, text

REPO_ROOT = Path(__file__).resolve().parents[1]


def _test_database_url() -> str:
    explicit = os.environ.get("KARKAS_TEST_DATABASE_URL", "").strip()
    if explicit:
        return explicit
    env_file = REPO_ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("KARKAS_DATABASE_URL="):
                working = line.split("=", 1)[1].strip().strip("'\"")
                if working:
                    url = make_url(working).set(database="karkas_test")
                    return url.render_as_string(hide_password=False)
    return ""


TEST_DATABASE_URL = _test_database_url()
# Settings read the environment before .env: every Settings() in the suite gets this URL.
os.environ["KARKAS_DATABASE_URL"] = TEST_DATABASE_URL
# Tests never write to the portal's Langfuse project (traces, prompt versions, scores).
os.environ["LANGFUSE_PUBLIC_KEY"] = ""
os.environ["LANGFUSE_SECRET_KEY"] = ""
# Standing instructions run in a test only when it calls ai_routines.tick itself.
os.environ["KARKAS_AI_ROUTINES_INTERVAL_S"] = "0"
os.environ["KARKAS_NOTIFICATIONS_INTERVAL_S"] = "0"
# Never a real Telegram bot from a test.
os.environ["KARKAS_TELEGRAM_BOT_TOKEN"] = ""


@pytest.fixture(scope="session")
def database_url() -> str:
    if not TEST_DATABASE_URL:
        pytest.fail(
            "No test database: set KARKAS_TEST_DATABASE_URL or KARKAS_DATABASE_URL in .env "
            "and start docker/docker-compose.db.yml."
        )
    assert make_url(TEST_DATABASE_URL).database != "karkas", "tests must not use the working DB"
    return TEST_DATABASE_URL


@pytest.fixture(scope="session")
def migrated_database(database_url: str) -> Iterator[str]:
    from alembic import command
    from alembic.config import Config

    from karkas_ai.db import get_engine

    engine = get_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = database_url
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    yield database_url


@pytest.fixture(autouse=True)
def _empty_tables(migrated_database: str) -> None:
    from karkas_ai.db import get_engine
    from karkas_ai.db.schema import metadata

    names = ", ".join(t.name for t in metadata.sorted_tables)
    with get_engine(migrated_database).begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
