"""ИИ-ГИП model calls: the kind of work picks the gateway model, limits hold, calls are traced."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from karkas_ai.config import Settings
from karkas_ai.services import llm_gateway, llm_trace
from karkas_ai.services.llm_gateway import LlmGateway, LlmUnavailable, resolve_route


def _cfg(**kw: Any) -> Settings:
    base: dict[str, Any] = {
        "LITELLM_API_KEY": "sk-test",
        "LANGFUSE_PUBLIC_KEY": None,
        "LANGFUSE_SECRET_KEY": None,
        "KARKAS_LLM_EXTERNAL_PARALLEL": 2,
        "KARKAS_LLM_LOCAL_PARALLEL": 1,
    }
    base.update(kw)
    return Settings(_env_file=None, **base)  # type: ignore[call-arg]


def test_kind_of_work_picks_the_gateway_model() -> None:
    cfg = _cfg()
    routes = {c: resolve_route(cfg, c) for c in llm_gateway.MODEL_CLASSES}
    assert routes["work"].model == "litellm_proxy/luna-smart"
    assert routes["heavy"].name == "luna-pro"
    assert routes["fast"].name == "luna-fast"
    assert routes["reference"].name == "luna-local" and routes["reference"].local
    assert not routes["work"].local
    assert all(r.via_gateway and r.api_key == "sk-test" for r in routes.values())


def test_no_silent_fallback_to_the_local_model() -> None:
    cfg = _cfg(LITELLM_API_KEY=None)
    with pytest.raises(LlmUnavailable, match="шлюз"):
        resolve_route(cfg, "work")
    ref = resolve_route(cfg, "reference")
    assert ref.local and not ref.via_gateway and ref.model == cfg.default_llm_model


def test_model_per_kind_is_a_setting() -> None:
    cfg = _cfg(KARKAS_LLM_MODEL_WORK="dialog-model")
    assert resolve_route(cfg, "work").name == "dialog-model"


def _fake_completion(peak: dict[str, int], delay: float = 0.02) -> Any:
    state = {"now": 0}

    async def acompletion(**kwargs: Any) -> Any:
        state["now"] += 1
        peak["max"] = max(peak.get("max", 0), state["now"])
        peak.setdefault("models", []).append(kwargs["model"])
        peak.setdefault("bodies", []).append(kwargs.get("extra_body"))
        await asyncio.sleep(delay)
        state["now"] -= 1
        msg = SimpleNamespace(content="<think>x</think>Ответ")
        usage = SimpleNamespace(prompt_tokens=10, completion_tokens=3)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=usage)

    return acompletion


def test_external_requests_in_flight_never_exceed_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import litellm

    peak: dict[str, Any] = {}
    monkeypatch.setattr(litellm, "acompletion", _fake_completion(peak))
    gw = LlmGateway(_cfg())

    async def run() -> list[Any]:
        msgs = [{"role": "user", "content": "q"}]
        return await asyncio.gather(*(gw.complete("work", msgs, task="t") for _ in range(6)))

    results = asyncio.run(run())
    assert peak["max"] == 2
    assert all(r.text == "Ответ" and r.usage == {"input": 10, "output": 3} for r in results)
    tags = peak["bodies"][0]["metadata"]["tags"]
    assert "client:karkas-desk" in tags and "class:work" in tags
    assert gw.in_flight == 0 and gw.waiting == 0


def test_local_model_shares_the_gpu_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    peak: dict[str, Any] = {}
    monkeypatch.setattr(litellm, "acompletion", _fake_completion(peak, delay=0.01))

    async def run() -> bool:
        gpu = asyncio.Semaphore(1)
        gw = LlmGateway(_cfg(), gpu_gate=lambda: gpu)
        await gpu.acquire()  # a render holds the card
        task = asyncio.create_task(
            gw.complete("reference", [{"role": "user", "content": "q"}], task="t")
        )
        await asyncio.sleep(0.05)
        blocked = not task.done()
        gpu.release()
        await task
        return blocked

    assert asyncio.run(run()) is True


def test_trace_batch_has_the_trace_and_the_generation() -> None:
    batch = llm_trace.build_batch(
        trace_id="t1",
        name="assistant-chat",
        user="Рустам",
        session_id="s1",
        tags=["client:karkas-desk"],
        model="luna-smart",
        model_class="work",
        messages=[{"role": "user", "content": "Какая высота подоконника?"}],
        output="900 мм",
        usage={"input": 12, "output": 4},
        started=1_700_000_000.0,
        ended=1_700_000_001.5,
        error=None,
        metadata={"object": "KRK-001"},
    )
    kinds = [e["type"] for e in batch]
    assert kinds == ["trace-create", "generation-create"]
    trace, gen = batch[0]["body"], batch[1]["body"]
    assert trace["id"] == gen["traceId"] == "t1"
    assert trace["userId"] == "Рустам" and trace["metadata"]["model_class"] == "work"
    assert gen["model"] == "luna-smart" and gen["usage"]["output"] == 4
    assert gen["endTime"].endswith("Z")


def test_calls_are_traced_only_with_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    import litellm

    sent: list[Any] = []

    async def fake_send(cfg: Settings, batch: list[Any]) -> None:
        sent.append(batch)

    monkeypatch.setattr(litellm, "acompletion", _fake_completion({}))
    monkeypatch.setattr(llm_trace, "send", fake_send)

    async def run(cfg: Settings) -> None:
        await LlmGateway(cfg).complete("fast", [{"role": "user", "content": "q"}], task="t")
        await asyncio.sleep(0.01)

    asyncio.run(run(_cfg()))
    assert sent == []
    asyncio.run(run(_cfg(LANGFUSE_PUBLIC_KEY="pk", LANGFUSE_SECRET_KEY="sk")))
    assert len(sent) == 1 and sent[0][1]["body"]["model"] == "luna-fast"


def test_a_refused_key_is_said_plainly_and_nobody_is_told_to_ask_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import litellm

    class AuthenticationError(Exception):
        """Named as LiteLLM names the refusal of a key."""

    async def refused(**_: Any) -> Any:
        raise AuthenticationError("invalid x-api-key")

    monkeypatch.setattr(litellm, "acompletion", refused)
    gw = LlmGateway(_cfg())
    with pytest.raises(LlmUnavailable, match="ключ недействителен") as caught:
        asyncio.run(gw.complete("work", [{"role": "user", "content": "q"}], task="t"))
    assert "Повтор не поможет" in str(caught.value)
    assert gw.in_flight == 0 and gw.waiting == 0

    async def broke(**_: Any) -> Any:
        raise TimeoutError("slow")

    monkeypatch.setattr(litellm, "acompletion", broke)
    with pytest.raises(TimeoutError):  # any other failure stays what it is
        asyncio.run(gw.complete("work", [{"role": "user", "content": "q"}], task="t"))
