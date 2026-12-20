"""The assistant drafts a «было → станет» proposal from an issue's text.

The language model only reads the text (which opening, which new sizes); the result is
validated against eh_table.csv by `draft_opening_proposal`, and nothing is stored: the
person reviews the draft in the proposal form and sends it themselves. Without a model
(or when it answers nonsense) simple rules read the same text.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.config import Settings
from karkas_ai.services.ai_assistant import llm_call_kwargs, resolve_ai_route
from karkas_ai.services.eh_table_service import resolve_opening_record_id
from karkas_ai.services.proposal_service import (
    OpeningDraft,
    ProposalDraftError,
    draft_opening_proposal,
)

_EXTRACT_PROMPT = (
    "Из текста замечания на стройке извлеки правку проёма. Верни ТОЛЬКО JSON "
    '{"mark": str|null, "width_mm": int|null, "height_mm": int|null, "sill_mm": int|null}. '
    "mark — марка проёма как в тексте (О8, Д2). sill_mm — низ проёма от чистого пола. "
    "Бери только новые значения, прямо названные в тексте; если размер не меняют или "
    "не назвали — null. Ничего не придумывай."
)
_MARK_RE = re.compile(r"(?<![А-ЯA-Zа-яa-z0-9])([ОДOD])\s?(\d{1,2})(?!\d)", re.IGNORECASE)


@dataclass
class AssistantDraft:
    draft: OpeningDraft
    width_mm: float | None
    height_mm: float | None
    sill_mm: float | None
    source: str  # "llm" | "rules"
    model: str | None


def _normalise_mark(raw: str) -> str:
    letter, num = raw[0].upper(), raw[1:].strip()
    return ("О" if letter in "ОO" else "Д") + num


def parse_change_rules(text: str) -> dict[str, Any]:
    """Rule-based reading of «О8 … низ 1000 … высота 1400 … 1360×1420» (fallback)."""
    lower = text.lower()
    out: dict[str, Any] = {"mark": None, "width_mm": None, "height_mm": None, "sill_mm": None}
    m = _MARK_RE.search(text)
    if m:
        out["mark"] = _normalise_mark(m.group(1) + m.group(2))
    pair = re.search(r"(\d{3,4})\s*[xх×*]\s*(\d{3,4})", lower)
    if pair:
        out["width_mm"], out["height_mm"] = int(pair.group(1)), int(pair.group(2))
    for field, pattern in (
        ("width_mm", r"ширин\w*\D{0,20}?(\d{3,4})"),
        ("height_mm", r"высот\w*\D{0,20}?(\d{3,4})"),
        ("sill_mm", r"(?:низ\w*|подокон\w*)\D{0,20}?(\d{1,4})"),
    ):
        found = re.search(pattern, lower)
        if found:
            out[field] = int(found.group(1))
    return out


async def _parse_change_llm(
    cfg: Settings, text: str, user: str | None
) -> tuple[dict[str, Any], str]:
    import litellm

    route = resolve_ai_route(cfg)
    resp = await litellm.acompletion(
        **llm_call_kwargs(
            cfg,
            route,
            messages=[
                {"role": "system", "content": _EXTRACT_PROMPT},
                {"role": "user", "content": text},
            ],
            task="issue-proposal-draft",
            user=user,
            max_tokens=120,
            temperature=0.0,
        )
    )
    content = resp.choices[0].message.content or ""
    content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)
    found = re.search(r"\{.*\}", content, flags=re.DOTALL)
    if not found:
        raise ValueError("model returned no JSON")
    data = json.loads(found.group(0))
    out: dict[str, Any] = {"mark": data.get("mark")}
    for key in ("width_mm", "height_mm", "sill_mm"):
        value = data.get(key)
        out[key] = int(value) if isinstance(value, int | float) and value > 0 else None
    if isinstance(out["mark"], str) and _MARK_RE.search(out["mark"]):
        m = _MARK_RE.search(out["mark"])
        assert m is not None
        out["mark"] = _normalise_mark(m.group(1) + m.group(2))
    else:
        out["mark"] = None
    return out, str(route["model"])


async def draft_from_issue_text(
    cfg: Settings,
    repo_root: Path,
    text: str,
    *,
    fallback_mark: str | None = None,
    user: str | None = None,
) -> AssistantDraft:
    """Read the change from the text and validate it as a proposal draft.

    Raises ProposalDraftError when no opening or no new size can be read, or when the
    sizes equal the current ones.
    """
    parsed: dict[str, Any] | None = None
    source, model = "rules", None
    try:
        parsed, model = await _parse_change_llm(cfg, text, user)
        source = "llm"
    except Exception:
        parsed = None
    rules = parse_change_rules(text)
    if parsed is None or not any(parsed[k] for k in ("width_mm", "height_mm", "sill_mm")):
        parsed, source, model = rules, "rules", None
    mark = parsed["mark"] or rules["mark"] or fallback_mark
    if not mark or not resolve_opening_record_id(repo_root, mark):
        raise ProposalDraftError(
            "Помощник не понял, о каком проёме речь: назовите марку (например, О8)."
        )
    sizes = {k: parsed[k] for k in ("width_mm", "height_mm", "sill_mm")}
    if not any(sizes.values()):
        raise ProposalDraftError(
            "Помощник не нашёл в тексте новых размеров: напишите, например, "
            "«низ 1000» или «1360×1420»."
        )
    draft = draft_opening_proposal(
        repo_root, mark, sizes["width_mm"], sizes["height_mm"], sizes["sill_mm"]
    )
    return AssistantDraft(draft=draft, source=source, model=model, **sizes)
