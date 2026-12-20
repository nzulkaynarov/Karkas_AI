"""The ИИ-ГИП's system prompt: one text in the repository, the object's facts from its passport.

The text lives in ``templates/prompts/gip_system.txt`` with ``{{variables}}`` filled from the
project passport, so no object is named in code. Its versions are kept in the portal's
Langfuse project (Prompt Management, name ``karkas-gip-system``): when the repository text
differs from the version labelled ``production``, a new version is created there. Every trace
records which version answered. Without Langfuse the repository text is used as is.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

from karkas_ai.config import Settings
from karkas_ai.models import PassportData
from karkas_ai.services import llm_trace
from karkas_ai.services.passport_service import read_passport

logger = logging.getLogger(__name__)

PROMPT_NAME = "karkas-gip-system"
_VARS = re.compile(r"\{\{\s*(\w+)\s*\}\}")
_UNKNOWN = "не указано в паспорте"
# Template text hash → Langfuse version, so a version is created once per edit of the text.
_synced: dict[str, int] = {}


@dataclass(frozen=True)
class SystemPrompt:
    text: str
    version: int | None  # Langfuse prompt version; None when Langfuse is not configured


# The prompt is part of the portal's code, like the object templates: not of an object's data.
TEMPLATE_PATH = Path(__file__).resolve().parents[3] / "templates" / "prompts" / "gip_system.txt"


def _value(raw: str) -> str:
    value = raw.strip()
    if not value or "[TBD]" in value or value.upper() == "TBD":
        return _UNKNOWN
    return value


def compile_prompt(template: str, passport: PassportData) -> str:
    """Fill ``{{field}}`` with the passport's values; unknown or empty fields say so."""
    fields = passport.model_dump()

    def fill(match: re.Match[str]) -> str:
        return _value(str(fields.get(match.group(1), "")))

    return _VARS.sub(fill, template).strip()


async def _langfuse_version(cfg: Settings, template: str) -> int | None:
    """The Langfuse version of this exact text, creating a new version when it changed."""
    digest = hashlib.sha256(template.encode()).hexdigest()
    if digest in _synced:
        return _synced[digest]
    assert cfg.langfuse_public_key and cfg.langfuse_secret_key
    auth = (cfg.langfuse_public_key, cfg.langfuse_secret_key)
    base = f"{cfg.langfuse_host.rstrip('/')}/api/public/v2/prompts"
    async with httpx.AsyncClient(timeout=10, auth=auth) as client:
        resp = await client.get(f"{base}/{PROMPT_NAME}", params={"label": "production"})
        if resp.status_code == 200 and resp.json().get("prompt") == template:
            version = int(resp.json()["version"])
        else:
            created = await client.post(
                base,
                json={
                    "name": PROMPT_NAME,
                    "type": "text",
                    "prompt": template,
                    "labels": ["production"],
                    "tags": ["client:karkas-desk"],
                },
            )
            created.raise_for_status()
            version = int(created.json()["version"])
    _synced[digest] = version
    return version


async def system_prompt(cfg: Settings, passport: PassportData | None = None) -> SystemPrompt:
    """The prompt for this object now; Langfuse trouble never stops an answer."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    text = compile_prompt(template, passport or read_passport(cfg.master_context_dir))
    version: int | None = None
    if llm_trace.enabled(cfg):
        try:
            version = await _langfuse_version(cfg, template)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            logger.warning("Langfuse prompt sync failed: %s", type(exc).__name__)
    return SystemPrompt(text=text, version=version)
