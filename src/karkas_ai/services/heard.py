"""Speech a person records on a page or attaches as a file, written down as text.

The fast model of the host gateway hears the recording; it is told the object's rooms and
a dozen words of the trade, which is what makes «детская» and «розетка» come out right.
What was heard is shown to the person before anything is done with it: a number may be
misheard. Nothing is kept.
"""

from __future__ import annotations

import base64
import contextlib
import logging
import re
from pathlib import Path

from karkas_ai.config import Settings
from karkas_ai.services import base_plan
from karkas_ai.services.llm_gateway import LlmGateway

logger = logging.getLogger(__name__)

MAX_BYTES = 12 * 1024 * 1024  # some ten minutes of a phone's recording
# the ending of a file → the format named to the model
FORMATS = {
    ".webm": "webm",
    ".weba": "webm",
    ".ogg": "ogg",
    ".oga": "ogg",
    ".opus": "ogg",
    ".mp3": "mp3",
    ".m4a": "mp4",
    ".wav": "wav",
    ".aac": "aac",
    ".flac": "flac",
}
# what a browser says it recorded → the ending
RECORDED = {"audio/webm": ".webm", "audio/mp4": ".m4a", "audio/ogg": ".ogg", "audio/wav": ".wav"}
_ROOMS = (
    12  # rooms named to the model: a longer list of words is repeated back or bends what is heard
)
_TRADE = (
    "розетка, выключатель, светильник, автомат, кабель, щит, труба, радиатор, смеситель, "
    "потолок, северная стена, западный угол, миллиметры, высота"
)
_RULE = (
    "Ты записываешь речь слово в слово. В ответе только текст сказанного, на языке "
    "говорящего, без пояснений; числа цифрами."
)
_HINT = (
    " Запись сделана на стройке дома, в ней могут встретиться слова: {words}. Сами эти "
    "слова в ответ не добавляй: пиши только то, что слышно."
)
_ASK = "Запиши, что сказано на записи."
_MARK = re.compile(r"<[^>]*>|\[[^\]]*\]")  # «<noise>», «[тишина]»
_LETTER = re.compile(r"[^\W\d_]")  # no letter in the answer: a mark of noise, a lone figure


class HeardError(ValueError):
    """The recording cannot be written down; the message says why, for the person."""


def words(repo_root: Path) -> str:
    """The object's own words told to the model: its rooms, then the common words of the trade.

    Kept short on purpose. Tried on real recordings on 2026-12-31: with every device of the
    tables named, the fast model repeated the list back or heard a device nobody said; with
    the rooms and a dozen words it wrote down what was said.
    """
    rooms: dict[str, None] = {}
    with contextlib.suppress(base_plan.BasePlanError, OSError, KeyError, ValueError):
        for room in base_plan.load(repo_root)["rooms"]:
            rooms.setdefault(str(room["name"]).strip().lower())
    named = [name for name in rooms if name][:_ROOMS]
    return ", ".join([*named, _TRADE])


async def write_down(
    cfg: Settings,
    gateway: LlmGateway,
    data: bytes,
    kind: str,
    *,
    user: str | None = None,
    session_id: str | None = None,
) -> str:
    """What is said on the recording; raises HeardError, or what the gateway raises."""
    told = FORMATS.get(kind.lower())
    if told is None:
        raise HeardError(f"Запись такого вида не читается. Можно: {', '.join(sorted(FORMATS))}.")
    if not data:
        raise HeardError("Запись пустая.")
    if len(data) > MAX_BYTES:
        raise HeardError(f"Запись больше {MAX_BYTES // 1024 // 1024} МБ: скажите короче.")
    known = words(cfg.repo_root)
    audio = {"data": base64.b64encode(data).decode(), "format": told}
    # told the object's words first; an answer that only gives them back is asked again bare
    for rule in (_RULE + _HINT.format(words=known), _RULE):
        result = await gateway.complete(
            "fast",
            [
                {"role": "system", "content": rule},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _ASK},
                        {"type": "input_audio", "input_audio": audio},
                    ],
                },
            ],
            task="assistant-heard",
            user=user,
            session_id=session_id,
            max_tokens=1200,
            temperature=0.0,
            metadata={"bytes": len(data), "format": told},
        )
        said = result.text.strip().strip('«»"')
        echoed = sum(1 for word in known.split(", ") if word in said.lower())
        if _LETTER.search(_MARK.sub("", said)) and echoed < max(6, len(known.split(", ")) // 2):
            return said
    raise HeardError("На записи не слышно речи. Скажите ещё раз, ближе к микрофону.")


__all__ = ["FORMATS", "MAX_BYTES", "RECORDED", "HeardError", "words", "write_down"]
