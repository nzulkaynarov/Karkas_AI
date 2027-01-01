"""Pydantic v2 models for Karkas Desk API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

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
    wireviz_available: bool = False
    ai_provider: str = "local_ollama"
    active_jobs: int = 0


class PassportField(BaseModel):
    """One field of the passport as the screen draws it (the list of fields is data)."""

    key: str
    label: str
    group: str
    kind: str  # text, long, number, class
    unit: str = ""
    required: bool = False
    hint: str = ""
    value: str = ""
    #: Where the value comes from: a measure, a calculation, the owner's words.
    note: str = ""
    unfilled: bool = False


class PassportValue(BaseModel):
    value: str = ""
    note: str = ""


class PassportValuesRequest(BaseModel):
    """The passport saved by fields: only the fields given change."""

    values: dict[str, PassportValue]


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
    object_class: str = ""
    area_m2: str = ""
    floors: str = ""
    height_m: str = ""
    tbd_fields: list[str] = Field(default_factory=list)
    raw_markdown: str = ""
    #: Every field of the passport in its order, for the form.
    fields: list[PassportField] = Field(default_factory=list)
    #: The values are kept by fields; false: still read from the markdown.
    by_fields: bool = False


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
    area_m2: str = Field(default="[TBD]")
    floors: str = Field(default="[TBD]")
    height_m: str = Field(default="[TBD]")


class ObjectClassOption(BaseModel):
    key: str
    name: str
    #: A class without a template cannot be chosen yet.
    available: bool


class ObjectClassView(BaseModel):
    """The class of object: proposed by calculation from the passport, confirmed by a person."""

    confirmed: str | None = None
    confirmed_name: str = ""
    proposed: str | None = None
    proposed_name: str = ""
    reason: str = ""
    options: list[ObjectClassOption] = Field(default_factory=list)
    can_change: bool = False


class ObjectClassRequest(BaseModel):
    object_class: str = Field(..., min_length=1)


class IntakeFileItem(BaseModel):
    category: Literal["inputs_measurements", "site_photos", "equipment_datasheets"]
    name: str
    size_bytes: int
    modified_at: str
    extension: str
    download_url: str
    cad_importable: bool = False


class BaseReturnCheck(BaseModel):
    ok: bool
    text: str


class BaseReturnRow(BaseModel):
    """A row of the table of sizes a change of the returned file would rewrite."""

    record: str
    field: str
    was: str
    now: str


class BaseReturnChange(BaseModel):
    name: str
    title: str
    lines: list[str]
    table: list[BaseReturnRow]
    #: A window the table does not have yet, written only when the person confirms it.
    new_opening: list[BaseReturnRow] = []
    needs: list[str]


class BaseReturnRoomSize(BaseModel):
    x: int
    y: int
    area_m2: float


class BaseReturnRoom(BaseModel):
    number: int
    name: str
    was: BaseReturnRoomSize
    now: BaseReturnRoomSize


class BaseReturnMissing(BaseModel):
    name: str
    kind: str


class BaseReturnOutside(BaseModel):
    name: str
    count: int


class BaseReturnDerived(BaseModel):
    openings: int
    spaces: int


class BaseReturnPlotChange(BaseModel):
    name: str
    #: Building and group in the owner's own words.
    place: str
    lines: list[str] = Field(default_factory=list)


class BaseReturnPlotNames(BaseModel):
    """The owner's words for an object; empty where the former ones stay."""

    name: str
    place: str


class BaseReturnPlotName(BaseReturnPlotChange):
    edit: BaseReturnPlotNames


class BaseReturnPlotNew(BaseModel):
    """An object the file was not given out with; comes into the base only by its name."""

    name: str
    size: list[int]


class BaseReturnPlot(BaseModel):
    """What changed around the house: other buildings, the yard, the fences."""

    objects: int
    changes: list[BaseReturnPlotChange]
    #: Objects the owner renamed or moved to another group.
    names: list[BaseReturnPlotName] = Field(default_factory=list)
    missing: list[BaseReturnPlotChange]
    new: list[BaseReturnPlotNew]


class BaseReturnApplied(BaseModel):
    at: str
    by: str
    rows: list[BaseReturnRow]
    #: Edits written into the model of the plot: other buildings, the yard, the fences.
    plot_edits: int = 0


class BaseReturnView(BaseModel):
    """A base file returned from a person's editor and its difference from the base."""

    #: When and by whom its rows went into the table of sizes; None until then.
    applied: BaseReturnApplied | None = None
    number: int
    file: str
    by: str
    at: str
    sha256: str
    base_sha256: str
    #: False when the base has changed since: the difference is against an earlier base.
    base_current: bool
    checks: list[BaseReturnCheck]
    changes: list[BaseReturnChange]
    rooms: list[BaseReturnRoom]
    table_note: str = ""
    missing: list[BaseReturnMissing]
    derived_absent: BaseReturnDerived
    outside: list[BaseReturnOutside]
    #: The rest of the plot, when the file holds it; None in returns kept before it was read.
    plot: BaseReturnPlot | None = None
    file_url: str


class WorkFile(BaseModel):
    name: str
    url: str
    #: Opens in the browser (a PDF to look at) instead of going into a person's program.
    view: bool = False


class ReturnPart(BaseModel):
    """One part of a difference: its title and its lines in plain words."""

    key: str
    title: str
    lines: list[str]


class ReturnDecision(BaseModel):
    by: str
    at: str


class ReturnChoices(BaseModel):
    """What may be added to the edit, each only on the word of the one who leads the object."""

    #: Electrics: the drawing lacks points the table has; they go only when asked.
    remove_missing: bool = False
    #: Base: windows proposed for holes nothing fills.
    windows: bool = False
    #: Base: unknown objects, taken by name.
    new: list[str] = Field(default_factory=list)
    #: Base: how many objects of the plot the file does not have.
    missing: int = 0


class WorkReturn(BaseModel):
    """Files a person returned for a section, with what they change; nothing is written yet."""

    section: str
    number: int
    by: str
    at: str
    files: list[WorkFile]
    parts: list[ReturnPart]
    choices: ReturnChoices
    #: Empty when the edit can be written in; otherwise why not, in plain words.
    blocked: str = ""
    applied: ReturnDecision | None = None
    dismissed: ReturnDecision | None = None


class WorkSection(BaseModel):
    """A part of the object's package: the files to work with and what came back."""

    key: str
    title: str
    note: str
    files: list[WorkFile]
    #: File types a return is made of; empty while the section has no files yet.
    accepts: list[str] = Field(default_factory=list)
    #: Whether a return may hold several files (a table and a drawing).
    several: bool = False
    #: Whether writing a return in rebuilds a contractor's package (else the sheets alone).
    package: bool = True
    #: The latest return nobody has decided on yet.
    waiting: WorkReturn | None = None
    #: The latest return written in.
    last_applied: WorkReturn | None = None
    #: For the page of the standard: who leads the part, what comes back, what code makes.
    leads: str = ""
    returns: str = ""
    makes: str = ""
    #: The layers of the part's drawing; empty for a part without one.
    layers: list[str] = Field(default_factory=list)
    #: The object of the plot a section lies over; empty for a part of the house.
    object: str = ""


class WorkFilesView(BaseModel):
    sections: list[WorkSection]
    #: The layers of the plan of the house under every part's drawing.
    base_layers: list[str] = Field(default_factory=list)
    #: The columns of a table of points, in their order.
    columns: list[str] = Field(default_factory=list)
    #: Why a record of a section kept as data is not a section now, for the one who edits it.
    refused: list[str] = Field(default_factory=list)


class OwnPortal(BaseModel):
    """The portal of an object led apart: its name, code and the ports it answers on."""

    name: str
    code: str = ""
    http: int
    https: int


class PlotObject(BaseModel):
    """An object of the plot: a zone that waits for its file, or one detailed in a file."""

    name: str
    #: `zone` while only a volume marks its place, `object` once its author's file stands.
    kind: str
    note: str
    #: When it came into the model of the plot, and when its present file did; empty for a zone.
    since: str = ""
    file_at: str = ""
    files: list[WorkFile] = Field(default_factory=list)
    #: The latest return nobody has decided on yet.
    waiting: WorkReturn | None = None
    #: Where its sections, packages and releases are led, when it is an object of its own.
    own: OwnPortal | None = None


class PlotObjectsView(BaseModel):
    objects: list[PlotObject]
    #: Why the list is empty, in plain words.
    note: str = ""


class PlotTarget(BaseModel):
    """A building of the plot to look at, by its box in mm of the plot's frame."""

    name: str
    #: West, south, bottom, east, north, top.
    box: list[int]


class PlotScene(BaseModel):
    """The model of the whole plot to turn on the page, for the team."""

    #: None until the plot is built for the first time.
    model_url: str | None = None
    built_at: str = ""
    targets: list[PlotTarget] = Field(default_factory=list)
    #: The boxes of what else stands on the plot and may hide a building from the camera.
    around: list[list[int]] = Field(default_factory=list)


class ObjectApplyRequest(BaseModel):
    # Base Geometry Lock: the edit rewrites the model of the plot in 01_BASE_GEOMETRY.
    confirm_base_geometry: bool = False
    #: Things of the file's setting to take into the plot, by name.
    new: list[str] = Field(default_factory=list)
    remove_missing: bool = False


class ReleaseRequest(BaseModel):
    note: str = Field(default="", max_length=300)


class HandedRequest(BaseModel):
    """An album of a release that went to the one it is made for."""

    album: str = Field(max_length=64)
    release: int = Field(ge=1)


class SectionApplyRequest(BaseModel):
    remove_missing: bool = False


class BaseApplyRequest(BaseModel):
    # Base Geometry Lock: the edit rewrites 01_BASE_GEOMETRY.
    confirm_base_geometry: bool = False
    windows: bool = False
    new: list[str] = Field(default_factory=list)
    remove_missing: bool = False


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
    #: Site-wide artifacts built from other versions of the base models (to rebuild).
    stale_artifacts: list[str] = Field(default_factory=list)
    #: The house's own file among the files for work, where the house came as its author's
    #: file; empty for a house built from the table of sizes.
    house_file: str = ""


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
    # Decision Р14: the one who leads the object admits a draft; an outside party signs it.
    admitted_version: str | None = None
    admitted_by: str | None = None
    admitted_at: str | None = None
    signed_version: str | None = None
    signed_by: list[str] = Field(default_factory=list)
    signed_at: str | None = None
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


class AdmitPackageRequest(BaseModel):
    """The one who leads the object admits the current draft for the outside signature."""

    version: str = Field(..., pattern=r"^v[0-9]+\.[0-9]+(?:\.[0-9]+)?$")
    confirmed: bool = False


class RfcItem(BaseModel):
    id: str
    title: str
    description: str
    origin_domain: DomainCode
    affected_domains: list[DomainCode]
    red_zone: bool = False
    status: Literal["open", "proposed", "rejected", "resolved"] = "open"
    author: str
    photo_url: str | None = None
    created_at: str
    updated_at: str


class UpdateRfcStatusRequest(BaseModel):
    # "approved" is the old name of "proposed", kept for old clients.
    status: Literal["open", "proposed", "approved", "rejected", "resolved"]


# --- Location-bound issues (BCF-like topics) ------------------------------------------

IssueStatus = Literal["open", "proposed", "fixed", "resolved", "rejected"]
#: An issue still in work: open, with a proposal on decision, or fixed and waiting for check.
ACTIVE_ISSUE_STATUSES = ("open", "proposed", "fixed")
IssueEventKind = Literal["created", "comment", "ball", "status", "proposal", "decision"]
ProposalStatus = Literal["pending", "returned", "rejected", "applying", "applied", "failed"]
ProposalField = Literal["width_mm", "height_mm", "sill_mm"]


Vec3 = Annotated[list[float], Field(min_length=3, max_length=3)]


class SceneCamera(BaseModel):
    """A 3D view in the furnish editor's frame (metres, y up), as `camera-controls:apply-pose`."""

    position: Vec3
    target: Vec3
    fov: float | None = Field(default=None, gt=0, lt=180)
    projection: Literal["perspective", "orthographic"] = "perspective"


class SceneTarget(BaseModel):
    """An element pointed at in the 3D scene (editor node id, kind and readable name)."""

    id: str = Field(max_length=120)
    type: str = Field(max_length=60)
    name: str = Field(default="", max_length=200)


class IssueScenePoint(BaseModel):
    """A point in the furnish 3D scene where an issue was raised, and the view it was seen from."""

    point: Vec3 | None = None
    camera: SceneCamera
    targets: list[SceneTarget] = Field(default_factory=list, max_length=24)
    variant: str | None = Field(default=None, max_length=60)


class IssueLocation(BaseModel):
    """Where an issue lives: a room, an element mark, a plan point and/or a sheet point."""

    room_num: int | None = None
    element_mark: str | None = None
    plan_x_mm: float | None = None
    plan_y_mm: float | None = None
    sheet_pkg: str | None = None
    sheet_file: str | None = None
    sheet_page: int | None = None
    sheet_x: float | None = Field(default=None, ge=0.0, le=1.0)
    sheet_y: float | None = Field(default=None, ge=0.0, le=1.0)
    #: A pin in the furnish 3D scene, with the view to reopen it from.
    scene: IssueScenePoint | None = None


class IssueAttachment(BaseModel):
    id: int
    url: str
    original_name: str
    content_type: str


class IssueEvent(BaseModel):
    id: int
    kind: IssueEventKind
    author_name: str
    author_role: str
    body: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    attachments: list[IssueAttachment] = Field(default_factory=list)
    created_at: str


class IssueParty(BaseModel):
    """Someone an issue can wait on: a portal role or a project discipline."""

    key: str
    label: str


class IssueSummary(BaseModel):
    id: int
    number: str
    title: str
    status: IssueStatus
    location: IssueLocation
    ball: IssueParty | None = None
    ball_is_mine: bool = False
    author_name: str
    origin_domain: DomainCode
    affected_domains: list[DomainCode] = Field(default_factory=list)
    red_zone: bool = False
    blocks_work: bool = False
    # Э3: by when, overdue, and whether it touches the price or the schedule.
    due_date: str | None = None
    overdue: bool = False
    affects_price: bool = False
    affects_time: bool = False
    #: Э2: the viewer may close it (its author or the one who leads the object).
    can_close: bool = False
    proposal_id: str | None = None
    resolved_versions: list[str] = Field(default_factory=list)
    comment_count: int = 0
    attachment_count: int = 0
    has_proposal: bool = False
    took_part: bool = False  # the viewer opened it or wrote in it
    created_at: str
    updated_at: str


class ProposalChange(BaseModel):
    field: ProposalField
    label: str
    before: float
    after: float


class IssueProposal(BaseModel):
    """A "было → станет" change attached to an issue; nothing is written until accepted."""

    id: int
    kind: Literal["update_opening"]
    element_mark: str
    record_id: str
    changes: list[ProposalChange]
    impacts: list[str] = Field(default_factory=list)
    red_zone_note: str = ""
    note: str = ""
    author_name: str
    author_role: Literal["guest", "foreman", "gip"]
    status: ProposalStatus
    job_id: str | None = None
    error: str = ""
    created_at: str
    decided_at: str | None = None
    decided_by: str | None = None
    ai_summary: str = ""
    ai_summary_at: str | None = None
    ai_summary_wait: str = ""  # why the ИИ-ГИП's summary is not ready (gateway down…)
    ai_summary_working: bool = False


class ProposalImpactRow(BaseModel):
    """One line of «Что изменится»: what is touched, whose section, what happens to it."""

    what: str
    domain: str
    effect: str
    needs_signature: bool = False


class ProposalEffect(BaseModel):
    """What accepting a proposal would change, counted by a trial recalculation (nothing saved)."""

    rows: list[ProposalImpactRow]
    budget_delta_usd: float | None = None
    budget_delta_with_reserve_usd: float | None = None
    budget_basis: str = ""
    schedule_days: int | None = None
    schedule_note: str = ""
    packages: list[str] = Field(default_factory=list)
    packages_issued: int = 0
    size_now: str = ""
    size_source: str = ""
    element_label: str = ""


class IssueDetail(IssueSummary):
    description: str = ""
    participants: list[IssueParty] = Field(default_factory=list)
    events: list[IssueEvent] = Field(default_factory=list)
    proposals: list[IssueProposal] = Field(default_factory=list)


class CreateProposalRequest(BaseModel):
    element_mark: str = Field(..., min_length=1, max_length=32)
    width_mm: float | None = Field(default=None, gt=0)
    height_mm: float | None = Field(default=None, gt=0)
    sill_mm: float | None = Field(default=None, ge=0)
    note: str = Field(default="", max_length=4000)


class AssistantProposalDraft(BaseModel):
    """A proposal the assistant read from an issue's text: shown in the form, not stored."""

    element_mark: str
    width_mm: float | None = None
    height_mm: float | None = None
    sill_mm: float | None = None
    changes: list[ProposalChange]
    source: Literal["llm", "rules"]
    model: str | None = None


class ProposalDecisionRequest(BaseModel):
    decision: Literal["accept", "return", "reject"]
    note: str = Field(default="", max_length=4000)
    # Accepting an opening change rebuilds 01_BASE_GEOMETRY (Base Geometry Lock).
    confirm_base_geometry: bool = False


class UpdateIssueRequest(BaseModel):
    status: IssueStatus | None = None
    ball: str | None = Field(default=None, description="Party key, e.g. 'role:gip'.")
    note: str = ""
    #: YYYY-MM-DD; "" clears it; None leaves it as it is.
    due_date: str | None = None
    affects_price: bool | None = None
    affects_time: bool | None = None


class QrStatusResponse(BaseModel):
    pkg: str
    title: str = ""
    version: str
    traffic_light: Literal["green", "amber", "red"]
    headline: str
    message: str
    current_approved_version: str | None = None
    current_draft_version: str | None = None
    signoff: SignoffRecord | None = None
    latest_pdf_url: str | None = None


class JobRecord(BaseModel):
    id: str
    kind: str
    title: str
    status: Literal["queued", "waiting_resources", "running", "succeeded", "failed"]
    # cpu: FreeCAD, Cycles, PDF; gpu: EEVEE renders (share the card with the local model)
    resource: Literal["cpu", "gpu"] = "cpu"
    # Place in the line while queued (1 = next), otherwise empty
    queue_position: int | None = None
    progress_pct: int = 0
    step_message: str = ""
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: str
    updated_at: str


class RebuildJobRequest(BaseModel):
    target: Literal["all_eh", "packages_only"] = "all_eh"
    # Base Geometry Lock: a full rebuild rewrites 01_BASE_GEOMETRY/dream_home.ifc.
    confirm_base_geometry: bool = False


class EhOpeningItem(BaseModel):
    record_id: str
    element_name: str | None = None
    mark: str
    wall_id: str
    room_nums: list[int] = Field(default_factory=list)
    fill_kind: str
    offset_mm: float
    width_mm: float
    height_mm: float
    sill_mm: float
    status: str
    source: str
    note: str = ""


class EhSectionResponse(BaseModel):
    bounds_mm: list[float]
    wall_polys: list[dict[str, Any]]
    openings: list[dict[str, Any]]
    # openings with no window or door (open passages): name, wall, bbox
    passages: list[dict[str, Any]] = Field(default_factory=list)
    # a house of several storeys lies on the plan storey beside storey: text, x, y of each name
    captions: list[dict[str, Any]] = Field(default_factory=list)
    rooms: list[dict[str, Any]]
    opening_records: list[EhOpeningItem]
    status_summary: dict[str, int] = Field(default_factory=dict)


class WireVizDiagramItem(BaseModel):
    stem: str
    # The contractor package the harness is drawn for (shown on that package's page).
    pkg: str
    title: str
    yaml_name: str
    svg_url: str | None = None
    bom_rows: list[dict[str, str]] = Field(default_factory=list)
    error: str | None = None


class SectionCut(BaseModel):
    """The editor's section plane: `position` in metres along `axis` (y up)."""

    enabled: bool = False
    axis: Literal["x", "y", "z"] = "y"
    position: float = Field(default=0.0, ge=-1000, le=1000)
    flipped: bool = False


class FurnishPhoto(BaseModel):
    """A realistic photo of the Pascal model rendered by Blender (D05 draft)."""

    id: str
    variant: str
    quality: Literal["fast", "high"]
    requested_by: str
    requested_at: str
    status: Literal["queued", "rendering", "done", "failed"]
    resolution: dict[str, int]
    render_seconds: float | None = None
    engine: str | None = None
    error: str | None = None
    job_id: str | None = None


class AiStatusResponse(BaseModel):
    provider: str
    model: str
    litellm_base_url: str
    ollama_base_url: str
    langfuse_enabled: bool
    concurrency_limit: int
    # The gateway key is set: work, heavy and fast instructions can run
    gateway_ready: bool = False
    # Kind of instruction → gateway model name (reference, work, heavy, fast)
    model_classes: dict[str, str] = Field(default_factory=dict)
    # The port the portal also answers on by https; a page gets a microphone only there
    https_port: int | None = None
    # Requests to models in flight and waiting for a free lane right now
    in_flight: int = 0
    waiting: int = 0


class AiProposalDiff(BaseModel):
    field: str
    target: str
    before: str
    after: str


class AiProposal(BaseModel):
    proposal_id: str
    action_type: Literal[
        "update_opening",
        "update_circuit",
        "update_mep",
        "update_fabrication",
        "create_rfc",
        "rebuild_packages",
    ]
    title: str
    summary_ru: str
    affected_domains: list[DomainCode] = Field(default_factory=list)
    red_zone: bool = False
    diffs: list[AiProposalDiff] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)
    applied: bool = False


class AiChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    #: The edits this answer kept as returns: the next answer is told what became of them.
    returns: list[int] = Field(default_factory=list)


class AiChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    history: list[AiChatMessage] = Field(default_factory=list)
    session_id: str | None = None


class AiKeptEdit(BaseModel):
    """An edit the ИИ-ГИП kept as a return of a section: it waits for the ГИП."""

    number: int
    section: str
    title: str
    by: str
    parts: list[dict[str, Any]] = Field(default_factory=list)  # key, title, lines


class AiChatResponse(BaseModel):
    reply: str
    provider: str
    model: str
    proposals: list[AiProposal] = Field(default_factory=list)
    llm_used: bool = False
    looked: list[str] = Field(default_factory=list)  # what of the portal's data it read
    returns: list[AiKeptEdit] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)  # what to know of the attached files
    kept: list[str] = Field(default_factory=list)  # the files the talk holds, by name
    seconds: float = 0.0


class AiApplyResponse(BaseModel):
    proposal_id: str
    applied: bool
    message: str
    diffs: list[dict[str, Any]] = Field(default_factory=list)
    job: JobRecord | None = None
    rfc: RfcItem | None = None
    issue_id: int | None = None  # a size change from the talk becomes this issue


class RoomPlanWallSummary(BaseModel):
    identifier: str
    length_mm: float
    height_mm: float
    thickness_mm: float
    confidence: str = "medium"


class RoomPlanOpeningMatch(BaseModel):
    scan_id: str
    kind: Literal["window", "door", "opening"]
    matched_record_id: str | None = None
    matched_mark: str | None = None
    element_name: str | None = None
    before_width_mm: float | None = None
    after_width_mm: float
    delta_width_mm: float | None = None
    before_height_mm: float | None = None
    after_height_mm: float
    delta_height_mm: float | None = None
    before_sill_mm: float | None = None
    after_sill_mm: float
    delta_sill_mm: float | None = None
    confidence: str = "medium"
    warning: str = ""


class RoomPlanPuzzleReport(BaseModel):
    scan_id: str
    filename: str
    room_num: int | None = None
    walls_count: int
    walls: list[RoomPlanWallSummary] = Field(default_factory=list)
    matches: list[RoomPlanOpeningMatch] = Field(default_factory=list)
    usdz_saved_name: str | None = None
    poka_yoke_notice: str
    created_at: str
    # Bundled demo fixture (never a real survey of the object).
    demo: bool = False
    # Set once the scan has been applied to the base geometry and the rebuild succeeded.
    applied_at: str | None = None
    # Set when the ГИП decides not to apply the scan (it then leaves the Today queue).
    dismissed_at: str | None = None


ActivityKind = Literal["package", "geometry", "scan", "issue"]


class ActivityItem(BaseModel):
    """One entry of the "Что изменилось" feed, built from existing records only."""

    kind: ActivityKind
    title: str
    detail: str = ""
    at: str
    link: str | None = None


class RoomPlanApplyRequest(BaseModel):
    selected_elements: list[str] | None = None
    # Base Geometry Lock: applying a scan rebuilds 01_BASE_GEOMETRY/dream_home.ifc.
    confirm_base_geometry: bool = False


class AiApplyRequest(BaseModel):
    # Required for proposals that change EH openings (rebuilds base geometry).
    confirm_base_geometry: bool = False


class LoginRequest(BaseModel):
    token: str = Field(..., min_length=1, max_length=512)


class AuthMeResponse(BaseModel):
    name: str
    role: Literal["guest", "foreman", "gip"]
    role_label: str
    auth_enabled: bool = True
    # A team member signed in by a personal link: their party (member:<id>).
    party: str | None = None
    # Their access level key (lead, section, reviewer, executor), None for .env tokens.
    access: str | None = None


class BomCell(BaseModel):
    value: Any = None
    display: str = ""
    has_formula: bool = False


class BomSheetPreview(BaseModel):
    name: str
    headers: list[str]
    rows: list[list[BomCell]]
    row_count: int


class BomPreviewResponse(BaseModel):
    pkg: str
    file: str
    sheets: list[BomSheetPreview] = Field(default_factory=list)
    error: str | None = None


class RevisionFileDiff(BaseModel):
    slot: str
    current_file: str
    previous_file: str | None = None
    current_size_bytes: int
    previous_size_bytes: int | None = None
    current_pages: int = 0
    previous_pages: int | None = None
    added_lines: list[str] = Field(default_factory=list)
    removed_lines: list[str] = Field(default_factory=list)


class RevisionDiffResponse(BaseModel):
    pkg: str
    current_version: str | None = None
    previous_version: str | None = None
    files: list[RevisionFileDiff] = Field(default_factory=list)
    pdf2takeoff_cli_hint: str = ""


class DatasheetSearchResult(BaseModel):
    source: Literal["paperless", "docling_bge_m3", "local"]
    title: str
    path_or_url: str
    snippet: str
    score: float = 0.0


class DatasheetSearchResponse(BaseModel):
    query: str
    backend: Literal["paperless", "docling_bge_m3", "local"]
    results: list[DatasheetSearchResult] = Field(default_factory=list)


class VisualRenderItem(BaseModel):
    id: str
    filename: str
    title: str
    subtitle: str
    resolution: str = "1920x1080"
    size_bytes: int = 0
    image_url: str


class FieldVoiceRfcRequest(BaseModel):
    transcript: str = Field(..., min_length=2)
    author: str = Field(default="Мастер (Telegram / голос)")
    origin_domain: DomainCode = "D01_Architecture_Layout"
    affected_domains: list[DomainCode] = Field(default_factory=list)
    red_zone: bool = False
    photo_url: str | None = None


class MasterBudgetPackageRow(BaseModel):
    pkg: str
    title: str
    version: str | None = None
    completeness_pct: int = 0
    status_label: str = ""
    phase1_usd: float = 0.0
    phase2_usd: float = 0.0
    total_usd: float = 0.0
    risk_note: str = ""


class MasterBudgetResponse(BaseModel):
    object_name: str = "KRK-001"
    generated_at: str = ""
    contingency_pct: int = 15
    packages_complete: int = 0
    packages_total: int = 4
    subtotal_phase1_usd: float = 0.0
    subtotal_phase2_usd: float = 0.0
    subtotal_usd: float = 0.0
    reserve_phase1_usd: float = 0.0
    reserve_phase2_usd: float = 0.0
    reserve_usd: float = 0.0
    grand_total_phase1_usd: float = 0.0
    grand_total_phase2_usd: float = 0.0
    grand_total_usd: float = 0.0
    pkg04_excluded_openings_usd: float = 0.0
    xlsx_file: str = "Master_Budget_KRK001.xlsx"
    packages: list[MasterBudgetPackageRow] = Field(default_factory=list)
    # The estimate accuracy class (plan package 3.6): it stands next to every sum.
    accuracy_class: int | None = None
    accuracy_range: str = ""
    accuracy_basis: str = ""


# --- Assignments: task → inputs → work → result → check → approval ---------------------

# "approval" waits for admission (step 6), "approved" is admitted, "signing" waits for the
# outside signature (step 8), "signed" is signed. Internal work ends at "approved".
TaskState = Literal["inputs", "work", "check_failed", "approval", "approved", "signing", "signed"]


class TaskParty(BaseModel):
    """Who an assignment can be issued to or approved by."""

    key: str
    label: str


class TaskInputState(BaseModel):
    """One input of an assignment: what it is, its version now and the one received."""

    key: str
    kind: str
    ref: str | None = None
    label: str
    version: str | None = None
    confirmed_version: str | None = None
    changed: bool = False
    link: str | None = None


class TaskCheck(BaseModel):
    """One check run by calculation on a handed-in result."""

    key: str
    label: str
    ok: bool
    detail: str = ""


class TaskResultFile(BaseModel):
    name: str
    size: int
    url: str


class TaskSignature(BaseModel):
    """An outside party's decision on a result version: signed, or returned with notes."""

    signer: str
    signer_label: str
    signer_name: str
    decision: Literal["signed", "returned"]
    note: str = ""
    entered_by: str
    #: «Подписал в портале» or who entered it for the signer, how and when it came.
    how: str
    #: Nobody in the team signs as this party: the ГИП decided for it, and the record says so.
    stand_in: bool = False
    proof: list[TaskResultFile] = Field(default_factory=list)
    at: str


class TaskResult(BaseModel):
    """A version of an assignment's result: who made it, who entered it, who admitted it
    (``approved_by``) and who signed it from outside."""

    version: int
    note: str = ""
    made_by: str
    entered_by: str
    how: str
    files: list[TaskResultFile] = Field(default_factory=list)
    checks: list[TaskCheck] = Field(default_factory=list)
    status: Literal["submitted", "approved", "returned", "superseded"]
    return_note: str = ""
    submitted_at: str
    approved_by: str | None = None
    approved_at: str | None = None
    # The section nobody answered for, when the ГИП both entered and admitted its result.
    absent_section: str | None = None
    signature: TaskSignature | None = None


class TaskEvent(BaseModel):
    id: int
    kind: str
    author_name: str
    author_role: str
    body: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class TaskSummary(BaseModel):
    id: int
    title: str
    domain: str
    domain_label: str
    stage: str
    stage_label: str
    template_key: str | None = None
    assignee: TaskParty
    approver: TaskParty
    state: TaskState
    state_label: str
    step: int = Field(description="Index of the current step from 0; equal to steps when done.")
    #: 8 for work signed from outside, 6 for internal work (it ends at the internal check).
    steps: int = 8
    #: Who signs step 8: a signer key of the object template, "stage" or "none".
    signed_by: str = "stage"
    signed_by_label: str = ""
    due_date: str | None = None
    ball: TaskParty | None = None
    my_turn: bool = False
    latest_version: int | None = None
    #: Э7: the reason the latest version was returned, while it is being redone.
    rework_note: str = ""
    updated_at: str


class TaskRework(BaseModel):
    task_id: int
    title: str
    version: int
    reason: str


class TaskMetrics(BaseModel):
    """Э7: how long admission takes and what went back for rework (for a stage or all)."""

    decided: int = 0
    admission_avg_hours: float | None = None
    results: int = 0
    reworked: int = 0
    reworks: list[TaskRework] = Field(default_factory=list)


class TaskDetail(TaskSummary):
    ai_class: str | None = None  # kind of instruction, for the ИИ-ГИП's assignments
    ai_working: bool = False  # the ИИ-ГИП is preparing a version right now
    brief: str = ""
    issued_by: str
    work_hint: str = ""
    work_link: str = ""
    #: The norm that requires this work (plan package 3.9): its text, its reference or
    #: «Нужно проверить по нормам» while nobody checked it.
    norm_text: str = ""
    norm_ref: str = ""
    norm_checked: bool = False
    inputs: list[TaskInputState] = Field(default_factory=list)
    inputs_confirmed_at: str | None = None
    inputs_confirmed_by: str | None = None
    check_names: list[str] = Field(default_factory=list)
    results: list[TaskResult] = Field(default_factory=list)
    events: list[TaskEvent] = Field(default_factory=list)
    can_confirm_inputs: bool = False
    can_submit: bool = False
    can_decide: bool = False
    # The assignee does not work in the portal and this person enters for them (2.8).
    can_enter_for: bool = False
    # A design assignment: its result is a view of every room (plan package 2.9).
    views_required: bool = False
    # Step 8: this person signs for the outside party, under their own sign-in.
    can_sign: bool = False
    # Step 8: this person enters the outside party's signature for them, with proof.
    can_enter_signature: bool = False
    # Step 8: nobody in the team signs as the party, so this person (the ГИП) decides for it.
    can_stand_in: bool = False
    # Who signs, by name, when the object's team says it (a member who signs as that party).
    signer_name: str | None = None


class TaskInputSpec(BaseModel):
    kind: str
    ref: str | None = None


class TaskCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    brief: str = ""
    domain: str
    stage: str
    assignee: str
    approver: str = "role:gip"
    due_date: str | None = None
    inputs: list[TaskInputSpec] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=lambda: ["result_files", "inputs_current"])
    signed_by: str = "stage"


class TaskStageInfo(BaseModel):
    """A stage of the object template and its assignments."""

    key: str
    name: str
    template_tasks: int = 0
    issued: int = 0
    approved: int = 0
    not_issued: list[str] = Field(default_factory=list)


class TaskBoard(BaseModel):
    """Everything the Tasks page needs: template stages, parties, inputs and checks to pick."""

    template_name: str
    stages: list[TaskStageInfo]
    parties: list[TaskParty]
    #: Who can sign an assignment's result (step 8): with the stage, an outside party, nobody.
    signers: list[TaskParty] = Field(default_factory=list)
    input_kinds: list[TaskInputState]
    checks: list[TaskCheck]


class ApprovedResult(BaseModel):
    """An approved result in the object's documents."""

    task_id: int
    task_title: str
    domain_label: str
    version: int
    made_by: str
    entered_by: str
    how: str
    approved_by: str
    approved_at: str
    absent_section: str | None = None
    files: list[TaskResultFile] = Field(default_factory=list)
    signed_by_name: str | None = None
    signed_by_label: str | None = None
    # The ГИП decided for a party without a person: never shown as its signature.
    signed_stand_in: bool = False


class AiInstructRequest(BaseModel):
    """An instruction to the ИИ-ГИП: free text, or a frequent one from the object template."""

    text: str = Field(default="", max_length=4000)
    key: str | None = None


class AiDeskItem(BaseModel):
    """One instruction on the ИИ-ГИП desk."""

    id: int
    title: str
    issued_by: str
    state: TaskState
    state_label: str
    class_label: str
    excerpt: str = ""
    checks_ok: bool | None = None
    decided_by: str | None = None
    decision: Literal["approved", "returned"] | None = None
    waiting_reason: str = ""
    working: bool = False
    my_turn: bool = False
    updated_at: str


class AiClassStat(BaseModel):
    """Decisions on the ИИ-ГИП's results by kind of instruction."""

    ai_class: str
    label: str
    decided: int = 0
    returned: int = 0


class AiQuickInstruction(BaseModel):
    key: str
    title: str
    class_label: str


class AiDesk(BaseModel):
    """The ИИ-ГИП's desk: what waits for approval, what is in work, what was done."""

    stage_label: str
    waiting: list[AiDeskItem]
    working: list[AiDeskItem]
    done: list[AiDeskItem]
    waiting_oldest_at: str | None = None
    done_week: int = 0
    decided: int = 0
    returned: int = 0
    classes: list[AiClassStat]
    quick: list[AiQuickInstruction]
    gateway_ready: bool


# --- The object's stage and the gates to leave it (plan package 2.13) ---------------------


class StageGateLink(BaseModel):
    label: str
    to: str


class StageGate(BaseModel):
    """One condition to leave the stage, checked by code; links lead to what fails it."""

    key: str
    title: str
    state: Literal["ok", "wait", "sign"]
    detail: str = ""
    links: list[StageGateLink] = Field(default_factory=list)


class ObjectStageStep(BaseModel):
    key: str
    name: str
    state: Literal["done", "current", "next"]
    #: From 0, as in the reference process (docs/PROCESS.md).
    number: int = 0
    #: What the stage must produce.
    outcome: str = ""
    #: The outside parties who sign the stage result (the firm never signs its own).
    signers: list[str] = Field(default_factory=list)
    #: What the portal hands them.
    package: list[str] = Field(default_factory=list)


class ObjectStageEvent(BaseModel):
    stage: str
    stage_name: str
    from_stage: str | None = None
    by_name: str
    note: str = ""
    at: str


class ObjectStage(BaseModel):
    """Where the object is, what it takes to move on, and who may move it."""

    stages: list[ObjectStageStep]
    current: str
    current_name: str
    next: str | None = None
    next_name: str | None = None
    gates: list[StageGate] = Field(default_factory=list)
    #: Every gate but the outside signature holds: the package can go for signing.
    can_send: bool = False
    #: This person sends the stage package (the one who leads the object).
    can_change: bool = False
    history: list[ObjectStageEvent] = Field(default_factory=list)


class StagePackageFile(BaseModel):
    name: str
    size: int
    sha256: str
    url: str | None = None


class StagePackagePart(BaseModel):
    """One part of a stage's package for the outside parties: a result, documents, issues."""

    key: str
    label: str
    detail: str = ""
    ready: bool
    kind: Literal["task", "documents", "issues"]
    files: list[StagePackageFile] = Field(default_factory=list)
    link: str | None = None
    #: Prepared by the ИИ-ГИП and admitted by a person: shown as «Черновик ИИ-ГИП» (3.8).
    ai_draft: bool = False


class StagePackageVersion(BaseModel):
    """A version of the stage package as sent: frozen, with what made it stale since."""

    version: int
    status: Literal["sent", "signed", "returned", "superseded"]
    status_label: str
    sent_by: str
    sent_at: str
    stale: bool = False
    stale_reasons: list[str] = Field(default_factory=list)
    inventory_url: str
    parts: list[StagePackagePart] = Field(default_factory=list)


class StageSigner(BaseModel):
    """An outside party who signs the stage result, and where their signature stands."""

    key: str
    label: str
    member_name: str | None = None
    #: «Без доступа, вносит Рустам Каримов» and the like.
    how: str = ""
    state: Literal["no_member", "no_package", "waiting", "signed", "returned"]
    state_label: str
    can_sign: bool = False
    can_enter: bool = False
    #: Nobody signs as this party: this person (the ГИП) decides for it, on the record.
    can_stand_in: bool = False
    signature: TaskSignature | None = None


class StageAwaiting(BaseModel):
    """A stage package that waits for this person's signature, or for one they enter."""

    stage: str
    stage_name: str
    number: int
    version: int
    signer: str
    signer_label: str
    #: None: nobody in the team signs as this party, the ГИП decides for it.
    member_name: str | None = None
    #: True: the person signs themselves; False: they enter it for someone without access.
    own: bool
    sent_at: str = ""
    link: str


class StageGateView(BaseModel):
    """The gate page: conditions, the package for the outside parties and who signs it."""

    stage: str
    stage_name: str
    number: int
    outcome: str = ""
    state: Literal["done", "current", "next"]
    next_name: str | None = None
    opened_at: str | None = None
    stages: list[ObjectStageStep]
    gates: list[StageGate] = Field(default_factory=list)
    parts: list[StagePackagePart] = Field(default_factory=list)
    package: StagePackageVersion | None = None
    signers: list[StageSigner] = Field(default_factory=list)
    can_send: bool = False
    can_change: bool = False


# --- Team as data (plan package 2.7) -------------------------------------------------------

TeamAccess = Literal["lead", "section", "reviewer", "executor", "client", "none"]


class TeamLevel(BaseModel):
    key: TeamAccess
    label: str
    hint: str


class TeamSection(BaseModel):
    key: str
    name: str
    origin: Literal["template", "added"]
    members: int = 0


class TeamMember(BaseModel):
    """A participant of the object: a person or a company; what they do is data."""

    id: int | None = None
    party: str
    source: Literal["team", "server", "ai"] = "team"
    kind: Literal["person", "company"] = "person"
    name: str
    contact_name: str = ""
    contact: str = ""
    works_as: str = ""
    sections: list[str] = Field(default_factory=list)
    section_names: list[str] = Field(default_factory=list)
    access: TeamAccess
    access_label: str
    proxy_id: int | None = None
    proxy_name: str | None = None
    confirm_inputs: bool = True
    active: bool = True
    signs_as: str = ""
    signs_as_label: str = ""
    signed_in: bool = False
    invite_until: str | None = None
    last_seen_at: str | None = None
    open_tasks: int = 0
    # For a participant without access: their first open assignment, to enter for them.
    open_task_id: int | None = None


class TeamView(BaseModel):
    members: list[TeamMember]
    sections: list[TeamSection]
    levels: list[TeamLevel]
    #: The outside parties of the object template that sign stage results.
    signers: list[TaskParty] = Field(default_factory=list)
    can_edit: bool = False


class TeamMemberRequest(BaseModel):
    kind: Literal["person", "company"] = "person"
    name: str = Field(..., min_length=1, max_length=200)
    contact_name: str = Field(default="", max_length=200)
    contact: str = Field(default="", max_length=200)
    works_as: str = Field(default="", max_length=200)
    sections: list[str] = Field(default_factory=list, max_length=50)
    access: TeamAccess
    proxy_id: int | None = None
    confirm_inputs: bool = True
    active: bool = True
    #: An outside party this participant signs for (a signer key of the object template).
    signs_as: str = ""


class TeamSectionRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


class InviteLink(BaseModel):
    link: str
    expires_at: str


class InviteInfo(BaseModel):
    object_name: str
    invited_by: str
    name: str
    works_as: str
    access_label: str
    expires_at: str


class JoinRequest(BaseModel):
    token: str = Field(..., min_length=20, max_length=200)
    name: str = Field(..., min_length=1, max_length=200)


# --- Design and visualisation (plan package 2.9) ------------------------------------------


class RoomViewPhoto(BaseModel):
    id: str
    at: str
    image_url: str


class TaskViewSlot(BaseModel):
    """One required view on the design assignment: what is handed in now, and model photos."""

    key: str
    label: str
    file: str | None = None
    version: int | None = None
    image_url: str | None = None
    photos: list[RoomViewPhoto] = Field(default_factory=list)


class RoomView(BaseModel):
    key: str
    label: str
    state: Literal["approved", "review", "none"]
    version: int | None = None
    image_url: str | None = None
    outdated: bool = False


class DesignViews(BaseModel):
    """Views of every room for the client: shown only once all are approved."""

    task_id: int | None = None
    task_title: str | None = None
    made_by: str | None = None
    items: list[RoomView] = Field(default_factory=list)
    approved: int = 0
    total: int = 0
    can_show: bool = False
    can_change: bool = False
    shown: bool = False
    shown_at: str | None = None
    shown_by: str | None = None


class FinishRow(BaseModel):
    surface: Literal["Пол", "Стены", "Потолок"]
    finish: str
    chosen: bool
    rooms: list[str]
    area_m2: float


class DesignMaterials(BaseModel):
    rows: list[FinishRow] = Field(default_factory=list)
    rooms: int = 0
    rooms_without_finish: list[str] = Field(default_factory=list)


# --- Standing instructions of the ИИ-ГИП (plan package 2.11) -------------------------------


class AiRoutineRun(BaseModel):
    at: str
    label: str
    task_id: int | None = None
    wait: str = ""


class AiRoutineView(BaseModel):
    key: str
    stages: list[str]  # empty: every stage (plan К9)
    stage_names: list[str] = []  # the same stages in people's words, in order
    stage_label: str
    title: str
    when: str
    prepares: str
    approver_label: str
    # Changes nothing (a summary, draft photos): goes without anyone's approval.
    auto: bool
    enabled: bool
    runs: int = 0
    decided: int = 0
    returned: int = 0
    returned_pct: int | None = None
    last: AiRoutineRun | None = None


class AiDigest(BaseModel):
    day: str
    at: str
    text: str = ""
    wait: str = ""


class AiRoutinesView(BaseModel):
    items: list[AiRoutineView]
    can_edit: bool
    digest: AiDigest | None = None


class AiRoutineToggle(BaseModel):
    enabled: bool


# --- Notifications (plan package 2.14) -----------------------------------------------------


class NotificationItem(BaseModel):
    id: int
    kind: Literal["ball", "decisions", "documents", "digest", "self"]
    title: str
    body: str = ""
    link: str = ""
    created_at: str
    read: bool
    sent: bool = False
    send_error: str = ""


class SelfLinkRequest(BaseModel):
    """A link a person sends to themselves from a phone, to open it at a computer (plan Ш3)."""

    link: str = Field(min_length=1, max_length=500)
    title: str = Field(min_length=1, max_length=200)


class NotificationPrefs(BaseModel):
    channel: Literal["portal", "telegram"] = "portal"
    ball: bool = True
    decisions: bool = True
    documents: bool = True
    digest: bool = False


class TelegramState(BaseModel):
    available: bool
    linked: bool


class NotificationsView(BaseModel):
    items: list[NotificationItem]
    unread: int
    prefs: NotificationPrefs
    telegram: TelegramState
    # Moves of the ball to you in the last 30 days, settled, and answered within 24 hours.
    answered_within_day: int = 0
    answered_total: int = 0


class TelegramLink(BaseModel):
    link: str


class TemplateRefusal(BaseModel):
    """An edit of the object template the portal could not read (plan К2)."""

    #: the file is gone (deleted or renamed), not unreadable
    missing: bool
    #: why, in words
    reason: str
    #: the file, from the root of the object's folder
    file: str
    #: the refused edit (the file's time), or when the file was found gone
    changed_at: datetime
    #: the time of the file version the portal works by; None when it has none
    good_since: datetime | None = None


class TemplateStatus(BaseModel):
    """For the ГИП: whether the portal works by the object template as it is on disk."""

    refused: TemplateRefusal | None = None


class RestartAnnouncement(BaseModel):
    """A restart of the portal announced by the deploy script: by `at` at the latest."""

    at: datetime | None = None
