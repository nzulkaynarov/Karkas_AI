"""Karkas Desk API: issues, proposals and decisions."""

from __future__ import annotations

import json
from datetime import date
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from karkas_ai.models import (
    AssistantProposalDraft,
    CreateProposalRequest,
    DomainCode,
    IssueDetail,
    IssueLocation,
    IssueParty,
    IssueSummary,
    ProposalDecisionRequest,
    ProposalEffect,
    UpdateIssueRequest,
)
from karkas_ai.routes.deps import (
    BASE_GEOMETRY_CONFIRM_DETAIL,
    Deps,
    _file_response,
    _principal,
)
from karkas_ai.services import (
    issue_store,
    proposal_summary,
    team,
)
from karkas_ai.services.assistant_drafts import draft_from_issue_text
from karkas_ai.services.auth import (
    AuthConfigError,
    parse_tokens,
)
from karkas_ai.services.proposal_service import (
    ProposalDraftError,
    apply_opening_proposal,
    draft_opening_proposal,
    proposal_effect,
)


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    job_queue = d.job_queue
    ai_service = d.ai_service
    auth_enabled = d.auth_enabled
    _read_uploads = d.read_uploads
    _start_summary = d.start_summary

    # --- Location-bound issues -----------------------------------------------------

    def _held_parties() -> set[str]:
        """Э5: parties a person answers for (a sign-in, a team member, or their proxy)."""
        try:
            env = list(parse_tokens(cfg.auth_tokens).values())
        except AuthConfigError:
            env = []
        held: set[str] = {"ai:gip"}
        for p in [*env, *team.active_principals()]:
            held.update(issue_store.principal_parties(p))
        if not auth_enabled:
            held.update(f"role:{r}" for r in ("gip", "foreman", "guest"))
        return held

    def _require_held(ball: str | None) -> None:
        if ball and ball not in _held_parties():
            try:
                label = issue_store.party_label(ball)
            except issue_store.IssueValidationError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            raise HTTPException(
                status_code=409,
                detail=f"За «{label}» в команде никто не отвечает: передайте ход человеку.",
            )

    @app.get("/api/issues/parties", response_model=list[IssueParty])
    def api_issue_parties() -> list[IssueParty]:
        held = _held_parties()
        return [p for p in issue_store.list_parties() if p.key in held]

    @app.get("/api/issues", response_model=list[IssueSummary])
    def api_list_issues(
        request: Request,
        status: Annotated[str | None, Query()] = None,
        room: Annotated[int | None, Query()] = None,
        element: Annotated[str | None, Query()] = None,
        mine: Annotated[bool, Query()] = False,
    ) -> list[IssueSummary]:
        return issue_store.list_issues(
            cfg.wip_dir, _principal(request), status, room, element, mine
        )

    @app.post("/api/issues", response_model=IssueDetail)
    async def api_create_issue(
        request: Request,
        title: Annotated[str, Form()],
        description: Annotated[str, Form()] = "",
        ball: Annotated[str | None, Form()] = None,
        origin_domain: Annotated[DomainCode, Form()] = "D01_Architecture_Layout",
        affected_domains: Annotated[str, Form()] = "[]",
        red_zone: Annotated[bool, Form()] = False,
        location: Annotated[str, Form()] = "{}",
        client_id: Annotated[str | None, Form()] = None,
        blocks_work: Annotated[bool, Form()] = False,
        due_date: Annotated[str, Form()] = "",
        affects_price: Annotated[bool, Form()] = False,
        affects_time: Annotated[bool, Form()] = False,
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> IssueDetail:
        _require_held(ball or None)
        try:
            loc = IssueLocation.model_validate_json(location or "{}")
            domains = json.loads(affected_domains or "[]")
            return issue_store.create_issue(
                cfg.wip_dir,
                _principal(request),
                title=title,
                description=description,
                location=loc,
                ball=ball or None,
                origin_domain=origin_domain,
                affected_domains=domains,
                red_zone=red_zone,
                attachments=await _read_uploads(files),
                client_id=client_id,
                blocks_work=blocks_work,
                due_date=date.fromisoformat(due_date) if due_date else None,
                affects_price=affects_price,
                affects_time=affects_time,
            )
        except (ValueError, issue_store.IssueValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/issues/attachments/{stored_name}")
    def api_issue_attachment(stored_name: str) -> FileResponse:
        try:
            path = issue_store.attachment_path(cfg.wip_dir, stored_name)
        except (ValueError, issue_store.IssueNotFoundError) as exc:
            raise HTTPException(status_code=404, detail="Attachment not found.") from exc
        return _file_response(path)

    @app.get("/api/issues/{issue_id}", response_model=IssueDetail)
    def api_get_issue(issue_id: int, request: Request) -> IssueDetail:
        working = proposal_summary.working_now()  # before the read, see with_working
        try:
            issue = issue_store.get_issue(cfg.wip_dir, issue_id, _principal(request))
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return proposal_summary.with_working(issue, working)

    @app.get("/api/issues/{issue_id}/proposals/{proposal_id}/effect", response_model=ProposalEffect)
    def api_proposal_effect(issue_id: int, proposal_id: int, request: Request) -> ProposalEffect:
        """«Что изменится», если принять: a trial recalculation, nothing is written."""
        try:
            issue = issue_store.get_issue(cfg.wip_dir, issue_id, _principal(request))
            proposal = issue_store.get_proposal(cfg.wip_dir, issue_id, proposal_id)
            return proposal_effect(
                cfg.repo_root, proposal, list(issue.affected_domains), issue.red_zone
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ProposalDraftError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/issues/{issue_id}/proposals/{proposal_id}/summary", response_model=IssueDetail)
    async def api_proposal_summary(
        issue_id: int, proposal_id: int, request: Request
    ) -> IssueDetail:
        """Ask the ИИ-ГИП again for its summary (after the gateway was unavailable)."""
        try:
            proposal = issue_store.get_proposal(cfg.wip_dir, issue_id, proposal_id)
            if proposal.status != "pending":
                raise HTTPException(status_code=409, detail="Решение уже принято: сводка не нужна.")
            proposal_summary.start(cfg, ai_service.llm, issue_id, proposal_id)
            issue = issue_store.get_issue(cfg.wip_dir, issue_id, _principal(request))
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return proposal_summary.with_working(issue)

    @app.post("/api/issues/{issue_id}/comments", response_model=IssueDetail)
    async def api_comment_issue(
        issue_id: int,
        request: Request,
        body: Annotated[str, Form()] = "",
        pass_ball_to: Annotated[str | None, Form()] = None,
        files: Annotated[list[UploadFile] | None, File()] = None,
    ) -> IssueDetail:
        _require_held(pass_ball_to or None)
        try:
            return issue_store.add_comment(
                cfg.wip_dir,
                issue_id,
                _principal(request),
                body,
                pass_ball_to=pass_ball_to or None,
                attachments=await _read_uploads(files),
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, issue_store.IssueValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/issues/{issue_id}/proposals", response_model=IssueDetail)
    async def api_create_proposal(
        issue_id: int, payload: CreateProposalRequest, request: Request
    ) -> IssueDetail:
        try:
            draft = draft_opening_proposal(
                cfg.repo_root,
                payload.element_mark,
                payload.width_mm,
                payload.height_mm,
                payload.sill_mm,
            )
            issue = issue_store.add_proposal(
                cfg.wip_dir,
                issue_id,
                _principal(request),
                element_mark=draft.element_mark,
                record_id=draft.record_id,
                changes=draft.changes,
                impacts=draft.impacts,
                red_zone_note=draft.red_zone_note,
                note=payload.note,
            )
            return _start_summary(issue)
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ProposalDraftError, issue_store.IssueValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/issues/{issue_id}/assist", response_model=AssistantProposalDraft)
    async def api_assist_issue(issue_id: int, request: Request) -> AssistantProposalDraft:
        """The assistant reads the issue text into a proposal draft (nothing is stored)."""
        principal = _principal(request)
        try:
            issue = issue_store.get_issue(cfg.wip_dir, issue_id, principal)
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        text = "\n".join(part for part in (issue.title, issue.description) if part)
        try:
            result = await draft_from_issue_text(
                cfg,
                cfg.repo_root,
                text,
                fallback_mark=issue.location.element_mark,
                user=principal.name,
            )
        except ProposalDraftError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return AssistantProposalDraft(
            element_mark=result.draft.element_mark,
            width_mm=result.width_mm,
            height_mm=result.height_mm,
            sill_mm=result.sill_mm,
            changes=result.draft.changes,
            source=result.source,
            model=result.model,
        )

    @app.post("/api/issues/{issue_id}/proposals/{proposal_id}/decision", response_model=IssueDetail)
    async def api_decide_proposal(
        issue_id: int, proposal_id: int, payload: ProposalDecisionRequest, request: Request
    ) -> IssueDetail:
        if payload.decision == "accept" and not payload.confirm_base_geometry:
            raise HTTPException(status_code=428, detail=BASE_GEOMETRY_CONFIRM_DETAIL)
        principal = _principal(request)
        try:
            detail = issue_store.decide_proposal(
                cfg.wip_dir, issue_id, proposal_id, principal, payload.decision, payload.note
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except issue_store.IssueValidationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if payload.decision != "accept":
            return detail
        job = job_queue.enqueue(
            kind="apply_proposal",
            title=f"Решение по замечанию {issue_store.issue_number(issue_id)}: пересборка",
            resource="gpu",  # full EH rebuild: D05 renders in EEVEE
            fn=lambda cb: apply_opening_proposal(
                repo_root=cfg.repo_root,
                wip_dir=cfg.wip_dir,
                issue_id=issue_id,
                proposal_id=proposal_id,
                freecad_cmd=cfg.freecad_cmd,
                blender_cmd=cfg.blender_cmd,
                status_base_url=cfg.status_base_url,
                progress_cb=cb,
                pascal_scene=cfg.pascal_project,
            ),
        )
        issue_store.set_proposal_job(cfg.wip_dir, issue_id, proposal_id, job.id)
        return issue_store.get_issue(cfg.wip_dir, issue_id, principal)

    @app.patch("/api/issues/{issue_id}", response_model=IssueDetail)
    def api_update_issue(
        issue_id: int, payload: UpdateIssueRequest, request: Request
    ) -> IssueDetail:
        if payload.ball:
            _require_held(payload.ball)
        try:
            return issue_store.update_issue(
                cfg.wip_dir,
                issue_id,
                _principal(request),
                status=payload.status,
                ball=payload.ball,
                note=payload.note,
                due_date=False
                if payload.due_date is None
                else (date.fromisoformat(payload.due_date) if payload.due_date else None),
                affects_price=payload.affects_price,
                affects_time=payload.affects_time,
            )
        except issue_store.IssueNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except issue_store.IssueForbiddenError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except (ValueError, issue_store.IssueValidationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
