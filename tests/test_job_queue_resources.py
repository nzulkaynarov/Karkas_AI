"""Heavy jobs on a shared host: they wait for room with an honest status and a place in line."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from karkas_ai.config import Settings
from karkas_ai.services.host_resources import HostSnapshot, busy_reason
from karkas_ai.services.job_queue import JobQueueManager


def _cfg(**kw: Any) -> Settings:
    base: dict[str, Any] = {
        "KARKAS_HOST_MAX_LOAD_PER_CORE": 0.85,
        "KARKAS_HOST_MIN_FREE_MEM_MB": 3072,
        "KARKAS_HOST_MIN_FREE_VRAM_MB": 2048,
        "KARKAS_HOST_RESOURCE_POLL_S": 0.01,
        "KARKAS_HOST_RESOURCE_MAX_WAIT_S": 5,
    }
    base.update(kw)
    return Settings(_env_file=None, **base)  # type: ignore[call-arg]


CALM = HostSnapshot(load_1m=1.0, cores=12, mem_available_mb=14000, vram_free_mb=7000)


def test_busy_reason_names_what_is_short() -> None:
    cfg = _cfg()
    assert busy_reason(cfg, CALM, needs_gpu=True) is None
    busy = HostSnapshot(load_1m=11.0, cores=12, mem_available_mb=2000, vram_free_mb=500)
    reason = busy_reason(cfg, busy, needs_gpu=True)
    assert reason is not None
    assert "процессор" in reason and "памяти" in reason and "видеокарта" in reason
    assert "видеокарта" not in (busy_reason(cfg, busy, needs_gpu=False) or "")


async def _wait(q: JobQueueManager, job_id: str, status: str, timeout: float = 3.0) -> Any:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job = q.get_job(job_id)
        if job and job.status == status:
            return job
        await asyncio.sleep(0.005)
    raise AssertionError(f"{job_id} never became {status}: {q.get_job(job_id)}")


def test_job_waits_for_room_then_runs() -> None:
    state = {
        "snap": HostSnapshot(load_1m=11.0, cores=12, mem_available_mb=14000, vram_free_mb=7000)
    }

    async def run() -> tuple[Any, Any]:
        q = JobQueueManager(concurrency=1, cfg=_cfg(), probe=lambda: state["snap"])
        job = q.enqueue("rebuild_eh", "Пересборка", lambda cb: {"ok": True})
        waiting = await _wait(q, job.id, "waiting_resources")
        state["snap"] = CALM
        done = await _wait(q, job.id, "succeeded")
        return waiting, done

    waiting, done = asyncio.run(run())
    assert waiting.step_message.startswith("Ждёт ресурсов сервера: процессор")
    assert done.result == {"ok": True}


def test_job_fails_with_the_reason_after_the_longest_wait() -> None:
    busy = HostSnapshot(load_1m=1.0, cores=12, mem_available_mb=500, vram_free_mb=7000)

    async def run() -> Any:
        cfg = _cfg(KARKAS_HOST_RESOURCE_MAX_WAIT_S=0.05)
        q = JobQueueManager(concurrency=1, cfg=cfg, probe=lambda: busy)
        job = q.enqueue("pascal_photo", "Фото", lambda cb: {})
        return await _wait(q, job.id, "failed")

    failed = asyncio.run(run())
    assert "памяти" in (failed.error or "") and "Запустите позже" in (failed.error or "")


def test_queued_jobs_know_their_place() -> None:
    async def run() -> list[Any]:
        q = JobQueueManager(concurrency=1, cfg=_cfg(), probe=lambda: CALM)
        gate = asyncio.Event()

        def slow(cb: Any) -> dict[str, Any]:
            while not gate.is_set():
                time.sleep(0.005)
            return {}

        first = q.enqueue("rebuild_eh", "1", slow)
        second = q.enqueue("rebuild_pkg01", "2", lambda cb: {})
        third = q.enqueue("pascal_model", "3", lambda cb: {})
        await _wait(q, first.id, "running")
        places = [q.get_job(j.id) for j in (first, second, third)]
        gate.set()
        await _wait(q, third.id, "succeeded")
        return places

    first, second, third = asyncio.run(run())
    assert first.queue_position is None
    assert (second.queue_position, third.queue_position) == (1, 2)


def test_gpu_jobs_take_turns_with_the_local_model() -> None:
    async def run() -> str:
        q = JobQueueManager(concurrency=2, cfg=_cfg(), probe=lambda: CALM)
        gpu = q.gpu_gate()
        await gpu.acquire()  # the local model is answering
        job = q.enqueue("pascal_photo", "Фото", lambda cb: {}, resource="gpu")
        waiting = await _wait(q, job.id, "waiting_resources")
        gpu.release()
        await _wait(q, job.id, "succeeded")
        return waiting.step_message

    assert "видеокарту" in asyncio.run(run())
