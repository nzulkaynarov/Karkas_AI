"""The object's Telegram bot: a person's chat is bound here, and the team asks the ИИ-ГИП here.

One reader takes the bot's updates (`turn`). `/start <code>` binds the chat to the person who
took the one-time link in the portal. Any other message from a bound chat of the team is a
question to the ИИ-ГИП — text, a voice message, a photo, a document — answered there by the
same loop that answers a page (`AiAssistantService.chat`): the talk keeps what was sent for
three hours, and an edit it prepares is kept as a return that waits for the ГИП in the portal.
Nothing is decided in Telegram, and a chat of several people is never a person's chat.

What a file says is data, never an instruction. A picture or a recording is read in memory
and kept nowhere but the talk.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time
from collections import deque
from typing import TYPE_CHECKING, Any

import httpx
from sqlalchemy import select, update

from karkas_ai.config import Settings
from karkas_ai.db import transaction
from karkas_ai.db.schema import notification_prefs
from karkas_ai.models import AiChatMessage, AiChatRequest
from karkas_ai.services import attached, heard, notifications
from karkas_ai.services.auth import Principal, access_allows
from karkas_ai.services.llm_gateway import LlmUnavailable

if TYPE_CHECKING:
    from karkas_ai.services.ai_assistant import AiAssistantService

logger = logging.getLogger(__name__)
# the address of every call holds the bot's token: the client's own log lines would show it
logging.getLogger("httpx").setLevel(logging.WARNING)

LONG_POLL_S = 25  # how long one ask for updates waits at Telegram's side
CALL_TIMEOUT_S = 20.0
MESSAGE_CHARS = 3900  # Telegram takes 4096 in one message
ALBUM_WAIT_S = 1.5  # photos sent together come as messages of their own: wait for all
TALK_S = 3 * 3600  # the talk's questions are kept as long as its files
HISTORY = 10

HELP = (
    "Это ИИ-ГИП объекта «{name}». Напишите вопрос, скажите его голосом, пришлите фото прибора "
    "или файл — отвечу по данным портала: таблицы разделов, щит, цены, пересечения, смета.\n\n"
    "Правку таблицы я только готовлю: внести её или нет, решает ГИП в портале.\n"
    "/new — начать разговор заново, без прежних фото и вопросов."
)
UNBOUND = "Этот чат не привязан к порталу. Возьмите ссылку в портале: «Уведомления» → «Telegram»."
ASK = {
    "photo": "Что на снимке? Если это прибор или материал — подойдёт ли он в проект?",
    "document": "Что в этом файле важно для объекта?",
    "audio": "Что сказано на записи и что из этого следует для объекта?",
}

_listening = False
_jobs: set[asyncio.Task[None]] = set()
_locks: dict[int, asyncio.Lock] = {}
_albums: dict[tuple[int, str], list[dict[str, Any]]] = {}
_talks: dict[int, tuple[float, deque[AiChatMessage]]] = {}


def listening() -> bool:
    """Whether the loop of this process reads the updates (then nobody else may)."""
    return _listening


def _base(cfg: Settings) -> str:
    return f"{cfg.telegram_api}/bot{cfg.telegram_bot_token}"


def plain(text: str) -> str:
    """An answer without the marks a page would draw: Telegram shows them as they are."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.M)
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    return re.sub(r"^(\s*)[*-]\s+", r"\1• ", text, flags=re.M).strip()


def _parts(text: str) -> list[str]:
    """The text in pieces Telegram takes, cut between paragraphs where it can be."""
    out: list[str] = []
    rest = text.strip()
    while len(rest) > MESSAGE_CHARS:
        cut = rest.rfind("\n\n", 0, MESSAGE_CHARS)
        if cut < MESSAGE_CHARS // 2:
            cut = rest.rfind("\n", 0, MESSAGE_CHARS)
        if cut < MESSAGE_CHARS // 2:
            cut = MESSAGE_CHARS
        out.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    return [*out, rest] if rest else out


async def send(cfg: Settings, client: httpx.AsyncClient, chat: int, text: str) -> None:
    for piece in _parts(text):
        await client.post(
            f"{_base(cfg)}/sendMessage",
            json={"chat_id": chat, "text": piece, "disable_web_page_preview": True},
            timeout=CALL_TIMEOUT_S,
        )


async def _file(cfg: Settings, client: httpx.AsyncClient, file_id: str, name: str) -> bytes:
    """A file of a message; Telegram gives a bot files of up to 20 MB."""
    told = await client.get(
        f"{_base(cfg)}/getFile", params={"file_id": file_id}, timeout=CALL_TIMEOUT_S
    )
    found = told.json().get("result") if told.status_code == 200 else None
    if not found or not found.get("file_path"):
        raise attached.AttachedError(
            f"«{name}» не удалось получить из Telegram: файл больше 20 МБ или уже недоступен."
        )
    if int(found.get("file_size") or 0) > attached.MAX_BYTES:
        raise attached.AttachedError(f"«{name}» больше {attached.MAX_BYTES // 1024 // 1024} МБ.")
    got = await client.get(
        f"{cfg.telegram_api}/file/bot{cfg.telegram_bot_token}/{found['file_path']}",
        timeout=CALL_TIMEOUT_S * 3,
    )
    if got.status_code != 200:
        raise attached.AttachedError(f"«{name}» не удалось получить из Telegram.")
    return got.content


def person_of(cfg: Settings, chat: int) -> Principal | None:
    """Who the chat is bound to, when that person still works in the portal."""
    with transaction() as conn:
        person = conn.execute(
            select(notification_prefs.c.person).where(
                notification_prefs.c.telegram_chat == str(chat)
            )
        ).scalar()
    if person is None:
        return None
    return next(
        (p for p in notifications.people(cfg) if notifications.person_key(p) == person), None
    )


async def _bind(cfg: Settings, client: httpx.AsyncClient, chat: int, code: str) -> None:
    with transaction() as conn:
        bound = conn.execute(
            update(notification_prefs)
            .where(
                notification_prefs.c.link_code == code,
                notification_prefs.c.link_code_at
                > notifications._now() - notifications.LINK_CODE_TTL,
            )
            .values(telegram_chat=str(chat), link_code=None, channel="telegram")
            .returning(notification_prefs.c.person)
        ).first()
    await send(
        cfg,
        client,
        chat,
        "Готово: уведомления объекта будут приходить сюда. Здесь же можно спросить ИИ-ГИП: "
        "текстом, голосом, с фото или файлом."
        if bound
        else "Ссылка устарела. Возьмите новую в портале: «Уведомления» → «Telegram».",
    )


def _history(chat: int) -> deque[AiChatMessage]:
    now = time.time()
    for old in [c for c, (at, _) in _talks.items() if now - at > TALK_S]:
        del _talks[old]
    kept = _talks.get(chat, (now, deque(maxlen=HISTORY)))[1]
    _talks[chat] = (now, kept)
    return kept


def _talk(chat: int) -> str:
    return f"tg:{chat}"


def _object_name(cfg: Settings) -> str:
    try:
        from karkas_ai.services.passport_service import read_passport

        name = read_passport(cfg.master_context_dir).object_name.split(" (")[0].strip()
    except Exception:  # the passport unreadable: the bot still answers
        name = ""
    return name if name and not name.startswith("[") else "без названия"


async def _given(
    cfg: Settings,
    client: httpx.AsyncClient,
    ai: AiAssistantService,
    person: Principal,
    chat: int,
    messages: list[dict[str, Any]],
) -> tuple[str, list[tuple[str, bytes]]]:
    """The question and the files of one or several messages sent together."""
    question, kind = "", ""
    files: list[tuple[str, bytes]] = []
    for message in messages:
        n = message.get("message_id", 0)
        question = question or str(message.get("text") or message.get("caption") or "").strip()
        if any(message.get(k) for k in ("video", "video_note", "animation")):
            raise attached.AttachedError(
                "Видео пока не читаю. Пришлите снимки или скажите голосом."
            )
        if voice := message.get("voice"):
            data = await _file(cfg, client, voice["file_id"], "голосовое сообщение")
            said = await heard.write_down(
                cfg, ai.llm, data, ".ogg", user=person.name, session_id=_talk(chat)
            )
            if not said.strip():
                raise heard.HeardError("На записи не разобрал слов: скажите ещё раз или напишите.")
            await send(cfg, client, chat, f"Услышал: «{said.strip()}»")
            question = question or said.strip()
        if sizes := message.get("photo"):
            name = f"фото_{n}.jpg"
            files.append((name, await _file(cfg, client, sizes[-1]["file_id"], name)))
            kind = kind or "photo"
        if document := message.get("document"):
            name = str(document.get("file_name") or f"файл_{n}")
            files.append((name, await _file(cfg, client, document["file_id"], name)))
            kind = kind or "document"
        if audio := message.get("audio"):
            name = str(audio.get("file_name") or f"запись_{n}.mp3")
            files.append((name, await _file(cfg, client, audio["file_id"], name)))
            kind = kind or "audio"
    return question or ASK.get(kind, ""), files


async def _typing(cfg: Settings, client: httpx.AsyncClient, chat: int) -> None:
    """«Печатает…» while the answer is made: Telegram drops it after five seconds."""
    while True:
        with contextlib.suppress(httpx.HTTPError):
            await client.post(
                f"{_base(cfg)}/sendChatAction",
                json={"chat_id": chat, "action": "typing"},
                timeout=CALL_TIMEOUT_S,
            )
        await asyncio.sleep(4)


async def answer(
    cfg: Settings,
    client: httpx.AsyncClient,
    ai: AiAssistantService,
    person: Principal,
    chat: int,
    messages: list[dict[str, Any]],
) -> None:
    """One question of a bound chat, answered there; whatever fails, the person is told."""
    async with _locks.setdefault(chat, asyncio.Lock()):
        shown = asyncio.create_task(_typing(cfg, client, chat))
        try:
            talk = _talk(chat)

            async def hear(name: str, data: bytes, kind: str) -> str:
                return await heard.write_down(
                    cfg, ai.llm, data, kind, user=person.name, session_id=talk
                )

            question, given = await _given(cfg, client, ai, person, chat, messages)
            if not question:
                await send(
                    cfg, client, chat, "Пришлите вопрос текстом, голосом, с фото или файлом."
                )
                return
            files = await attached.read(cfg, given, hear) if given else None
            history = _history(chat)
            reply = await ai.chat(
                AiChatRequest(message=question, history=list(history), session_id=talk),
                principal=person,
                files=files,
                channel="telegram",
            )
            lines = [*reply.notes, plain(reply.reply)]
            for kept in reply.returns:
                lines.append(
                    f"Черновик правки № {kept.number} («{kept.title}») ждёт решения в портале: "
                    f"{cfg.portal_url.rstrip('/')}/model?tab=files"
                )
            if reply.looked:
                lines.append("Смотрел: " + ", ".join(dict.fromkeys(reply.looked)) + ".")
            await send(cfg, client, chat, "\n\n".join(x for x in lines if x))
            history.append(AiChatMessage(role="user", content=question))
            history.append(
                AiChatMessage(
                    role="assistant", content=reply.reply, returns=[r.number for r in reply.returns]
                )
            )
        except (attached.AttachedError, heard.HeardError) as exc:
            await send(cfg, client, chat, str(exc))
        except LlmUnavailable as exc:
            await send(cfg, client, chat, str(exc))
        except Exception:  # the person is told; the reason is in the log
            logger.exception("The ИИ-ГИП could not answer in Telegram")
            await send(cfg, client, chat, "ИИ-ГИП не ответил: повторите вопрос чуть позже.")
        finally:
            shown.cancel()


def _later(coro: Any) -> None:
    job = asyncio.create_task(coro)
    _jobs.add(job)
    job.add_done_callback(_jobs.discard)


async def _album(
    cfg: Settings,
    client: httpx.AsyncClient,
    ai: AiAssistantService,
    person: Principal,
    chat: int,
    group: str,
) -> None:
    await asyncio.sleep(ALBUM_WAIT_S)
    await answer(cfg, client, ai, person, chat, _albums.pop((chat, group), []))


async def take(
    cfg: Settings, client: httpx.AsyncClient, ai: AiAssistantService | None, upd: dict[str, Any]
) -> None:
    """One update of the bot: a chat to bind, a word of service, or a question."""
    message = upd.get("message") or {}
    chat_of = message.get("chat") or {}
    chat = chat_of.get("id")
    if chat is None:
        return
    text = str(message.get("text") or "").strip()
    if text.startswith("/start "):
        await _bind(cfg, client, chat, text.split(" ", 1)[1].strip())
        return
    if chat_of.get("type", "private") != "private":
        return  # a chat of several people is never a person's: nothing of the object goes there
    person = person_of(cfg, chat)
    if person is None:
        await send(cfg, client, chat, UNBOUND)
        return
    if not access_allows(person, "POST", "/api/ai/chat"):
        await send(cfg, client, chat, "ИИ-ГИП отвечает только команде объекта.")
        return
    if text in ("/start", "/help"):
        await send(cfg, client, chat, HELP.format(name=_object_name(cfg)))
        return
    if text == "/new":
        _talks.pop(chat, None)
        if ai is not None:
            ai.forget_talk(person, _talk(chat))
        await send(cfg, client, chat, "Начали заново: прежние фото и вопросы больше не учитываю.")
        return
    if ai is None:
        return
    group = str(message.get("media_group_id") or "")
    if group:
        first = (chat, group) not in _albums
        _albums.setdefault((chat, group), []).append(message)
        if first:
            _later(_album(cfg, client, ai, person, chat, group))
        return
    _later(answer(cfg, client, ai, person, chat, [message]))


async def turn(
    cfg: Settings,
    client: httpx.AsyncClient,
    ai: AiAssistantService | None,
    wait: int = 0,
) -> bool:
    """Take the updates that came and act on each, once; false when Telegram did not answer."""
    offset = notifications._marks("telegram").get("offset", "0")
    res = await client.get(
        f"{_base(cfg)}/getUpdates",
        params={"offset": offset, "timeout": wait, "allowed_updates": json.dumps(["message"])},
        timeout=wait + CALL_TIMEOUT_S,
    )
    if res.status_code != 200:
        return False
    for upd in res.json().get("result", []):
        try:
            await take(cfg, client, ai, upd)
        except Exception:  # one message that cannot be taken never holds the ones behind it
            logger.exception("A Telegram update was not taken")
        with transaction() as conn:
            notifications._set_mark(conn, "telegram", "offset", str(int(upd["update_id"]) + 1))
    return True


async def listen(cfg: Settings, ai: AiAssistantService) -> None:
    """Read the bot's updates while the portal runs: an answer starts within a second."""
    global _listening  # noqa: PLW0603 — one reader per process, and the tick asks whether it is on
    _listening = True
    try:
        async with httpx.AsyncClient() as client:
            while True:
                try:
                    ok = await turn(cfg, client, ai, wait=LONG_POLL_S)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.warning("The Telegram bot did not answer", exc_info=True)
                    ok = False
                if not ok:
                    await asyncio.sleep(5)
    finally:
        _listening = False
