"""Speech written down by the fast model: what it is asked, and when nothing was heard."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from karkas_ai.config import Settings
from karkas_ai.services import ai_assistant, attached, base_plan, heard, llm_trace
from karkas_ai.services.auth import Principal
from karkas_ai.services.llm_gateway import LlmResult, Route


class _Ears:
    """A gateway that answers each ask with the next of `says` and keeps what it was asked."""

    def __init__(self, *says: str) -> None:
        self.says, self.asked = list(says), []

    async def complete(self, kind: str, messages: list[dict[str, Any]], **more: Any) -> LlmResult:
        self.asked.append((kind, messages, more))
        route = Route("fast", "fast", "fast", "", None, via_gateway=True, local=False)
        return LlmResult(text=self.says.pop(0), route=route, latency_ms=1)


def _hear(tmp_path: Path, ears: _Ears, kind: str = ".webm", data: bytes = b"speech") -> str:
    cfg = Settings(repo_root=tmp_path)
    return asyncio.run(heard.write_down(cfg, ears, data, kind, user="Электрик"))  # type: ignore[arg-type]


def _rooms(tmp_path: Path, *names: str) -> None:
    plan = tmp_path / base_plan.PLAN
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text(json.dumps({"rooms": [{"name": n} for n in names]}), encoding="utf-8")


def test_the_model_is_told_the_rooms_and_hears_the_recording_as_it_was_made(tmp_path: Path) -> None:
    _rooms(tmp_path, "Детская", "Кухня")
    ears = _Ears("«Добавь розетку в детской, высота 300»")
    assert _hear(tmp_path, ears, ".m4a") == "Добавь розетку в детской, высота 300"
    ((kind, (rule, ask), more),) = ears.asked
    assert kind == "fast" and more["task"] == "assistant-heard" and more["user"] == "Электрик"
    assert "детская, кухня, розетка" in rule["content"]
    assert ask["content"][1] == {
        "type": "input_audio",
        "input_audio": {"data": "c3BlZWNo", "format": "mp4"},
    }


def test_an_answer_that_repeats_the_hint_is_asked_again_and_silence_is_said(tmp_path: Path) -> None:
    _rooms(tmp_path, "Детская", "Кухня", "Зал", "Спальня", "Ванная", "Холл")
    echo = heard.words(tmp_path)
    ears = _Ears(echo, "Сколько кабеля на дом?")
    assert _hear(tmp_path, ears) == "Сколько кабеля на дом?"
    assert "могут встретиться" not in ears.asked[1][1][0]["content"]  # the second ask is bare
    for says in ((echo, echo), ("<noise>", "0"), ("", "")):
        with pytest.raises(heard.HeardError, match="не слышно речи"):
            _hear(tmp_path, _Ears(*says))
    for kind, data, why in ((".amr", b"x", "не читается"), (".ogg", b"", "пустая")):
        with pytest.raises(heard.HeardError, match=why):
            _hear(tmp_path, _Ears("x"), kind, data)


def test_a_talk_keeps_what_was_attached_and_the_trace_keeps_no_bytes(tmp_path: Path) -> None:
    service = ai_assistant.AiAssistantService.__new__(ai_assistant.AiAssistantService)
    import threading

    service._lock, service._talks = threading.Lock(), {}
    who = Principal(name="Электрик", role="foreman")
    photo = attached.Attached(
        pictures=[("шильдик.jpg", "data:image/jpeg;base64,AAAA")], notes=["n"]
    )
    assert service._in_talk(who, None, photo) is photo  # no talk: only this question's files
    assert service._in_talk(who, "t1", None) is None
    first = service._in_talk(who, "t1", photo)
    assert first is not None and [n for n, _ in first.pictures] == ["шильдик.jpg"]
    # the next question of the same talk still sees the photo; another talk does not
    again = service._in_talk(who, "t1", None)
    assert again is not None and [n for n, _ in again.pictures] == ["шильдик.jpg"]
    assert again.notes == [] and service._in_talk(who, "t2", None) is None
    more = attached.Attached(texts={f"{n}.csv": "a" for n in range(6)})
    full = service._in_talk(who, "t1", more)
    assert full is not None and len(full.texts) == 6 and full.pictures == []  # the latest six
    # the trace names a picture, a recording and a document by size
    big = "data:image/jpeg;base64," + "A" * 40_000
    message = {
        "role": "user",
        "content": [
            {"type": "text", "text": "Подойдёт?"},
            {"type": "image_url", "image_url": {"url": big}},
            {"type": "input_audio", "input_audio": {"data": "A" * 40_000, "format": "webm"}},
            {"type": "file", "file": {"file_data": big}},
        ],
    }
    light = llm_trace._light(message)["content"]
    assert light[0] == {"type": "text", "text": "Подойдёт?"}
    assert [part["text"] for part in light[1:]] == [
        "[image_url: 29 КБ]",
        "[input_audio: 29 КБ]",
        "[file: 29 КБ]",
    ]
    assert "A" * 100 not in json.dumps(light)
