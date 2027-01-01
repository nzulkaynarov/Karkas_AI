"""The ИИ-ГИП in the object's Telegram bot.

A chat bound to a person of the team asks by text, by voice, with a photo or a file, and is
answered there by the same entry that answers a page. Telegram and the model are replaced by
fakes: the first answers like the Bot API, the second records what it was asked.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.models import AiChatRequest, AiChatResponse, AiKeptEdit
from karkas_ai.services import attached, heard, telegram_bot
from karkas_ai.services.auth import Principal
from tests.test_notifications import FOREMAN, _object

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99"
    b"=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _Telegram:
    """The Bot API as the bot uses it: updates, files by id, messages sent."""

    def __init__(self) -> None:
        self.updates: list[dict[str, Any]] = []
        self.sent: list[dict[str, Any]] = []
        self.files: dict[str, bytes] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/file/bot123:secret/"):
            return httpx.Response(200, content=self.files[path.rsplit("/", 1)[1]])
        assert path.startswith("/bot123:secret/")
        method = path.rsplit("/", 1)[1]
        if method == "getUpdates":
            offset = int(request.url.params.get("offset", "0"))
            result = [u for u in self.updates if u["update_id"] >= offset]
            return httpx.Response(200, json={"ok": True, "result": result})
        if method == "getFile":
            name = request.url.params["file_id"]
            if name not in self.files:
                return httpx.Response(400, json={"ok": False})
            found = {"file_path": f"x/{name}", "file_size": len(self.files[name])}
            return httpx.Response(200, json={"ok": True, "result": found})
        if method == "sendMessage":
            self.sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {}})

    def say(self, chat: int, **message: Any) -> None:
        n = len(self.updates) + 1
        self.updates.append(
            {
                "update_id": 100 + n,
                "message": {"message_id": n, "chat": {"id": chat, "type": "private"}, **message},
            }
        )

    def texts(self, chat: int) -> list[str]:
        return [m["text"] for m in self.sent if m["chat_id"] == chat]


class _Ai:
    """Stands where the ИИ-ГИП does: keeps what it was asked and answers as told."""

    llm = object()

    def __init__(self) -> None:
        self.asked: list[tuple[AiChatRequest, Principal, attached.Attached | None, str]] = []
        self.forgotten: list[str] = []
        self.reply = AiChatResponse(
            reply="**Подходит.** На линии 2.05 автомат `C16`.\n\n- кабель 3×2,5",
            provider="gateway",
            model="",
            looked=["таблицу точек", "расчёт линий", "таблицу точек"],
        )

    async def chat(
        self,
        request: AiChatRequest,
        principal: Principal,
        files: attached.Attached | None = None,
        channel: str = "",
    ) -> AiChatResponse:
        self.asked.append((request, principal, files, channel))
        return self.reply

    def forget_talk(self, principal: Principal, session_id: str) -> None:
        self.forgotten.append(session_id)


@pytest.fixture
def bot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    cfg = _object(
        tmp_path,
        telegram_bot_token="123:secret",
        telegram_bot_name="karkas_object_bot",
        telegram_api="https://tg.test",
        portal_url="https://portal.test",
    )
    tg, ai = _Telegram(), _Ai()
    monkeypatch.setattr(telegram_bot, "ALBUM_WAIT_S", 0.01)
    for kept in (telegram_bot._talks, telegram_bot._albums, telegram_bot._locks):
        kept.clear()

    def turn() -> None:
        async def go() -> None:
            async with httpx.AsyncClient(transport=httpx.MockTransport(tg.handler)) as http:
                await telegram_bot.turn(cfg, http, ai)  # type: ignore[arg-type]
                while telegram_bot._jobs:
                    await asyncio.gather(*list(telegram_bot._jobs))

        asyncio.run(go())

    with TestClient(create_app(cfg)) as client:
        yield cfg, tg, ai, turn, client


def _bind(tg: _Telegram, turn: Any, client: TestClient, chat: int = 4242) -> None:
    link = client.post("/api/notifications/telegram/link", headers=FOREMAN).json()["link"]
    tg.say(chat, text=f"/start {link.rsplit('=', 1)[1]}")
    turn()
    assert tg.texts(chat)[-1].startswith("Готово")


def test_a_chat_nobody_bound_is_told_where_to_take_the_link(bot: Any) -> None:
    _, tg, ai, turn, _ = bot
    tg.say(7, text="Сколько розеток на кухне?")
    turn()
    assert tg.texts(7) == [telegram_bot.UNBOUND]
    assert ai.asked == []


def test_a_bound_chat_asks_by_text_and_is_answered_in_plain_lines(bot: Any) -> None:
    _, tg, ai, turn, client = bot
    _bind(tg, turn, client)
    ai.reply.returns = [AiKeptEdit(number=12, section="electrics", title="Электрика", by="ИИ")]
    tg.say(4242, text="Добавь розетку в детской")
    turn()
    request, person, files, channel = ai.asked[0]
    assert request.message == "Добавь розетку в детской" and request.session_id == "tg:4242"
    assert (person.name, person.role, channel, files) == (
        "Бахтиёр Каримов",
        "foreman",
        "telegram",
        None,
    )
    answer = tg.texts(4242)[-1]
    assert answer.startswith("Подходит. На линии 2.05 автомат C16.\n\n• кабель 3×2,5")
    assert "Черновик правки № 12 («Электрика») ждёт решения в портале: " in answer
    assert "https://portal.test/model?tab=files" in answer
    assert answer.endswith("Смотрел: таблицу точек, расчёт линий.")

    # the next question of the talk is told what was said before and what was kept
    tg.say(4242, text="А на какую линию?")
    turn()
    told = ai.asked[1][0].history
    assert [(m.role, m.content[:12], m.returns) for m in told] == [
        ("user", "Добавь розет", []),
        ("assistant", "**Подходит.*", [12]),
    ]

    # «/new» starts the talk anew
    tg.say(4242, text="/new")
    turn()
    assert ai.forgotten == ["tg:4242"] and "Начали заново" in tg.texts(4242)[-1]
    tg.say(4242, text="Что со сметой?")
    turn()
    assert ai.asked[2][0].history == []


def test_a_voice_message_is_written_down_shown_and_asked(
    bot: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, tg, ai, turn, client = bot
    _bind(tg, turn, client)
    heard_as: list[tuple[int, str]] = []

    async def write_down(cfg: Settings, gateway: Any, data: bytes, kind: str, **_: Any) -> str:
        heard_as.append((len(data), kind))
        return "Сколько розеток на кухне"

    monkeypatch.setattr(heard, "write_down", write_down)
    tg.files["voice-1"] = b"OggS-voice"
    tg.say(4242, voice={"file_id": "voice-1", "duration": 3})
    turn()
    assert heard_as == [(10, ".ogg")]
    assert tg.texts(4242)[-2] == "Услышал: «Сколько розеток на кухне»"
    assert ai.asked[0][0].message == "Сколько розеток на кухне"


def test_a_photo_goes_with_its_caption_or_with_the_question_of_its_kind(bot: Any) -> None:
    _, tg, ai, turn, client = bot
    _bind(tg, turn, client)
    tg.files["big"] = PNG
    tg.say(4242, photo=[{"file_id": "small"}, {"file_id": "big"}], caption="Подойдёт на 2.05?")
    turn()
    request, _, files, _ = ai.asked[0]
    assert request.message == "Подойдёт на 2.05?"
    assert files is not None and [name for name, _ in files.pictures] == ["фото_2.jpg"]
    assert files.pictures[0][1].startswith("data:image/")

    tg.say(4242, photo=[{"file_id": "big"}])
    turn()
    assert ai.asked[1][0].message == telegram_bot.ASK["photo"]


def test_photos_sent_together_are_one_question(bot: Any) -> None:
    _, tg, ai, turn, client = bot
    _bind(tg, turn, client)
    tg.files["a"], tg.files["b"] = PNG, PNG
    tg.say(4242, photo=[{"file_id": "a"}], media_group_id="g1", caption="Что это за датчики?")
    tg.say(4242, photo=[{"file_id": "b"}], media_group_id="g1")
    turn()
    assert len(ai.asked) == 1
    request, _, files, _ = ai.asked[0]
    assert request.message == "Что это за датчики?"
    assert files is not None and len(files.pictures) == 2


def test_what_cannot_be_read_is_said_and_nothing_is_asked(bot: Any) -> None:
    _, tg, ai, turn, client = bot
    _bind(tg, turn, client)
    tg.say(4242, video={"file_id": "v"})
    turn()
    assert tg.texts(4242)[-1].startswith("Видео пока не читаю")
    tg.say(4242, document={"file_id": "gone", "file_name": "паспорт.pdf"})
    turn()
    assert "«паспорт.pdf» не удалось получить из Telegram" in tg.texts(4242)[-1]
    tg.say(4242, sticker={"file_id": "s"})
    turn()
    assert tg.texts(4242)[-1] == "Пришлите вопрос текстом, голосом, с фото или файлом."
    assert ai.asked == []


def test_a_chat_of_several_people_is_never_answered(bot: Any) -> None:
    _, tg, ai, turn, client = bot
    _bind(tg, turn, client)
    tg.updates.append(
        {
            "update_id": 900,
            "message": {
                "message_id": 1,
                "chat": {"id": 4242, "type": "group"},
                "text": "Сколько стоит электрика?",
            },
        }
    )
    before = len(tg.sent)
    turn()
    assert ai.asked == [] and len(tg.sent) == before


def test_an_answer_goes_in_pieces_telegram_takes() -> None:
    text = "\n\n".join(f"Абзац {n}: " + "слово " * 120 for n in range(12))
    parts = telegram_bot._parts(text)
    assert len(parts) > 1 and all(len(p) <= telegram_bot.MESSAGE_CHARS for p in parts)
    assert "".join(parts).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(
        " ", ""
    )
    assert all(p.startswith("Абзац") for p in parts)
    assert telegram_bot.plain("## Итог\n**Не подходит**: нужен `C16`\n* раз\n- два") == (
        "Итог\nНе подходит: нужен C16\n• раз\n• два"
    )
