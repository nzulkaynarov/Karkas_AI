"""Karkas Desk API: the object's team."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from karkas_ai.models import (
    InviteLink,
    TaskParty,
    TeamMember,
    TeamMemberRequest,
    TeamSectionRequest,
    TeamView,
)
from karkas_ai.routes.deps import (
    Deps,
    _principal,
)
from karkas_ai.services import (
    issue_store,
    task_store,
    team,
)
from karkas_ai.services.object_template import load_template


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    tokens = d.tokens

    # --- Assignments: six steps ------------------------------------------------------

    def _team_view(request: Request) -> TeamView:
        template = load_template(cfg.object_template_path)
        principal = _principal(request)
        members = team.list_members(template)
        # People whose sign-in is set up on the server (.env) are in the team too.
        server: list[TeamMember] = []
        seen: set[tuple[str, str]] = set()
        for p in tokens.values():
            if (p.name, p.role) in seen:
                continue
            seen.add((p.name, p.role))
            access = {"gip": "lead", "foreman": "section", "guest": "client"}[p.role]
            server.append(
                TeamMember(
                    party=f"role:{p.role}",
                    source="server",
                    name=p.name,
                    works_as=issue_store.PARTY_ROLE_LABELS[p.role],
                    section_names=["Весь объект"] if p.role == "gip" else [],
                    access=access,
                    access_label=team.level_label(access),
                    signed_in=True,
                    open_tasks=task_store.open_task_count(f"role:{p.role}"),
                )
            )
        ai = TeamMember(
            party=task_store.AI_PARTY,
            source="ai",
            name=task_store.AI_LABEL,
            works_as="Готовит и предлагает по поручениям",
            section_names=["Все"],
            access="reviewer",
            access_label="Предлагает, не допускает",
            signed_in=True,
            open_tasks=task_store.open_task_count(task_store.AI_PARTY),
        )
        return TeamView(
            members=[ai, *server, *members],
            sections=team.sections(template),
            levels=team.levels(),
            signers=[TaskParty(key=k, label=v) for k, v in template.signers],
            can_edit=principal.role == "gip",
        )

    def _team_call(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except team.TeamNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Участник не найден.") from exc
        except team.TeamError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/team", response_model=TeamView)
    def api_team(request: Request) -> TeamView:
        """The object's team: who, what they work as, sections, access."""
        return _team_view(request)

    @app.post("/api/team/members", response_model=TeamView)
    def api_add_member(payload: TeamMemberRequest, request: Request) -> TeamView:
        template = load_template(cfg.object_template_path)
        _team_call(lambda: team.create_member(template, payload, _principal(request)))
        return _team_view(request)

    @app.put("/api/team/members/{member_id}", response_model=TeamView)
    def api_update_member(member_id: int, payload: TeamMemberRequest, request: Request) -> TeamView:
        template = load_template(cfg.object_template_path)
        _team_call(lambda: team.update_member(template, member_id, payload))
        return _team_view(request)

    @app.post("/api/team/members/{member_id}/invite", response_model=InviteLink)
    def api_invite(member_id: int, request: Request) -> InviteLink:
        """A personal sign-in link, shown once to the lead engineer to pass on."""
        token, expires = _team_call(lambda: team.invite(member_id, _principal(request)))
        base = str(request.base_url).rstrip("/")
        return InviteLink(link=f"{base}/join/{token}", expires_at=expires.isoformat())

    @app.post("/api/team/members/{member_id}/revoke", response_model=TeamView)
    def api_revoke(member_id: int, request: Request) -> TeamView:
        team.revoke(member_id)
        return _team_view(request)

    @app.post("/api/team/sections", response_model=TeamView)
    def api_add_section(payload: TeamSectionRequest, request: Request) -> TeamView:
        template = load_template(cfg.object_template_path)
        _team_call(lambda: team.add_section(template, payload.name))
        return _team_view(request)
