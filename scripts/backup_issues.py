#!/usr/bin/env python3
"""Back up the issue store (SQLite + attachments) outside the repository.

The issue store lives in 02_WORK_IN_PROGRESS/issues/, which is excluded from Git and from
the rebuild rollback, so it needs its own copy. The database is copied with SQLite's online
backup API (consistent while the service is writing). Old copies beyond --keep are removed.

Usage:
    uv run python scripts/backup_issues.py [--dest /data/backups/karkas_ai/issues] [--keep 30]
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DEST = Path("/data/backups/karkas_ai/issues")
PREFIX = "issues-"


def backup_issue_store(issues_dir: Path, dest_root: Path, keep: int = 30) -> Path | None:
    """Copy issues.sqlite3 and attachments/ into dest_root/issues-<UTC stamp>/.

    Returns the new backup folder, or None when there is no issue store yet.
    """
    db_path = issues_dir / "issues.sqlite3"
    if not db_path.is_file():
        return None

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = dest_root / f"{PREFIX}{stamp}"
    tmp = dest_root / f".{PREFIX}{stamp}.partial"
    tmp.mkdir(parents=True)
    try:
        src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        dst = sqlite3.connect(tmp / db_path.name)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        attachments = issues_dir / "attachments"
        if attachments.is_dir():
            shutil.copytree(attachments, tmp / "attachments")
        tmp.rename(target)  # a backup folder is either complete or absent
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise

    backups = sorted(p for p in dest_root.iterdir() if p.is_dir() and p.name.startswith(PREFIX))
    for old in backups[: max(len(backups) - keep, 0)]:
        shutil.rmtree(old)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dest",
        type=Path,
        default=Path(os.environ.get("KARKAS_ISSUES_BACKUP_DIR", DEFAULT_DEST)),
    )
    parser.add_argument("--keep", type=int, default=30, help="number of backups to keep")
    args = parser.parse_args()
    if args.keep < 1:
        parser.error("--keep must be at least 1")

    issues_dir = REPO_ROOT / "02_WORK_IN_PROGRESS" / "issues"
    result = backup_issue_store(issues_dir, args.dest, args.keep)
    if result is None:
        print(f"No issue store at {issues_dir}; nothing to back up.")
    else:
        print(f"Issue store backed up to {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
