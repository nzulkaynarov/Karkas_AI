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
    messages: list[dict[str, Any]],
    output: str,
    usage: dict[str, int],
    started: float,
    ended: float,
    error: str | None,
    metadata: dict[str, Any],
    step: bool = False,
) -> list[dict[str, Any]]:
    """Ingestion events for one call: a trace and its one generation.

    A `step` is one call of a piece of work that makes several: its generation joins the
    trace the work opened (`schedule_work`), and the trace itself is left as it is.
    """
    meta = {"model_class": model_class, **metadata}
    messages = [_light(m) for m in messages]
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
    generation = {
        "id": uuid.uuid4().hex,
        "timestamp": _iso(ended),
        "type": "generation-create",
        "body": gen,
    }
    if step:
        return [generation]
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
        generation,
    ]


def _light(message: dict[str, Any]) -> dict[str, Any]:
    """A message as the trace keeps it: a picture, a recording or a document a person
    attached is named by its size, its bytes are not written anywhere."""
    content = message.get("content")
    if not isinstance(content, list):
        return message
    parts: list[Any] = []
    for part in content:
        kind = part.get("type") if isinstance(part, dict) else None
        held = {
            "image_url": lambda p: (p.get("image_url") or {}).get("url"),
            "input_audio": lambda p: (p.get("input_audio") or {}).get("data"),
            "file": lambda p: (p.get("file") or {}).get("file_data"),
        }.get(str(kind))
        data = held(part) if held else None
        if isinstance(data, str) and len(data) > 2000:
            parts.append({"type": "text", "text": f"[{kind}: {len(data) * 3 // 4 // 1024} КБ]"})
        else:
            parts.append(part)
    return {**message, "content": parts}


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


def _later(cfg: Settings, batch: list[dict[str, Any]]) -> None:
    if not enabled(cfg):
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(send(cfg, batch))
    _pending.add(task)
    task.add_done_callback(_pending.discard)


def schedule_work(
    cfg: Settings,
    *,
    trace_id: str,
    name: str,
    user: str | None,
    session_id: str | None,
    tags: list[str],
    asked: str,
    output: str,
    started: float,
    metadata: dict[str, Any],
) -> None:
    """The trace of a piece of work made of several calls and tools: what was asked and
    what was answered in the end. Sent again with the answer, it completes the same trace."""
    _later(
        cfg,
        [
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
                    "input": asked,
                    "output": output,
                    "metadata": metadata,
                },
            }
        ],
    )


def schedule_tool(
    cfg: Settings,
    *,
    trace_id: str,
    name: str,
    asked: dict[str, Any],
    output: str,
    started: float,
    ended: float,
) -> None:
    """One tool the ИИ-ГИП used inside a piece of work: a span of that work's trace."""
    _later(
        cfg,
        [
            {
                "id": uuid.uuid4().hex,
                "timestamp": _iso(ended),
                "type": "span-create",
                "body": {
                    "id": uuid.uuid4().hex,
                    "traceId": trace_id,
                    "name": f"tool:{name}",
                    "startTime": _iso(started),
                    "endTime": _iso(ended),
                    "input": asked,
                    "output": output[:4000],
                },
            }
        ],
    )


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
