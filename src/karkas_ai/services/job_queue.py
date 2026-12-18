"""Async load-balancing job queue limiting heavy CAD/PDF/Blender concurrency."""

from __future__ import annotations

import asyncio
import threading
import uuid
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from karkas_ai.models import JobRecord

ProgressCallback = Callable[[int, str], None]
JobFn = Callable[[ProgressCallback], dict[str, Any]]


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class JobQueueManager:
    """In-memory async job queue enforcing a strict concurrency ceiling via asyncio.Semaphore."""

    def __init__(self, concurrency: int = 1, max_history: int = 30) -> None:
        self._concurrency = max(1, concurrency)
        self._max_history = max_history
        self._lock = threading.Lock()
        self._jobs: dict[str, JobRecord] = {}
        self._order: deque[str] = deque()
        self._semaphore: asyncio.Semaphore | None = None
        self._semaphore_loop: asyncio.AbstractEventLoop | None = None

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._semaphore is None or self._semaphore_loop is not loop:
            self._semaphore = asyncio.Semaphore(self._concurrency)
            self._semaphore_loop = loop
        return self._semaphore

    @property
    def concurrency_limit(self) -> int:
        return self._concurrency

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for j in self._jobs.values() if j.status in {"queued", "running"})

    def list_jobs(self) -> list[JobRecord]:
        with self._lock:
            return [
                self._jobs[jid].model_copy() for jid in reversed(self._order) if jid in self._jobs
            ]

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            item = self._jobs.get(job_id)
            return item.model_copy() if item else None

    def _update(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            current = self._jobs.get(job_id)
            if current is None:
                return
            fields["updated_at"] = _now_iso()
            self._jobs[job_id] = current.model_copy(update=fields)

    def _progress_cb(self, job_id: str) -> ProgressCallback:
        def cb(pct: int, step_message: str) -> None:
            clamped = max(0, min(100, int(pct)))
            self._update(job_id, progress_pct=clamped, step_message=step_message)

        return cb

    def enqueue(self, kind: str, title: str, fn: JobFn) -> JobRecord:
        """Queue a blocking job to run inside a worker thread guarded by the semaphore."""
        job_id = f"job-{uuid.uuid4().hex[:8]}"
        now = _now_iso()
        record = JobRecord(
            id=job_id,
            kind=kind,
            title=title,
            status="queued",
            progress_pct=0,
            step_message="В очереди (защита ресурсов сервера)",
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._jobs[job_id] = record
            self._order.append(job_id)
            while len(self._order) > self._max_history:
                evicted = self._order.popleft()
                self._jobs.pop(evicted, None)

        loop = asyncio.get_running_loop()
        loop.create_task(self._run_task(job_id, fn))
        return record.model_copy()

    async def _run_task(self, job_id: str, fn: JobFn) -> None:
        sem = self._get_semaphore()
        async with sem:
            self._update(
                job_id,
                status="running",
                progress_pct=5,
                step_message="Запуск фонового воркера...",
            )
            cb = self._progress_cb(job_id)
            try:
                result = await asyncio.to_thread(fn, cb)
            except Exception as exc:
                self._update(
                    job_id,
                    status="failed",
                    step_message="Ошибка выполнения задачи",
                    error=str(exc),
                )
            else:
                self._update(
                    job_id,
                    status="succeeded",
                    progress_pct=100,
                    step_message="Готово",
                    result=result or {},
                )
