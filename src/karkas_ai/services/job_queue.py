"""Job queue for heavy CAD/PDF/Blender work on a host shared with other services.

A job goes queued → (waiting_resources) → running → succeeded | failed. At most
``concurrency`` jobs hold a slot; a job that holds a slot starts only when the machine has
room for it (CPU load, free memory and, for GPU jobs, free video memory), otherwise it
waits with the reason in its status and fails with that reason after the longest wait.
GPU work (EEVEE renders, the local model) also takes the one GPU gate, so a render and a
local-model answer never fight over the 8 GB card.
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from karkas_ai.config import Settings
from karkas_ai.models import JobRecord
from karkas_ai.services.host_resources import HostSnapshot, busy_reason, snapshot

ProgressCallback = Callable[[int, str], None]
JobFn = Callable[[ProgressCallback], dict[str, Any]]
Resource = Literal["cpu", "gpu"]

_ACTIVE = {"queued", "waiting_resources", "running"}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class JobQueueManager:
    """In-memory queue with a concurrency ceiling, a host-resource check and a GPU gate."""

    def __init__(
        self,
        concurrency: int = 1,
        max_history: int = 30,
        cfg: Settings | None = None,
        probe: Callable[[], HostSnapshot] = snapshot,
    ) -> None:
        self._concurrency = max(1, concurrency)
        self._max_history = max_history
        self._cfg = cfg
        self._probe = probe
        self._lock = threading.Lock()
        self._jobs: dict[str, JobRecord] = {}
        self._order: deque[str] = deque()
        self._semaphore: asyncio.Semaphore | None = None
        self._gpu: asyncio.Semaphore | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def _bind_loop(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._semaphore = asyncio.Semaphore(self._concurrency)
            self._gpu = asyncio.Semaphore(1)
            self._loop = loop

    def gpu_gate(self) -> asyncio.Semaphore:
        """The one GPU of the host: EEVEE renders and local-model answers take turns."""
        self._bind_loop()
        assert self._gpu is not None
        return self._gpu

    @property
    def concurrency_limit(self) -> int:
        return self._concurrency

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for j in self._jobs.values() if j.status in _ACTIVE)

    def _with_position(self, record: JobRecord) -> JobRecord:
        """Copy of the record; a queued job also gets its place in the line (1 = next)."""
        if record.status != "queued":
            return record.model_copy(update={"queue_position": None})
        ahead = 0
        for jid in self._order:
            if jid == record.id:
                break
            other = self._jobs.get(jid)
            if other is not None and other.status == "queued":
                ahead += 1
        return record.model_copy(update={"queue_position": ahead + 1})

    def list_jobs(self) -> list[JobRecord]:
        with self._lock:
            return [
                self._with_position(self._jobs[jid])
                for jid in reversed(self._order)
                if jid in self._jobs
            ]

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            item = self._jobs.get(job_id)
            return self._with_position(item) if item else None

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

    def enqueue(self, kind: str, title: str, fn: JobFn, resource: Resource = "cpu") -> JobRecord:
        """Queue a blocking job to run in a worker thread once a slot and the machine allow."""
        job_id = f"job-{uuid.uuid4().hex[:8]}"
        now = _now_iso()
        record = JobRecord(
            id=job_id,
            kind=kind,
            title=title,
            status="queued",
            resource=resource,
            progress_pct=0,
            step_message="В очереди",
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._jobs[job_id] = record
            self._order.append(job_id)
            while len(self._order) > self._max_history:
                evicted = self._order[0]
                if self._jobs.get(evicted) and self._jobs[evicted].status in _ACTIVE:
                    break  # never forget a job that is still waiting or running
                self._order.popleft()
                self._jobs.pop(evicted, None)

        self._bind_loop()
        asyncio.get_running_loop().create_task(self._run_task(job_id, fn, resource))
        return self._with_position(record)

    async def _wait_for_room(self, job_id: str, resource: Resource) -> str | None:
        """Wait until the host has room; the reason if it never did within the longest wait."""
        cfg = self._cfg
        if cfg is None:
            return None
        deadline = time.monotonic() + cfg.host_resource_max_wait_s
        while True:
            reason = busy_reason(cfg, self._probe(), needs_gpu=resource == "gpu")
            if reason is None:
                return None
            if time.monotonic() >= deadline:
                return reason
            self._update(
                job_id,
                status="waiting_resources",
                step_message=f"Ждёт ресурсов сервера: {reason}",
            )
            await asyncio.sleep(cfg.host_resource_poll_s)

    async def _run_task(self, job_id: str, fn: JobFn, resource: Resource) -> None:
        assert self._semaphore is not None and self._gpu is not None
        async with self._semaphore:
            reason = await self._wait_for_room(job_id, resource)
            if reason is not None:
                minutes = round((self._cfg.host_resource_max_wait_s if self._cfg else 0) / 60)
                self._update(
                    job_id,
                    status="failed",
                    step_message="Не запущено: сервер был занят",
                    error=f"Сервер был занят дольше {minutes} мин: {reason}. Запустите позже.",
                )
                return
            if resource == "gpu":
                if self._gpu.locked():
                    self._update(
                        job_id,
                        status="waiting_resources",
                        step_message="Ждёт видеокарту: на ней сейчас работает модель ИИ-ГИП",
                    )
                async with self._gpu:
                    await self._execute(job_id, fn)
            else:
                await self._execute(job_id, fn)

    async def _execute(self, job_id: str, fn: JobFn) -> None:
        self._update(job_id, status="running", progress_pct=5, step_message="Запуск")
        try:
            result = await asyncio.to_thread(fn, self._progress_cb(job_id))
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
