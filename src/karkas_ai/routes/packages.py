"""Karkas Desk API: packages, budget and RFCs."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from karkas_ai.glossary import screen_text
from karkas_ai.models import (
    AdmitPackageRequest,
    BomVerifyResponse,
    BuildPackageRequest,
    DomainCode,
    MasterBudgetResponse,
    PackageSummary,
    RfcItem,
    UpdateRfcStatusRequest,
)
from karkas_ai.routes.deps import (
    Deps,
    _file_response,
    _principal,
)
from karkas_ai.services import (
    issue_store,
    object_stage,
)
from karkas_ai.services.auth import (
    ROLE_LABELS,
)
from karkas_ai.services.deliverables_service import (
    PACKAGE_TITLE_MAP,
    PackageNotSignedError,
    admit_package,
    build_package_pdfs,
    get_package_summary,
    list_packages,
    verify_package_bom,
)
from karkas_ai.services.intake_service import (
    sanitize_filename,
)
from karkas_ai.services.rfc_service import create_rfc, list_rfcs, update_rfc_status
from scripts.build_master_budget import build_master_budget

logger = logging.getLogger(__name__)


def register(app: FastAPI, d: Deps) -> None:
    cfg = d.cfg
    _task_ctx = d.task_ctx

    @app.get("/api/packages", response_model=list[PackageSummary])
    def api_list_packages() -> list[PackageSummary]:
        return list_packages(
            deliverables_dir=cfg.deliverables_dir,
            archive_dir=cfg.archive_dir,
            master_context_dir=cfg.master_context_dir,
            status_base_url=cfg.status_base_url,
        )

    @app.get("/api/packages/{pkg}", response_model=PackageSummary)
    def api_get_package(pkg: str) -> PackageSummary:
        try:
            return get_package_summary(
                deliverables_dir=cfg.deliverables_dir,
                archive_dir=cfg.archive_dir,
                master_context_dir=cfg.master_context_dir,
                status_base_url=cfg.status_base_url,
                pkg=pkg,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/packages/{pkg}/upload", response_model=PackageSummary)
    async def api_upload_package_file(
        pkg: str,
        file: Annotated[UploadFile, File()],
    ) -> PackageSummary:
        if pkg not in PACKAGE_TITLE_MAP:
            raise HTTPException(status_code=404, detail=f"Unknown package: {pkg}")
        if not file.filename:
            raise HTTPException(status_code=400, detail="Filename is required.")
        try:
            safe_name = sanitize_filename(file.filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        ext = Path(safe_name).suffix.lower()
        if ext not in {".pdf", ".xlsx", ".dxf", ".drawio", ".svg"}:
            raise HTTPException(status_code=400, detail=f"Unsupported deliverable extension: {ext}")

        pkg_dir = cfg.deliverables_dir / pkg
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / safe_name).write_bytes(await file.read())
        return get_package_summary(
            deliverables_dir=cfg.deliverables_dir,
            archive_dir=cfg.archive_dir,
            master_context_dir=cfg.master_context_dir,
            status_base_url=cfg.status_base_url,
            pkg=pkg,
        )

    @app.post("/api/packages/{pkg}/verify-bom", response_model=BomVerifyResponse)
    def api_verify_bom(pkg: str) -> BomVerifyResponse:
        try:
            return verify_package_bom(cfg.deliverables_dir, pkg)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/packages/{pkg}/build", response_model=PackageSummary)
    def api_build_package(pkg: str, payload: BuildPackageRequest) -> PackageSummary:
        try:
            return build_package_pdfs(
                deliverables_dir=cfg.deliverables_dir,
                archive_dir=cfg.archive_dir,
                master_context_dir=cfg.master_context_dir,
                status_base_url=cfg.status_base_url,
                pkg=pkg,
                version=payload.version,
                approved=payload.approved,
            )
        except PackageNotSignedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/packages/{pkg}/admit", response_model=PackageSummary)
    def api_admit_package(
        pkg: str, payload: AdmitPackageRequest, request: Request
    ) -> PackageSummary:
        """Admit the current draft for the outside signature; nothing is stamped (Р14)."""
        if not payload.confirmed:
            raise HTTPException(status_code=400, detail="Подтвердите допуск.")
        principal = _principal(request)
        try:
            return admit_package(
                deliverables_dir=cfg.deliverables_dir,
                archive_dir=cfg.archive_dir,
                master_context_dir=cfg.master_context_dir,
                status_base_url=cfg.status_base_url,
                pkg=pkg,
                version=payload.version,
                by_name=principal.name,
                by_role=ROLE_LABELS[principal.role],
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/budget", response_model=MasterBudgetResponse)
    def api_get_budget() -> MasterBudgetResponse:
        summary_path = cfg.repo_root / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json"
        if summary_path.is_file():
            try:
                raw = json.loads(summary_path.read_text(encoding="utf-8"))
                budget = MasterBudgetResponse.model_validate(raw)
            except (OSError, ValueError) as exc:
                # Never rebuilt quietly: the estimate would change without anyone seeing why
                # (plan К6). The next rebuild of the packages writes it again.
                logger.exception("Budget summary %s does not read", summary_path)
                raise HTTPException(
                    status_code=409,
                    detail="Сводка сметы не читается. Пересоберите пакеты: сводка сложится заново.",
                ) from exc
        else:
            # The first summary of the object: built from the packages' workbooks.
            budget = MasterBudgetResponse.model_validate(build_master_budget(cfg.repo_root))
        # The workbook keeps its marks (RED ZONE, ASSUMPTION); screens show them as words.
        budget = budget.model_copy(
            update={
                "packages": [
                    row.model_copy(update={"risk_note": screen_text(row.risk_note)})
                    for row in budget.packages
                ]
            }
        )
        try:
            acc = object_stage.estimate(_task_ctx())
        except Exception:  # the record store or the template is unreadable
            logger.exception("Estimate accuracy failed")
            return budget
        return budget.model_copy(
            update={
                "accuracy_class": acc.cls,
                "accuracy_range": acc.range,
                "accuracy_basis": acc.basis,
            }
        )

    @app.get("/api/budget/xlsx")
    def api_download_budget_xlsx() -> FileResponse:
        xlsx_path = cfg.repo_root / "04_BUDGET_AND_PROCUREMENT" / "Master_Budget_KRK001.xlsx"
        if not xlsx_path.is_file():
            build_master_budget(cfg.repo_root)
        if not xlsx_path.is_file():
            raise HTTPException(status_code=404, detail="Master budget workbook not found.")
        return _file_response(xlsx_path)

    @app.get("/api/packages/{pkg}/files/{filename}")
    def api_download_package_file(pkg: str, filename: str) -> FileResponse:
        if pkg not in PACKAGE_TITLE_MAP:
            raise HTTPException(status_code=404, detail=f"Unknown package: {pkg}")
        try:
            safe_name = sanitize_filename(filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        pkg_dir = (cfg.deliverables_dir / pkg).resolve()
        candidate = (pkg_dir / safe_name).resolve()
        if candidate.parent != pkg_dir or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Package file not found.")
        return _file_response(candidate)

    @app.get("/api/rfcs", response_model=list[RfcItem])
    def api_list_rfcs() -> list[RfcItem]:
        return list_rfcs(cfg.wip_dir)

    @app.post("/api/rfcs", response_model=RfcItem)
    async def api_create_rfc(
        request: Request,
        title: Annotated[str, Form()],
        description: Annotated[str, Form()],
        origin_domain: Annotated[DomainCode, Form()],
        affected_domains: Annotated[str, Form()],
        author: Annotated[str, Form()],
        red_zone: Annotated[bool, Form()] = False,
        photo: Annotated[UploadFile | None, File()] = None,
    ) -> RfcItem:
        try:
            parsed_domains: list[DomainCode] = json.loads(affected_domains)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="affected_domains must be a JSON array of domain IDs.",
            ) from exc

        photo_bytes = await photo.read() if photo and photo.filename else None
        photo_name = photo.filename if photo and photo.filename else None
        try:
            return create_rfc(
                wip_dir=cfg.wip_dir,
                title=title,
                description=description,
                origin_domain=origin_domain,
                affected_domains=parsed_domains,
                red_zone=red_zone,
                author=author,
                photo_filename=photo_name,
                photo_bytes=photo_bytes,
                principal=_principal(request),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/api/rfcs/{rfc_id}", response_model=RfcItem)
    def api_update_rfc(rfc_id: str, payload: UpdateRfcStatusRequest, request: Request) -> RfcItem:
        try:
            return update_rfc_status(cfg.wip_dir, rfc_id, payload.status, _principal(request))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except issue_store.IssueValidationError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/rfcs/attachments/{filename}")
    def api_get_rfc_attachment(filename: str) -> FileResponse:
        try:
            safe_name = sanitize_filename(filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        att_dir = (cfg.wip_dir / "rfc_attachments").resolve()
        candidate = (att_dir / safe_name).resolve()
        if candidate.parent != att_dir or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Attachment not found.")
        return _file_response(candidate)
