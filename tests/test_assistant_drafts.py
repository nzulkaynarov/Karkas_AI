"""The assistant reads an issue's text into a proposal draft; nothing is stored."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from karkas_ai.services import assistant_drafts, issue_store
from karkas_ai.services.assistant_drafts import draft_from_issue_text, parse_change_rules
from karkas_ai.services.proposal_service import ProposalDraftError
from tests.test_proposals import FOREMAN_TOKEN, TOKENS, _o8, _repo


def _no_model(monkeypatch: pytest.MonkeyPatch) -> None:
    async def offline(*_: Any, **__: Any) -> Any:
        raise ConnectionError("no model")

    monkeypatch.setattr(assistant_drafts, "_parse_change_llm", offline)


def test_rules_read_mark_and_sizes() -> None:
    assert parse_change_rules("Окно О8: низ 1000, высота 1400") == {
        "mark": "О8",
        "width_mm": None,
        "height_mm": 1400,
        "sill_mm": 1000,
    }
    assert parse_change_rules("д2 сделать 900×2100")["mark"] == "Д2"
    assert parse_change_rules("д2 сделать 900×2100")["width_mm"] == 900


def test_model_answer_is_validated_against_the_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)

    async def model(*_: Any, **__: Any) -> tuple[dict[str, Any], str]:
        return {"mark": "o8", "width_mm": None, "height_mm": 1400, "sill_mm": None}, "m"

    monkeypatch.setattr(assistant_drafts, "_parse_change_llm", model)
    result = asyncio.run(draft_from_issue_text(Settings(repo_root=repo), repo, "любой текст"))
    assert result.source == "llm" and result.draft.element_mark == "О8"
    assert [(c.field, c.before, c.after) for c in result.draft.changes] == [
        ("height_mm", _o8(repo).height_mm, 1400)
    ]


def test_without_model_the_rules_and_issue_place_are_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    _no_model(monkeypatch)
    cfg = Settings(repo_root=repo)
    result = asyncio.run(draft_from_issue_text(cfg, repo, "низ 1000", fallback_mark="О8"))
    assert result.source == "rules" and result.sill_mm == 1000
    with pytest.raises(ProposalDraftError, match="новых размеров"):
        asyncio.run(draft_from_issue_text(cfg, repo, "фартук упирается", fallback_mark="О8"))
    with pytest.raises(ProposalDraftError, match="о каком проёме"):
        asyncio.run(draft_from_issue_text(cfg, repo, "низ 1000"))


def test_assist_api_returns_a_draft_and_stores_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    _no_model(monkeypatch)
    client = TestClient(create_app(Settings(repo_root=repo, auth_tokens=TOKENS)))
    foreman = {"Authorization": f"Bearer {FOREMAN_TOKEN}"}
    created = client.post(
        "/api/issues",
        data={
            "title": "Фартук упирается в окно",
            "description": "Поднять низ до 1000",
            "location": '{"element_mark": "О8"}',
        },
        headers=foreman,
    ).json()

    draft = client.post(f"/api/issues/{created['id']}/assist", headers=foreman)
    assert draft.status_code == 200
    body = draft.json()
    assert body["element_mark"] == "О8" and body["sill_mm"] == 1000 and body["source"] == "rules"
    stored = issue_store.get_issue(repo / "02_WORK_IN_PROGRESS", created["id"])
    assert stored.proposals == [] and stored.status == "open"

    vague = client.post(
        "/api/issues", data={"title": "Что-то с окном", "location": "{}"}, headers=foreman
    ).json()
    assert client.post(f"/api/issues/{vague['id']}/assist", headers=foreman).status_code == 422
    assert client.post("/api/issues/999/assist", headers=foreman).status_code == 404
