"""The one way the portal calls language models: the shared host gateway, by kind of work.

Owner's rule (2026-12-21): a local model only for reference lookups; everything else the
ИИ-ГИП does goes to external frontier models. Every instruction therefore names its kind:

- ``reference`` — find a size, a sheet, a version, a line of a schedule (local model);
- ``work`` — proposals, checks, summaries, answers, drafts (external);
- ``heavy`` — what a change touches across disciplines, price comparison with a verdict;
- ``fast`` — mass, simple extraction: sort photos by room, pull fields from a letter.

Which gateway model serves a kind is a setting, not code. There is no silent fallback to
the local model for work, heavy or fast instructions: without the gateway they fail with
:class:`LlmUnavailable` and the caller says so. Calls are capped in flight (external lane at
the gateway key's limit, local lane shares the GPU gate with Blender renders) and each one
is traced in the portal's own Langfuse project.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from karkas_ai.config import Settings
from karkas_ai.services import llm_trace

ModelClass = Literal["reference", "work", "heavy", "fast"]
MODEL_CLASSES: tuple[ModelClass, ...] = ("reference", "work", "heavy", "fast")
_THINK = re.compile(r"<think>.*?</think>", flags=re.DOTALL)


#: what LiteLLM raises when a key is refused, by the gateway or by the model's provider
_REFUSED = ("AuthenticationError", "PermissionDeniedError")


class LlmUnavailable(RuntimeError):
    """The kind of instruction cannot run now; the message says why, for people."""


@dataclass(frozen=True)
class Route:
    model_class: ModelClass
    name: str  # gateway model name, or the local model when there is no gateway
    model: str  # what litellm is called with
    api_base: str
    api_key: str | None
    via_gateway: bool
    local: bool


@dataclass
class LlmResult:
    text: str
    route: Route
    latency_ms: int
    usage: dict[str, int] = field(default_factory=dict)
    trace_id: str = ""
    #: The model ran into the token limit: the text stops halfway.
    cut_off: bool = False
    #: The tools the model asks to run before it answers: id, name, arguments (JSON text).
    tool_calls: list[dict[str, str]] = field(default_factory=list)


def gateway_model(cfg: Settings, model_class: ModelClass) -> str:
    return {
        "reference": cfg.llm_model_reference,
        "work": cfg.llm_model_work,
        "heavy": cfg.llm_model_heavy,
        "fast": cfg.llm_model_fast,
    }[model_class]


def resolve_route(cfg: Settings, model_class: ModelClass) -> Route:
    """Where an instruction of this kind goes; raises LlmUnavailable when it cannot go anywhere."""
    if cfg.litellm_api_key:
        name = gateway_model(cfg, model_class)
        return Route(
            model_class=model_class,
            name=name,
            model=f"litellm_proxy/{name}",
            api_base=cfg.litellm_base_url.rstrip("/"),
            api_key=cfg.litellm_api_key,
            via_gateway=True,
            local=model_class == "reference",
        )
    if model_class == "reference":
        return Route(
            model_class=model_class,
            name=cfg.default_llm_model,
            model=cfg.default_llm_model,
            api_base=cfg.ollama_base_url,
            api_key=None,
            via_gateway=False,
            local=True,
        )
    raise LlmUnavailable(
        "ИИ-ГИП не подключён к шлюзу моделей сервера: нет ключа шлюза. "
        "Справка по документам работает, остальные поручения ждут подключения."
    )


class LlmGateway:
    """Calls models by kind of instruction with in-flight limits and Langfuse tracing."""

    def __init__(
        self, cfg: Settings, gpu_gate: Callable[[], asyncio.Semaphore] | None = None
    ) -> None:
        self._cfg = cfg
        self._gpu_gate = gpu_gate
        self._loop: asyncio.AbstractEventLoop | None = None
        self._external: asyncio.Semaphore | None = None
        self._local: asyncio.Semaphore | None = None
        self.in_flight = 0
        self.waiting = 0

    def _lanes(self) -> tuple[asyncio.Semaphore, asyncio.Semaphore]:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._external = asyncio.Semaphore(self._cfg.llm_external_parallel)
            self._local = asyncio.Semaphore(self._cfg.llm_local_parallel)
            self._loop = loop
        assert self._external is not None and self._local is not None
        return self._external, self._local

    @property
    def gateway_ready(self) -> bool:
        return bool(self._cfg.litellm_api_key)

    def model_classes(self) -> dict[str, str]:
        if not self.gateway_ready:
            return {"reference": self._cfg.default_llm_model}
        return {c: gateway_model(self._cfg, c) for c in MODEL_CLASSES}

    async def complete(
        self,
        model_class: ModelClass,
        messages: list[dict[str, Any]],
        *,
        task: str,
        user: str | None = None,
        session_id: str | None = None,
        max_tokens: int = 600,
        timeout_s: int | None = None,
        temperature: float = 0.2,
        metadata: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
        trace_id: str | None = None,
    ) -> LlmResult:
        """One model answer for one instruction; raises LlmUnavailable or the model's error.

        With `tools` the model may ask to run some of them instead of answering
        (`LlmResult.tool_calls`). A `trace_id` makes the call a step of the work that opened
        that trace (`llm_trace.schedule_work`).
        """
        import litellm

        route = resolve_route(self._cfg, model_class)
        external, local = self._lanes()
        lane = local if route.local else external
        tags = ["client:karkas-desk", f"feature:{task}", f"class:{model_class}"]
        kwargs: dict[str, Any] = {
            "model": route.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout": timeout_s or self._cfg.llm_timeout_s,
            "num_retries": 0,
            "api_base": route.api_base,
        }
        if route.api_key:
            kwargs["api_key"] = route.api_key
        if tools:
            kwargs["tools"] = tools
        if route.via_gateway:
            # Attribution for the gateway's own log; the portal's trace is written below.
            kwargs["extra_body"] = {
                "metadata": {
                    "tags": tags,
                    "user_id": user or "anonymous",
                    "session_id": session_id or "karkas-desk",
                }
            }

        step = trace_id is not None
        trace_id = trace_id or uuid.uuid4().hex
        self.waiting += 1
        try:
            await lane.acquire()
        finally:
            self.waiting -= 1
        gpu = self._gpu_gate() if (route.local and self._gpu_gate) else None
        try:
            if gpu is not None:
                await gpu.acquire()
            self.in_flight += 1
            started = time.time()
            error: str | None = None
            text = ""
            cut_off = False
            usage: dict[str, int] = {}
            calls: list[dict[str, str]] = []
            try:
                resp = await litellm.acompletion(**kwargs)
                text = _THINK.sub("", resp.choices[0].message.content or "").strip()
                calls = [
                    {
                        "id": str(c.id),
                        "name": str(c.function.name),
                        "arguments": str(c.function.arguments or "{}"),
                    }
                    for c in (getattr(resp.choices[0].message, "tool_calls", None) or [])
                ]
                cut_off = getattr(resp.choices[0], "finish_reason", None) == "length"
                u = getattr(resp, "usage", None)
                if u is not None:
                    usage = {
                        "input": int(getattr(u, "prompt_tokens", 0) or 0),
                        "output": int(getattr(u, "completion_tokens", 0) or 0),
                    }
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"[:500]
                if type(exc).__name__ in _REFUSED:
                    # a key the gateway or the model's provider no longer takes: asking again
                    # changes nothing, so the person is told whose step it is
                    raise LlmUnavailable(
                        "Шлюз моделей отказал в доступе к этой модели: ключ недействителен. "
                        "Повтор не поможет: ключ обновляет тот, кто ведёт сервер моделей."
                    ) from exc
                raise
            finally:
                ended = time.time()
                self.in_flight -= 1
                llm_trace.schedule(
                    self._cfg,
                    trace_id=trace_id,
                    name=task,
                    user=user,
                    session_id=session_id,
                    tags=tags,
                    model=route.name,
                    model_class=model_class,
                    messages=messages,
                    output=text or (json.dumps(calls, ensure_ascii=False) if calls else ""),
                    step=step,
                    usage=usage,
                    started=started,
                    ended=ended,
                    error=error,
                    metadata=metadata or {},
                )
        finally:
            if gpu is not None:
                gpu.release()
            lane.release()
        return LlmResult(
            text=text,
            route=route,
            latency_ms=int((ended - started) * 1000),
            usage=usage,
            trace_id=trace_id,
            cut_off=cut_off,
            tool_calls=calls,
        )


_installed: LlmGateway | None = None


def install(gateway: LlmGateway) -> None:
    """Make this the process's gateway (the app does it once, with the job queue's GPU gate)."""
    global _installed
    _installed = gateway


def get_gateway(cfg: Settings) -> LlmGateway:
    """The installed gateway, or a plain one for scripts and tests."""
    if _installed is not None and _installed._cfg is cfg:
        return _installed
    return LlmGateway(cfg)
