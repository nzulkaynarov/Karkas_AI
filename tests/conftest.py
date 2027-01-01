"""Test-wide setup: the record store is a real PostgreSQL database of its own.

The suite never touches the working database. Its URL comes from KARKAS_TEST_DATABASE_URL
(CI sets it to the job's PostgreSQL service); locally it is the working URL from .env
with the database `karkas_test` (created by docker/postgres-init).

Each run of the suite works in a database of its own, `<that database>_<pid>`, created at
the start and dropped at the end (plan К3): two runs at once never share tables. A database
left by a run that was killed is dropped by the next run. The schema is built by the
Alembic migrations, and every test starts with empty tables.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.pool import NullPool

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


BASE_DATABASE_URL = _test_database_url()


def _run_database_url(base: str) -> str:
    """This run's own database next to the test database (same server and role)."""
    if not base:
        return ""
    url = make_url(base)
    return url.set(database=f"{url.database}_{os.getpid()}").render_as_string(hide_password=False)


TEST_DATABASE_URL = _run_database_url(BASE_DATABASE_URL)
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
os.environ["KARKAS_OBJECTS_HOME"] = "/nonexistent/karkas-objects"
# The live 3D editor of this host: a test that needs a scene brings its own, as on CI.
os.environ["KARKAS_PASCAL_UPSTREAM"] = "http://127.0.0.1:9"
os.environ["KARKAS_PASCAL_RUN_DIR"] = "/nonexistent/pascal-run"


@pytest.fixture(scope="session")
def database_url() -> str:
    if not TEST_DATABASE_URL:
        pytest.fail(
            "No test database: set KARKAS_TEST_DATABASE_URL or KARKAS_DATABASE_URL in .env "
            "and start docker/docker-compose.db.yml."
        )
    base = make_url(BASE_DATABASE_URL).database
    assert base not in {"karkas", "karkas_dev"}, "tests must not use the working or check DB"
    assert make_url(TEST_DATABASE_URL).database == f"{base}_{os.getpid()}"
    return TEST_DATABASE_URL


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@pytest.fixture(scope="session")
def migrated_database(database_url: str) -> Iterator[str]:
    from alembic import command
    from alembic.config import Config

    from karkas_ai.db import _engine_for

    base = make_url(BASE_DATABASE_URL).database or ""
    own = make_url(database_url).database or ""
    admin = create_engine(BASE_DATABASE_URL, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with admin.connect() as conn:
        # databases of earlier runs that were killed before they could drop theirs
        names = conn.execute(
            text("SELECT datname FROM pg_database WHERE datname LIKE :pattern"),
            {"pattern": f"{base}\\_%"},
        ).scalars()
        for name in names:
            suffix = name[len(base) + 1 :]
            if suffix.isdigit() and name != own and not _alive(int(suffix)):
                conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        conn.execute(text(f'DROP DATABASE IF EXISTS "{own}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{own}"'))
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["url"] = database_url
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    try:
        yield database_url
    finally:
        _engine_for(database_url).dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{own}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(autouse=True)
def _empty_tables(migrated_database: str) -> None:
    from karkas_ai.db import get_engine
    from karkas_ai.db.schema import metadata

    names = ", ".join(t.name for t in metadata.sorted_tables)
    with get_engine(migrated_database).begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def _no_data_sections(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A test's object has the sections of code only: the records of sections kept as data
    (`templates/sections/parts/`) belong to the object in work; a test names its own."""
    from karkas_ai.services import sections

    monkeypatch.setattr(sections, "_ROOT", tmp_path_factory.mktemp("no_parts"))
