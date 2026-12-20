"""Traces of ИИ-ГИП model calls in the portal's own Langfuse project.

The host runs Langfuse 2.x, whose public ingestion API (``/api/public/ingestion``) takes
traces and generations directly; the Python SDK of the current major speaks OpenTelemetry,
which that server does not accept. One trace per model call: who asked, what for (task),
the kind of instruction, the model, input, output, tokens and any error. Sending never
blocks or breaks the call: it runs in the background and failures are only logged.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from karkas_ai.config import Settings

logger = logging.getLogger(__name__)
_pending: set[asyncio.Task[None]] = set()


def enabled(cfg: Settings) -> bool:
    return bool(cfg.langfuse_public_key and cfg.langfuse_secret_key)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def build_batch(
    *,
    trace_id: str,
    name: str,
    user: str | None,
    session_id: str | None,
    tags: list[str],
    model: str,
    model_class: str,
    messages: list[dict[str, str]],
    output: str,
    usage: dict[str, int],
    started: float,
    ended: float,
    error: str | None,
    metadata: dict[str, Any],
) -> list[dict[str, Any]]:
    """Ingestion events for one call: a trace and its one generation."""
    meta = {"model_class": model_class, **metadata}
    gen: dict[str, Any] = {
        "id": uuid.uuid4().hex,
        "traceId": trace_id,
        "name": name,
        "model": model,
        "startTime": _iso(started),
        "endTime": _iso(ended),
        "input": messages,
        "output": output,
        "metadata": meta,
        "level": "ERROR" if error else "DEFAULT",
    }
    if error:
        gen["statusMessage"] = error
    if usage:
        gen["usage"] = {
            "input": usage.get("input", 0),
            "output": usage.get("output", 0),
            "unit": "TOKENS",
        }
    return [
        {
            "id": uuid.uuid4().hex,
            "timestamp": _iso(started),
            "type": "trace-create",
            "body": {
                "id": trace_id,
                "name": name,
                "userId": user or "anonymous",
                "sessionId": session_id or "karkas-desk",
                "tags": tags,
                "input": messages[-1]["content"] if messages else "",
                "output": output or error or "",
                "metadata": meta,
            },
        },
        {
            "id": uuid.uuid4().hex,
            "timestamp": _iso(ended),
            "type": "generation-create",
            "body": gen,
        },
    ]


async def send(cfg: Settings, batch: list[dict[str, Any]]) -> None:
    assert cfg.langfuse_public_key and cfg.langfuse_secret_key
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                f"{cfg.langfuse_host.rstrip('/')}/api/public/ingestion",
                json={"batch": batch},
                auth=(cfg.langfuse_public_key, cfg.langfuse_secret_key),
            )
        if resp.status_code >= 300:
            logger.warning("Langfuse ingestion answered %s", resp.status_code)
    except httpx.HTTPError as exc:
        logger.warning("Langfuse ingestion failed: %s", type(exc).__name__)


def schedule(cfg: Settings, **event: Any) -> None:
    """Send the trace of one call in the background; no-op without Langfuse keys."""
    if not enabled(cfg):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(send(cfg, build_batch(**event)))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


def schedule_score(
    cfg: Settings, *, trace_id: str, name: str, value: float, comment: str = ""
) -> None:
    """Attach a human decision to a call's trace (e.g. approved 1 / returned 0)."""
    if not enabled(cfg):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    now = _iso(datetime.now(UTC).timestamp())
    event = {
        "id": uuid.uuid4().hex,
        "timestamp": now,
        "type": "score-create",
        "body": {
            "id": uuid.uuid4().hex,
            "traceId": trace_id,
            "name": name,
            "value": value,
            "comment": comment,
        },
    }
    task = loop.create_task(send(cfg, [event]))
    _pending.add(task)
    task.add_done_callback(_pending.discard)
