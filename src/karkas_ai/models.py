"""Pydantic v2 models for Karkas Desk API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

DomainCode = Literal[
    "D01_Architecture_Layout",
    "D02_Electrical_Automation",
    "D03_MEP_HVAC_Plumbing",
    "D04_Custom_Fabrication",
    "D05_Visuals_Landscape",
]

PackageId = Literal[
    "PKG_01_Electrical",
    "PKG_02_MEP_HVAC",
    "PKG_03_Fabrication",
    "PKG_04_General_Works",
]


class HealthResponse(BaseModel):
    status: str
    repo_root: str
    status_base_url: str
    freecad_available: bool
    blender_available: bool
    freecad_cmd: str
    blender_cmd: str


class PassportData(BaseModel):
    object_name: str = ""
    project_code: str = ""
    owner_name: str = ""
    site_manager: str = ""
    location: str = ""
    standards: str = ""
    structural_constraints: str = ""
    utility_limits: str = ""
    budget_cap: str = ""
    reserve_pct: str = ""
    target_packages: str = ""
    tbd_fields: list[str] = Field(default_factory=list)
    raw_markdown: str = ""


class PassportUpdateRequest(BaseModel):
    object_name: str = Field(..., min_length=1)
    project_code: str = Field(..., min_length=1)
    owner_name: str = Field(..., min_length=1)
    site_manager: str = Field(default="[TBD]")
    location: str = Field(..., min_length=1)
    standards: str = Field(default="[TBD]")
    structural_constraints: str = Field(default="[TBD]")
    utility_limits: str = Field(default="[TBD]")
    budget_cap: str = Field(default="[TBD]")
    reserve_pct: str = Field(default="10-15%")
    target_packages: str = Field(default="PKG_01_Electrical, PKG_03_Fabrication")


class IntakeFileItem(BaseModel):
    category: Literal["inputs_measurements", "site_photos", "equipment_datasheets"]
    name: str
    size_bytes: int
    modified_at: str
    extension: str
    download_url: str
    cad_importable: bool = False


class GeometryImportRequest(BaseModel):
    filename: str = Field(..., min_length=1)
    force: bool = False


class GeometryStatusResponse(BaseModel):
    imported: bool
    locked: bool
    report: dict[str, Any] | None = None
    views_urls: dict[str, str] = Field(default_factory=dict)
    preview_glb_url: str | None = None
    preview_eh_glb_url: str | None = None


class MandatorySlotStatus(BaseModel):
    slot: str
    label: str
    present: bool
    matched_files: list[str] = Field(default_factory=list)


class PackageFileItem(BaseModel):
    name: str
    size_bytes: int
    modified_at: str
    extension: str
    download_url: str


class SignoffRecord(BaseModel):
    pkg: str
    version: str
    approver_name: str
    approver_role: str
    comment: str = ""
    approved_at: str


class PackageSummary(BaseModel):
    pkg: str
    title: str
    recommended_first: bool = False
    traffic_light: Literal["green", "amber", "red", "empty"]
    status_label: str
    current_version: str | None = None
    approved_version: str | None = None
    draft_version: str | None = None
    mandatory_slots: list[MandatorySlotStatus]
    completeness_pct: int
    files: list[PackageFileItem]
    archived_versions: list[str] = Field(default_factory=list)
    latest_signoff: SignoffRecord | None = None
    qr_status_url: str | None = None
    qr_data_uri: str | None = None


class BomVerifyResponse(BaseModel):
    file: str
    ok: bool
    checked_sheets: list[str]
    sum_formula_count: int
    errors: list[str]


class BuildPackageRequest(BaseModel):
    version: str = Field(..., pattern=r"^v[0-9]+\.[0-9]+(?:\.[0-9]+)?$")
    approved: bool = False


class ApprovePackageRequest(BaseModel):
    version: str = Field(..., pattern=r"^v[0-9]+\.[0-9]+(?:\.[0-9]+)?$")
    approver_name: str = Field(..., min_length=2)
    approver_role: str = Field(..., min_length=2)
    comment: str = ""
    confirmed: bool = False


class RfcItem(BaseModel):
    id: str
    title: str
    description: str
    origin_domain: DomainCode
    affected_domains: list[DomainCode]
    red_zone: bool = False
    status: Literal["open", "approved", "rejected", "resolved"] = "open"
    author: str
    photo_url: str | None = None
    created_at: str
    updated_at: str


class UpdateRfcStatusRequest(BaseModel):
    status: Literal["open", "approved", "rejected", "resolved"]


class QrStatusResponse(BaseModel):
    pkg: str
    version: str
    traffic_light: Literal["green", "amber", "red"]
    headline: str
    message: str
    current_approved_version: str | None = None
    current_draft_version: str | None = None
    signoff: SignoffRecord | None = None
    latest_pdf_url: str | None = None
