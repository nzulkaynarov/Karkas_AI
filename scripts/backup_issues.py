#!/usr/bin/env python3
"""Back up the record store (PostgreSQL dump + record files) outside the repository.

Records live in PostgreSQL (plan package 2.2), their files on disk: issue attachments in
02_WORK_IN_PROGRESS/issues/attachments/, assignment results in 02_WORK_IN_PROGRESS/tasks/,
the proof of outside signatures in 02_WORK_IN_PROGRESS/signatures/ and the inventories of
stage packages in 02_WORK_IN_PROGRESS/stage_packages/, returned base files in
02_WORK_IN_PROGRESS/base_returns/, section_returns/ and the releases in releases/; all are
outside Git and outside the rebuild rollback, so they need their own copy. The 3D model goes
with them: Pascal keeps its
projects in one SQLite file, with the models of authored objects (lamps, basins) and the
viewer links beside it; without the objects' folder a restored project opens without them.
The database is dumped with pg_dump in its custom format (consistent snapshot while the
portal writes; restore with pg_restore).
pg_dump runs inside the database container (`docker exec`), or from PATH when
KARKAS_PG_CONTAINER is empty. Old copies beyond --keep are removed.

Usage:
    uv run python scripts/backup_issues.py [--dest /data/backups/karkas_ai/records] [--keep 30]
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

DEFAULT_DEST = Path("/data/backups/karkas_ai/records")
PREFIX = "records-"
DUMP_NAME = "karkas.dump"
PASCAL_DATA = Path.home() / ".pascal" / "data"
PASCAL_DB = "pascal.db"
PASCAL_FOLDERS = ("pascal.db.artifacts", "shares")

Dumper = Callable[[str, Path], None]


def pg_dump(url: str, target: Path, container: str | None = None) -> None:
    """Write a custom-format dump of the database at `url` into `target`."""
    u = make_url(url)
    if container is None:
        container = os.environ.get("KARKAS_PG_CONTAINER", "karkas-postgres")
    env: dict[str, str] | None = None
    if container:
        # Inside the container the server is local: no password, its own port.
        cmd = ["docker", "exec", container, "pg_dump", "-U", u.username or "postgres"]
    else:
        cmd = ["pg_dump", "-h", u.host or "127.0.0.1", "-p", str(u.port or 5432)]
        cmd += ["-U", u.username or ""]
        env = {**os.environ, "PGPASSWORD": u.password or ""}
    cmd += ["-Fc", u.database or ""]
    with target.open("wb") as out:
        proc = subprocess.run(
            cmd, stdout=out, stderr=subprocess.PIPE, env=env, check=False, timeout=600
        )
    if proc.returncode != 0:
        detail = proc.stderr.decode(errors="replace").strip()[:500]
        raise RuntimeError(f"pg_dump failed: {detail}")
    if target.stat().st_size == 0:
        raise RuntimeError("pg_dump wrote an empty file")


def copy_pascal(data: Path, target: Path) -> None:
    """Copy Pascal's project store while the editor may be writing, and check the copy."""
    target.mkdir(parents=True)
    # The online backup API takes one consistent state, with what is still in the WAL. The
    # database goes first: an object authored meanwhile is then extra, never missing.
    source = sqlite3.connect(f"{(data / PASCAL_DB).as_uri()}?mode=ro", uri=True)
    copy = sqlite3.connect(target / PASCAL_DB)
    try:
        source.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")
        state = copy.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        copy.close()
        source.close()
    if state != "ok":
        raise RuntimeError(f"the copy of the Pascal store is damaged: {state}")
    for name in PASCAL_FOLDERS:
        if (data / name).is_dir():
            shutil.copytree(data / name, target / name)


def backup_record_store(
    url: str,
    attachments: Path,
    dest_root: Path,
    keep: int = 30,
    dump: Dumper = pg_dump,
    task_files: Path | None = None,
    signature_files: Path | None = None,
    stage_package_files: Path | None = None,
    base_return_files: Path | None = None,
    pascal_data: Path | None = None,
    section_return_files: Path | None = None,
    release_files: Path | None = None,
) -> Path:
    """Dump the database and copy record files into dest_root/records-<UTC stamp>/."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = dest_root / f"{PREFIX}{stamp}"
    tmp = dest_root / f".{PREFIX}{stamp}.partial"
    tmp.mkdir(parents=True)
    try:
        dump(url, tmp / DUMP_NAME)
        if attachments.is_dir():
            shutil.copytree(attachments, tmp / "attachments")
        if task_files is not None and task_files.is_dir():
            shutil.copytree(task_files, tmp / "tasks")
        if signature_files is not None and signature_files.is_dir():
            shutil.copytree(signature_files, tmp / "signatures")
        if stage_package_files is not None and stage_package_files.is_dir():
            shutil.copytree(stage_package_files, tmp / "stage_packages")
        if base_return_files is not None and base_return_files.is_dir():
            shutil.copytree(base_return_files, tmp / "base_returns")
        if section_return_files is not None and section_return_files.is_dir():
            shutil.copytree(section_return_files, tmp / "section_returns")
        if release_files is not None and release_files.is_dir():
            shutil.copytree(release_files, tmp / "releases")
        if pascal_data is not None and (pascal_data / PASCAL_DB).is_file():
            copy_pascal(pascal_data, tmp / "pascal")
        tmp.rename(target)  # a backup folder is either complete or absent
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise

    backups = sorted(p for p in dest_root.iterdir() if p.is_dir() and p.name.startswith(PREFIX))
    for old in backups[: max(len(backups) - keep, 0)]:
        shutil.rmtree(old)
    return target


def main() -> int:
    from karkas_ai.config import get_settings

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dest",
        type=Path,
        default=Path(os.environ.get("KARKAS_RECORDS_BACKUP_DIR", DEFAULT_DEST)),
    )
    parser.add_argument("--keep", type=int, default=30, help="number of backups to keep")
    parser.add_argument(
        "--no-model",
        action="store_true",
        help="leave the Pascal store out: an object led apart has no project in it",
    )
    args = parser.parse_args()
    if args.keep < 1:
        parser.error("--keep must be at least 1")

    cfg = get_settings()
    if not cfg.database_url:
        print("KARKAS_DATABASE_URL is not set; nothing to back up.", file=sys.stderr)
        return 1
    attachments = cfg.wip_dir / "issues" / "attachments"
    result = backup_record_store(
        cfg.database_url,
        attachments,
        args.dest,
        args.keep,
        task_files=cfg.wip_dir / "tasks",
        signature_files=cfg.wip_dir / "signatures",
        stage_package_files=cfg.wip_dir / "stage_packages",
        base_return_files=cfg.wip_dir / "base_returns",
        section_return_files=cfg.wip_dir / "section_returns",
        release_files=cfg.wip_dir / "releases",
        pascal_data=None if args.no_model else PASCAL_DATA,
    )
    if not args.no_model and not (result / "pascal" / PASCAL_DB).is_file():
        print(
            f"No Pascal store at {PASCAL_DATA}: the 3D model is not in this copy.", file=sys.stderr
        )
    print(f"Record store backed up to {result}")
    if args.dest == DEFAULT_DEST and cfg.repo_root.resolve() == REPO_ROOT:
        # the daily run of the first object: the objects led apart are copied with it
        return subprocess.run(  # noqa: S603 — this checkout's own script
            [sys.executable, str(REPO_ROOT / "scripts" / "object_desk.py"), "backup-all"],
            cwd=REPO_ROOT,
            check=False,
        ).returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
