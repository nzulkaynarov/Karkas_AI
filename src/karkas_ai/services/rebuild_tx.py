"""Transactional wrapper for derived-artifact rebuilds (snapshot -> rebuild -> rollback).

A rebuild touches base geometry, WIP summaries, deliverable PDFs/BOMs, package metadata,
the master budget and the archive. If any step fails midway, the repository would be left
with a mix of old and new artifacts (and package versions pointing at files that do not
exist). This module snapshots every derived location before the rebuild and restores it
on failure, so a rebuild either completes or leaves the previous consistent state.

User-generated runtime data that may change concurrently (LiDAR scan uploads, the issue
store with its attachments, the legacy RFC register) is excluded from the snapshot and
never rolled back.
"""

from __future__ import annotations

import fcntl
import logging
import shutil
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")

SNAPSHOT_ROOTS: tuple[str, ...] = (
    "01_BASE_GEOMETRY",
    "02_WORK_IN_PROGRESS",
    "03_DELIVERABLES",
    "04_BUDGET_AND_PROCUREMENT",
)
ARCHIVE_ROOT = "99_ARCHIVE"
LOCK_FILENAME = ".karkas_rebuild.lock"

# Path fragments (relative to repo root, POSIX style) excluded from snapshot/rollback.
EXCLUDED_PREFIXES: tuple[str, ...] = (
    "02_WORK_IN_PROGRESS/D01_Architecture_Layout/lidar_scans",
    "02_WORK_IN_PROGRESS/D01_Architecture_Layout/dh_engine/reference",
    "02_WORK_IN_PROGRESS/rfc_attachments",
    "02_WORK_IN_PROGRESS/rfc_register.json",
    "02_WORK_IN_PROGRESS/issues",
    # records people add while a rebuild runs: a rollback must not take them away
    "02_WORK_IN_PROGRESS/tasks",
    "02_WORK_IN_PROGRESS/signatures",
    "02_WORK_IN_PROGRESS/stage_packages",
    "02_WORK_IN_PROGRESS/base_returns",
    "02_WORK_IN_PROGRESS/section_returns",
    "02_WORK_IN_PROGRESS/releases",
)
EXCLUDED_DIR_NAMES: frozenset[str] = frozenset({"__pycache__"})

_process_lock = threading.Lock()


class RebuildRolledBackError(RuntimeError):
    """Raised when a rebuild failed and derived artifacts were restored."""


def _is_excluded(rel: str) -> bool:
    if any(part in EXCLUDED_DIR_NAMES for part in rel.split("/")):
        return True
    return any(rel == p or rel.startswith(p + "/") for p in EXCLUDED_PREFIXES)


def _iter_files(repo_root: Path) -> Iterator[tuple[str, Path]]:
    for root_name in SNAPSHOT_ROOTS:
        base = repo_root / root_name
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(repo_root).as_posix()
            if not _is_excluded(rel):
                yield rel, path


def _archive_batches(repo_root: Path) -> set[str]:
    """Return archive batch folders (depth 2 under 99_ARCHIVE) that currently exist."""
    archive = repo_root / ARCHIVE_ROOT
    if not archive.is_dir():
        return set()
    batches: set[str] = set()
    for group in archive.iterdir():
        if group.is_dir():
            for batch in group.iterdir():
                batches.add(batch.relative_to(repo_root).as_posix())
    return batches


class RebuildSnapshot:
    """File-level copy of all derived locations, restorable after a failed rebuild."""

    def __init__(self, repo_root: Path, store_dir: Path) -> None:
        self.repo_root = repo_root
        self._store = store_dir
        self._files: set[str] = set()
        self._archive_batches: set[str] = set()

    def capture(self) -> None:
        for rel, path in _iter_files(self.repo_root):
            dst = self._store / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dst)
            self._files.add(rel)
        self._archive_batches = _archive_batches(self.repo_root)

    def restore(self) -> None:
        # 1. Remove files created by the failed rebuild.
        for rel, path in list(_iter_files(self.repo_root)):
            if rel not in self._files:
                path.unlink(missing_ok=True)
        # 2. Put every snapshotted file back (covers modified and deleted files).
        for rel in self._files:
            dst = self.repo_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self._store / rel, dst)
        # 3. Drop archive batches created during the failed rebuild.
        for rel in _archive_batches(self.repo_root) - self._archive_batches:
            target = self.repo_root / rel
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            else:
                target.unlink(missing_ok=True)


@contextmanager
def rebuild_lock(repo_root: Path) -> Iterator[None]:
    """Serialize rebuilds within this process and across processes (CLI vs. service)."""
    with _process_lock:
        lock_path = repo_root / LOCK_FILENAME
        with open(lock_path, "a+b") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def run_rebuild_transaction(repo_root: Path, fn: Callable[[], T]) -> T:
    """Run fn under the rebuild lock; restore all derived artifacts if it raises."""
    with rebuild_lock(repo_root), tempfile.TemporaryDirectory(prefix="karkas_tx_") as tmp:
        snapshot = RebuildSnapshot(repo_root, Path(tmp))
        snapshot.capture()
        try:
            return fn()
        except Exception as exc:
            logger.exception("Rebuild failed; restoring derived artifacts from snapshot")
            snapshot.restore()
            raise RebuildRolledBackError(
                f"Пересборка прервана, производные файлы восстановлены до прежнего состояния: {exc}"
            ) from exc
