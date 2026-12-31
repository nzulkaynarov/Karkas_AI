"""The ИИ-ГИП's system prompt: one text in the repository, the object's facts from its passport.

The text lives in ``templates/prompts/gip_system.txt`` with ``{{variables}}`` filled from the
project passport, so no object is named in code. Its versions are kept in the portal's
Langfuse project (Prompt Management, name ``karkas-gip-system``): when the repository text
differs from the version labelled ``production``, a new version is created there. Every trace
records which version answered. Without Langfuse the repository text is used as is.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

from karkas_ai.config import Settings
from karkas_ai.models import PassportData
from karkas_ai.services import llm_trace
from karkas_ai.services.object_template import ObjectTemplate, TemplateError, load_template
from karkas_ai.services.passport_service import read_passport

logger = logging.getLogger(__name__)

PROMPT_NAME = "karkas-gip-system"
WORKER_NAME = "karkas-gip-worker"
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
#: How the ИИ-ГИП works with the portal's data and tools, added to the system prompt.
WORKER_PATH = TEMPLATE_PATH.with_name("gip_worker.txt")


def _value(raw: str) -> str:
    value = raw.strip()
    if not value or "[TBD]" in value or value.upper() == "TBD":
        return _UNKNOWN
    return value


def process_text(template: ObjectTemplate) -> str:
    """The object's stages from its template: number, name, outcome and who signs it."""
    lines = []
    for key, name in template.stages:
        info = template.stage_info.get(key)
        signers = ", ".join(template.signer_names(key)) or "—"
        outcome = f": {info.outcome.rstrip('.')}" if info and info.outcome else ""
        lines.append(f"- {template.stage_number(key)}. {name}{outcome}; подписывает {signers}")
    return "\n".join(lines)


def compile_prompt(
    template: str, passport: PassportData, extra: dict[str, str] | None = None
) -> str:
    """Fill ``{{field}}`` with the passport's values; unknown or empty fields say so."""
    fields = {**passport.model_dump(), **(extra or {})}

    def fill(match: re.Match[str]) -> str:
        return _value(str(fields.get(match.group(1), "")))

    return _VARS.sub(fill, template).strip()


async def _langfuse_version(cfg: Settings, template: str, name: str = PROMPT_NAME) -> int | None:
    """The Langfuse version of this exact text, creating a new version when it changed."""
    digest = hashlib.sha256(template.encode()).hexdigest()
    if digest in _synced:
        return _synced[digest]
    assert cfg.langfuse_public_key and cfg.langfuse_secret_key
    auth = (cfg.langfuse_public_key, cfg.langfuse_secret_key)
    base = f"{cfg.langfuse_host.rstrip('/')}/api/public/v2/prompts"
    async with httpx.AsyncClient(timeout=10, auth=auth) as client:
        resp = await client.get(f"{base}/{name}", params={"label": "production"})
        if resp.status_code == 200 and resp.json().get("prompt") == template:
            version = int(resp.json()["version"])
        else:
            created = await client.post(
                base,
                json={
                    "name": name,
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
    extra: dict[str, str] = {}
    # Without an object template the prompt says the stages are not given.
    with contextlib.suppress(TemplateError):
        extra["stages"] = process_text(load_template(cfg.object_template_path))
    text = compile_prompt(template, passport or read_passport(cfg.master_context_dir), extra)
    version: int | None = None
    if llm_trace.enabled(cfg):
        try:
            version = await _langfuse_version(cfg, template)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            logger.warning("Langfuse prompt sync failed: %s", type(exc).__name__)
    return SystemPrompt(text=text, version=version)


async def worker_prompt(cfg: Settings, person: str, scope: str) -> SystemPrompt:
    """The system prompt of the ИИ-ГИП at work: the object's prompt, then how it uses the
    portal's data and tools, for the person it answers. The version is the worker text's."""
    base = await system_prompt(cfg)
    template = WORKER_PATH.read_text(encoding="utf-8")
    fields = {"person": person, "scope": scope}
    text = _VARS.sub(lambda m: fields.get(m.group(1), ""), template).strip()
    version: int | None = None
    if llm_trace.enabled(cfg):
        try:
            version = await _langfuse_version(cfg, template, WORKER_NAME)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            logger.warning("Langfuse prompt sync failed: %s", type(exc).__name__)
    return SystemPrompt(text=f"{base.text}\n\n{text}", version=version)
