export type DomainCode =
  | "D01_Architecture_Layout"
  | "D02_Electrical_Automation"
  | "D03_MEP_HVAC_Plumbing"
  | "D04_Custom_Fabrication"
  | "D05_Visuals_Landscape";

export type IntakeCategory = "inputs_measurements" | "site_photos" | "equipment_datasheets";

export interface HealthResponse {
  status: string;
  repo_root: string;
  status_base_url: string;
  freecad_available: boolean;
  blender_available: boolean;
  freecad_cmd: string;
  blender_cmd: string;
  wireviz_available?: boolean;
  ai_provider?: string;
  active_jobs?: number;
}

export interface PassportData {
  object_name: string;
  project_code: string;
  owner_name: string;
  site_manager: string;
  location: string;
  standards: string;
  structural_constraints: string;
  utility_limits: string;
  budget_cap: string;
  reserve_pct: string;
  target_packages: string;
  object_class: string;
  area_m2: string;
  floors: string;
  height_m: string;
  tbd_fields: string[];
  raw_markdown: string;
  /** Every field of the passport in its order: the form is drawn from this list. */
  fields: PassportField[];
  by_fields: boolean;
}

/** One field of the passport; which fields a passport has is data on the server. */
export interface PassportField {
  key: string;
  label: string;
  group: string;
  kind: "text" | "long" | "number" | "class";
  unit: string;
  required: boolean;
  hint: string;
  value: string;
  /** Where the value comes from: a measure, a calculation, the owner's words. */
  note: string;
  unfilled: boolean;
}

export type PassportValues = Record<string, { value: string; note: string }>;

export interface PassportUpdatePayload {
  object_name: string;
  project_code: string;
  owner_name: string;
  site_manager: string;
  location: string;
  standards: string;
  structural_constraints: string;
  utility_limits: string;
  budget_cap: string;
  reserve_pct: string;
  target_packages: string;
  area_m2?: string;
  floors?: string;
  height_m?: string;
}

export interface IntakeFileItem {
  category: IntakeCategory;
  name: string;
  size_bytes: number;
  modified_at: string;
  extension: string;
  download_url: string;
  cad_importable: boolean;
}

export interface GeometryReport {
  objects_count: number;
  shapes_count: number;
  meshes_count: number;
  solids_count: number;
  step_exported: boolean;
  render_mesh_facets: number;
  bbox_mm: {
    x: number;
    y: number;
    z: number;
    min: number[];
    max: number[];
  };
  volume_m3: number;
  area_m2: number;
  source_file: string;
  source_format: string;
  imported_at: string;
  archived_previous_count: number;
  preview_glb_kb?: number;
  preview_eh_glb_kb?: number;
  eh_status_summary?: Record<string, number>;
}

export interface GeometryStatusResponse {
  imported: boolean;
  locked: boolean;
  report: GeometryReport | null;
  views_urls: Record<string, string>;
  preview_glb_url: string | null;
  preview_eh_glb_url?: string | null;
  /** Site-wide artifacts built from older base models: rebuild before trusting them. */
  stale_artifacts?: string[];
  /** The house's own file, where the house came as its author's file; else empty. */
  house_file?: string;
}

export interface MandatorySlotStatus {
  slot: string;
  label: string;
  present: boolean;
  matched_files: string[];
}

export interface PackageFileItem {
  name: string;
  size_bytes: number;
  modified_at: string;
  extension: string;
  download_url: string;
}

export interface SignoffRecord {
  pkg: string;
  version: string;
  approver_name: string;
  approver_role: string;
  comment: string;
  approved_at: string;
}

export interface PackageSummary {
  pkg: string;
  title: string;
  recommended_first: boolean;
  traffic_light: "green" | "amber" | "red" | "empty";
  status_label: string;
  current_version: string | null;
  approved_version: string | null;
  draft_version: string | null;
  mandatory_slots: MandatorySlotStatus[];
  completeness_pct: number;
  files: PackageFileItem[];
  archived_versions: string[];
  latest_signoff: SignoffRecord | null;
  admitted_version: string | null;
  admitted_by: string | null;
  admitted_at: string | null;
  signed_version: string | null;
  signed_by: string[];
  signed_at: string | null;
  qr_status_url: string | null;
  qr_data_uri: string | null;
}

export interface BomVerifyResponse {
  file: string;
  ok: boolean;
  checked_sheets: string[];
  sum_formula_count: number;
  errors: string[];
}

export interface RfcItem {
  id: string;
  title: string;
  description: string;
  origin_domain: DomainCode;
  affected_domains: DomainCode[];
  red_zone: boolean;
  status: "open" | "proposed" | "rejected" | "resolved";
  author: string;
  photo_url: string | null;
  created_at: string;
  updated_at: string;
}

export type IssueStatus = "open" | "proposed" | "fixed" | "resolved" | "rejected";
export type IssueEventKind = "created" | "comment" | "ball" | "status" | "proposal" | "decision";
export type ProposalStatus = "pending" | "returned" | "rejected" | "applying" | "applied" | "failed";

export interface ProposalChange {
  field: "width_mm" | "height_mm" | "sill_mm";
  label: string;
  before: number;
  after: number;
}

export interface IssueProposal {
  id: number;
  kind: "update_opening";
  element_mark: string;
  record_id: string;
  changes: ProposalChange[];
  impacts: string[];
  red_zone_note: string;
  note: string;
  author_name: string;
  author_role: UserRole;
  status: ProposalStatus;
  job_id: string | null;
  error: string;
  created_at: string;
  decided_at: string | null;
  decided_by: string | null;
  /** The ИИ-ГИП's summary of what accepting would change; it only explains. */
  ai_summary: string;
  ai_summary_at: string | null;
  ai_summary_wait: string;
  ai_summary_working: boolean;
}

export interface ProposalImpactRow {
  what: string;
  domain: string;
  effect: string;
  needs_signature: boolean;
}

/** «Что изменится», если принять: a trial recalculation, nothing is written. */
export interface ProposalEffect {
  rows: ProposalImpactRow[];
  budget_delta_usd: number | null;
  budget_delta_with_reserve_usd: number | null;
  budget_basis: string;
  schedule_days: number | null;
  schedule_note: string;
  packages: string[];
  packages_issued: number;
  size_now: string;
  size_source: string;
  element_label: string;
}

export interface IssueLocation {
  room_num: number | null;
  element_mark: string | null;
  plan_x_mm: number | null;
  plan_y_mm: number | null;
  sheet_pkg: string | null;
  sheet_file: string | null;
  sheet_page: number | null;
  sheet_x: number | null;
  sheet_y: number | null;
  /** A pin in the furnish 3D scene, with the view to reopen it from. */
  scene?: IssueScenePoint | null;
}

export type Vec3 = [number, number, number];

/** A 3D view in the furnish editor's frame (metres, y up), as `camera-controls:apply-pose`. */
export interface SceneCamera {
  position: Vec3;
  target: Vec3;
  fov?: number | null;
  projection?: "perspective" | "orthographic";
}

export interface IssueScenePoint {
  point: Vec3 | null;
  camera: SceneCamera;
  targets: { id: string; type: string; name: string }[];
  variant?: string | null;
}

export interface IssueParty {
  key: string;
  label: string;
}

export interface IssueAttachment {
  id: number;
  url: string;
  original_name: string;
  content_type: string;
}

export interface IssueEvent {
  id: number;
  kind: IssueEventKind;
  author_name: string;
  author_role: UserRole;
  body: string;
  data: Record<string, unknown>;
  attachments: IssueAttachment[];
  created_at: string;
}

export interface IssueSummary {
  id: number;
  number: string;
  title: string;
  status: IssueStatus;
  location: IssueLocation;
  ball: IssueParty | null;
  ball_is_mine: boolean;
  author_name: string;
  origin_domain: DomainCode;
  affected_domains: DomainCode[];
  red_zone: boolean;
  /** Raised from the site as «it stops the work». */
  blocks_work: boolean;
  due_date: string | null;
  overdue: boolean;
  affects_price: boolean;
  affects_time: boolean;
  can_close: boolean;
  proposal_id: string | null;
  resolved_versions: string[];
  comment_count: number;
  attachment_count: number;
  has_proposal: boolean;
  /** The viewer opened it or wrote in it. */
  took_part: boolean;
  created_at: string;
  updated_at: string;
}

export interface IssueDetail extends IssueSummary {
  description: string;
  participants: IssueParty[];
  events: IssueEvent[];
  proposals: IssueProposal[];
}

export interface QrStatusResponse {
  pkg: string;
  title?: string;
  version: string;
  traffic_light: "green" | "amber" | "red";
  headline: string;
  message: string;
  current_approved_version: string | null;
  current_draft_version: string | null;
  signoff: SignoffRecord | null;
  latest_pdf_url: string | null;
}

export interface JobRecord {
  id: string;
  kind: string;
  title: string;
  status: "queued" | "waiting_resources" | "running" | "succeeded" | "failed";
  resource?: "cpu" | "gpu";
  /** Place in the line while queued (1 = next) */
  queue_position?: number | null;
  progress_pct: number;
  step_message: string;
  result: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface EhOpeningItem {
  record_id: string;
  element_name: string | null;
  mark: string;
  wall_id: string;
  room_nums: number[];
  fill_kind: string;
  offset_mm: number;
  width_mm: number;
  height_mm: number;
  sill_mm: number;
  status: string;
  source: string;
  note: string;
}

export interface EhWallPoly {
  ext: [number, number][];
  holes: [number, number][][];
}

export interface EhSectionOpening {
  name: string;
  kind: string;
  bbox: [number, number, number, number];
  /** The opening's mark where the plan gives one; else it is read from the name. */
  mark?: string;
}

/** An opening with no window or door (an open passage): its wall and plan box, mm. */
export interface EhSectionPassage {
  name: string;
  kind: string;
  wall: string | null;
  bbox: [number, number, number, number];
}

export interface EhSectionRoom {
  num: number;
  bounds: [number, number, number, number];
  center: [number, number];
  area_m2: number;
  /** Room name from the model (IfcSpace); absent before the model carries rooms. */
  name?: string | null;
}

/** A draft photo of a scene rendered by Blender earlier (D05 draft). */
export interface FurnishPhoto {
  id: string;
  variant: string;
  /** fast: EEVEE on the GPU, seconds; high: Cycles on the CPU, minutes */
  quality: "fast" | "high";
  requested_by: string;
  requested_at: string;
  status: "queued" | "rendering" | "done" | "failed";
  resolution: { w: number; h: number };
  render_seconds: number | null;
  engine: string | null;
  error: string | null;
  job_id: string | null;
}

/** Proposal sizes the assistant read from an issue's text (not stored). */
export interface AssistantProposalDraft {
  element_mark: string;
  width_mm: number | null;
  height_mm: number | null;
  sill_mm: number | null;
  changes: { field: string; label: string; before: number; after: number }[];
  source: "llm" | "rules";
  model: string | null;
}

export interface EhSectionResponse {
  bounds_mm: number[];
  wall_polys: EhWallPoly[];
  openings: EhSectionOpening[];
  passages?: EhSectionPassage[];
  /** A house of several storeys: the name written above each storey of the plan. */
  captions?: { text: string; x: number; y: number }[];
  rooms: EhSectionRoom[];
  opening_records: EhOpeningItem[];
  status_summary: Record<string, number>;
}

export interface WireVizDiagramItem {
  stem: string;
  /** The contractor package the harness is issued with. */
  pkg: string;
  title: string;
  yaml_name: string;
  svg_url: string | null;
  bom_rows: Record<string, string>[];
  error: string | null;
}

export interface AiStatusResponse {
  provider: string;
  model: string;
  litellm_base_url: string;
  ollama_base_url: string;
  langfuse_enabled: boolean;
  concurrency_limit: number;
  gateway_ready?: boolean;
  model_classes?: Record<string, string>;
  /** The port the portal also answers on by https; a page gets a microphone only there. */
  https_port?: number | null;
  in_flight?: number;
  waiting?: number;
}

export interface AiProposalDiff {
  field: string;
  target: string;
  before: string;
  after: string;
}

export interface AiProposal {
  proposal_id: string;
  action_type:
    | "update_opening"
    | "update_circuit"
    | "update_mep"
    | "update_fabrication"
    | "create_rfc"
    | "rebuild_packages";
  title: string;
  summary_ru: string;
  affected_domains: DomainCode[];
  red_zone: boolean;
  diffs: AiProposalDiff[];
  payload: Record<string, unknown>;
  applied: boolean;
}

export interface AiChatMessage {
  role: "user" | "assistant";
  content: string;
  /** The edits this answer kept as returns: the next answer is told what became of them. */
  returns?: number[];
}

/** An edit the ИИ-ГИП kept as a return of a section: it waits for the ГИП. */
export interface AiKeptEdit {
  number: number;
  section: string;
  title: string;
  by: string;
  parts: ReturnPart[];
}

export interface AiChatResponse {
  reply: string;
  provider: string;
  model: string;
  proposals: AiProposal[];
  llm_used: boolean;
  /** What of the portal's data the answer was made from. */
  looked?: string[];
  returns?: AiKeptEdit[];
  /** What to know of the attached files. */
  notes?: string[];
  /** The files the talk holds: the next question sees them too. */
  kept?: string[];
  seconds?: number;
}

export interface AiApplyResponse {
  proposal_id: string;
  applied: boolean;
  message: string;
  diffs: Record<string, unknown>[];
  job: JobRecord | null;
  rfc: RfcItem | null;
  /** A size change from the talk becomes this issue: the ГИП decides there. */
  issue_id: number | null;
}

export interface RoomPlanWallSummary {
  identifier: string;
  length_mm: number;
  height_mm: number;
  thickness_mm: number;
  confidence: string;
}

export interface RoomPlanOpeningMatch {
  scan_id: string;
  kind: "window" | "door" | "opening";
  matched_record_id: string | null;
  matched_mark: string | null;
  element_name: string | null;
  before_width_mm: number | null;
  after_width_mm: number;
  delta_width_mm: number | null;
  before_height_mm: number | null;
  after_height_mm: number;
  delta_height_mm: number | null;
  before_sill_mm: number | null;
  after_sill_mm: number;
  delta_sill_mm: number | null;
  confidence: string;
  warning: string;
}

export interface RoomPlanPuzzleReport {
  scan_id: string;
  filename: string;
  room_num: number | null;
  walls_count: number;
  walls: RoomPlanWallSummary[];
  matches: RoomPlanOpeningMatch[];
  usdz_saved_name: string | null;
  poka_yoke_notice: string;
  created_at: string;
  demo: boolean;
  applied_at: string | null;
  dismissed_at: string | null;
}

export interface BomCell {
  value: unknown;
  display: string;
  has_formula: boolean;
}

export interface BomSheetPreview {
  name: string;
  headers: string[];
  rows: BomCell[][];
  row_count: number;
}

export interface BomPreviewResponse {
  pkg: string;
  file: string;
  sheets: BomSheetPreview[];
  error: string | null;
}

export interface RevisionFileDiff {
  slot: string;
  current_file: string;
  previous_file: string | null;
  current_size_bytes: number;
  previous_size_bytes: number | null;
  current_pages: number;
  previous_pages: number | null;
  added_lines: string[];
  removed_lines: string[];
}

export interface RevisionDiffResponse {
  pkg: string;
  current_version: string | null;
  previous_version: string | null;
  files: RevisionFileDiff[];
  pdf2takeoff_cli_hint: string;
}

export interface DatasheetSearchResult {
  source: "paperless" | "docling_bge_m3" | "local";
  title: string;
  path_or_url: string;
  snippet: string;
  score: number;
}

export interface DatasheetSearchResponse {
  query: string;
  backend: "paperless" | "docling_bge_m3" | "local";
  results: DatasheetSearchResult[];
}

export interface VisualRenderItem {
  id: string;
  filename: string;
  title: string;
  subtitle: string;
  resolution: string;
  size_bytes: number;
  image_url: string;
}

export interface MasterBudgetPackageRow {
  pkg: string;
  title: string;
  version: string | null;
  completeness_pct: number;
  status_label: string;
  phase1_usd: number;
  phase2_usd: number;
  total_usd: number;
  risk_note: string;
}

export interface MasterBudgetResponse {
  object_name: string;
  generated_at: string;
  contingency_pct: number;
  packages_complete: number;
  packages_total: number;
  subtotal_phase1_usd: number;
  subtotal_phase2_usd: number;
  subtotal_usd: number;
  reserve_phase1_usd: number;
  reserve_phase2_usd: number;
  reserve_usd: number;
  grand_total_phase1_usd: number;
  grand_total_phase2_usd: number;
  grand_total_usd: number;
  pkg04_excluded_openings_usd: number;
  xlsx_file: string;
  packages: MasterBudgetPackageRow[];
  /** The estimate accuracy class, 5 rough … 1 firm; null while there is no estimate. */
  accuracy_class: number | null;
  accuracy_range: string;
  accuracy_basis: string;
}

export interface ObjectClassView {
  confirmed: string | null;
  confirmed_name: string;
  proposed: string | null;
  proposed_name: string;
  reason: string;
  options: { key: string; name: string; available: boolean }[];
  can_change: boolean;
}

export type UserRole = "guest" | "foreman" | "gip";

export interface AuthMe {
  name: string;
  role: UserRole;
  role_label: string;
  auth_enabled: boolean;
  /** A team member signed in by a personal link: member:<id>. */
  party?: string | null;
  /** Their access level (lead, section, reviewer, executor); null for shared tokens. */
  access?: string | null;
}

/** A stage package that waits for this person's signature, or one they enter. */
export interface StageAwaiting {
  stage: string;
  stage_name: string;
  number: number;
  version: number;
  signer: string;
  signer_label: string;
  /** null: nobody in the team signs as this party, the ГИП decides for it. */
  member_name: string | null;
  own: boolean;
  sent_at: string;
  link: string;
}

export interface ActivityItem {
  kind: "package" | "geometry" | "scan" | "issue";
  title: string;
  detail: string;
  at: string;
  link: string | null;
}

// --- Assignments: the eight steps of the reference process (docs/PROCESS.md) ---

export type TaskState =
  | "inputs"
  | "work"
  | "check_failed"
  | "approval"
  | "approved"
  | "signing"
  | "signed";

export interface TaskParty {
  key: string;
  label: string;
}

export interface TaskInputState {
  key: string;
  kind: string;
  ref: string | null;
  label: string;
  version: string | null;
  confirmed_version: string | null;
  changed: boolean;
  link: string | null;
}

export interface TaskCheck {
  key: string;
  label: string;
  ok: boolean;
  detail: string;
}

export interface TaskResultFile {
  name: string;
  size: number;
  url: string;
}

/** An outside party's decision on a result version (step 8). */
export interface TaskSignature {
  signer: string;
  signer_label: string;
  signer_name: string;
  decision: "signed" | "returned";
  note: string;
  entered_by: string;
  how: string;
  /** The ГИП decided for a party nobody in the team signs as. */
  stand_in?: boolean;
  proof: TaskResultFile[];
  at: string;
}

export interface TaskResult {
  version: number;
  note: string;
  made_by: string;
  entered_by: string;
  how: string;
  files: TaskResultFile[];
  checks: TaskCheck[];
  status: "submitted" | "approved" | "returned" | "superseded";
  return_note: string;
  submitted_at: string;
  approved_by: string | null;
  approved_at: string | null;
  /** The section nobody answered for: the ГИП both entered and admitted its result. */
  absent_section?: string | null;
  signature?: TaskSignature | null;
}

export interface TaskEvent {
  id: number;
  kind: string;
  author_name: string;
  author_role: string;
  body: string;
  data: Record<string, unknown>;
  created_at: string;
}

export interface TaskSummary {
  id: number;
  title: string;
  domain: string;
  domain_label: string;
  stage: string;
  stage_label: string;
  template_key: string | null;
  assignee: TaskParty;
  approver: TaskParty;
  state: TaskState;
  state_label: string;
  step: number;
  /** 8 for work signed from outside, 6 for internal work. */
  steps: number;
  /** A signer key of the object template, "stage" or "none". */
  signed_by: string;
  signed_by_label: string;
  due_date: string | null;
  ball: TaskParty | null;
  my_turn: boolean;
  latest_version: number | null;
  rework_note: string;
  updated_at: string;
}

export interface TaskDetail extends TaskSummary {
  /** Kind of instruction for the ИИ-ГИП's assignments; null for people's. */
  ai_class: string | null;
  /** The ИИ-ГИП is preparing a version right now. */
  ai_working: boolean;
  brief: string;
  issued_by: string;
  work_hint: string;
  work_link: string;
  norm_text?: string;
  norm_ref?: string;
  norm_checked?: boolean;
  inputs: TaskInputState[];
  inputs_confirmed_at: string | null;
  inputs_confirmed_by: string | null;
  check_names: string[];
  results: TaskResult[];
  events: TaskEvent[];
  can_confirm_inputs: boolean;
  can_submit: boolean;
  can_decide: boolean;
  /** The assignee does not work in the portal and you enter for them. */
  can_enter_for?: boolean;
  /** A design assignment: its result is a view of every room. */
  views_required?: boolean;
  /** Step 8: you sign for the outside party under your own sign-in. */
  can_sign?: boolean;
  /** Step 8: you enter the outside party's signature for them, with proof. */
  can_enter_signature?: boolean;
  /** Nobody in the team signs as the party: this person (the ГИП) decides for it. */
  can_stand_in?: boolean;
  signer_name?: string | null;
}

export interface TaskStageInfo {
  key: string;
  name: string;
  template_tasks: number;
  issued: number;
  approved: number;
  not_issued: string[];
}

export interface TaskBoard {
  template_name: string;
  stages: TaskStageInfo[];
  parties: TaskParty[];
  input_kinds: TaskInputState[];
  checks: TaskCheck[];
  /** Who can sign an assignment's result: with the stage, an outside party, nobody. */
  signers?: TaskParty[];
}

export interface TaskCreatePayload {
  title: string;
  brief: string;
  domain: string;
  stage: string;
  assignee: string;
  approver?: string;
  due_date?: string | null;
  inputs: { kind: string; ref?: string | null }[];
  checks: string[];
  signed_by?: string;
}

export interface ApprovedResult {
  task_id: number;
  task_title: string;
  domain_label: string;
  version: number;
  made_by: string;
  entered_by: string;
  how: string;
  approved_by: string;
  approved_at: string;
  absent_section?: string | null;
  files: TaskResultFile[];
  signed_by_name?: string | null;
  signed_by_label?: string | null;
  /** The ГИП decided for a party without a person: not its signature. */
  signed_stand_in?: boolean;
}

export interface AiDeskItem {
  id: number;
  title: string;
  issued_by: string;
  state: TaskState;
  state_label: string;
  class_label: string;
  excerpt: string;
  checks_ok: boolean | null;
  decided_by: string | null;
  decision: "approved" | "returned" | null;
  waiting_reason: string;
  working: boolean;
  my_turn: boolean;
  updated_at: string;
}

export interface AiDesk {
  stage_label: string;
  waiting: AiDeskItem[];
  working: AiDeskItem[];
  done: AiDeskItem[];
  waiting_oldest_at: string | null;
  done_week: number;
  decided: number;
  returned: number;
  classes: { ai_class: string; label: string; decided: number; returned: number }[];
  quick: { key: string; title: string; class_label: string }[];
  gateway_ready: boolean;
}

// --- The object's stage and the gates to leave it (plan package 2.13) ---

export interface StageGate {
  key: string;
  title: string;
  /** ok — holds; wait — does not; sign — waits for an engineer's signature. */
  state: "ok" | "wait" | "sign";
  detail: string;
  links: { label: string; to: string }[];
}

export interface ObjectStage {
  stages: {
    key: string;
    name: string;
    state: "done" | "current" | "next";
    /** From 0, as in the reference process. */
    number: number;
    outcome: string;
    /** Outside parties who sign the stage result: the firm never signs its own. */
    signers: string[];
    package: string[];
  }[];
  current: string;
  current_name: string;
  next: string | null;
  next_name: string | null;
  gates: StageGate[];
  /** Every gate but the outside signature holds: the package can go for signing. */
  can_send: boolean;
  /** This person sends the stage package (the one who leads the object). */
  can_change: boolean;
  history: { stage: string; stage_name: string; from_stage: string | null; by_name: string; note: string; at: string }[];
}

// --- The stage gate: the package for the outside parties (plan package 3.3) ---

export interface StagePackageFile {
  name: string;
  size: number;
  sha256: string;
  url: string | null;
}

export interface StagePackagePart {
  key: string;
  label: string;
  detail: string;
  ready: boolean;
  kind: "task" | "documents" | "issues";
  files: StagePackageFile[];
  link: string | null;
  ai_draft?: boolean;
}

export interface StagePackageVersion {
  version: number;
  status: "sent" | "signed" | "returned" | "superseded";
  status_label: string;
  sent_by: string;
  sent_at: string;
  stale: boolean;
  stale_reasons: string[];
  inventory_url: string;
  parts: StagePackagePart[];
}

export interface StageSigner {
  key: string;
  label: string;
  member_name: string | null;
  how: string;
  state: "no_member" | "no_package" | "waiting" | "signed" | "returned";
  state_label: string;
  can_sign: boolean;
  can_enter: boolean;
  can_stand_in?: boolean;
  signature: TaskSignature | null;
}

export interface StageGateView {
  stage: string;
  stage_name: string;
  number: number;
  outcome: string;
  state: "done" | "current" | "next";
  next_name: string | null;
  opened_at: string | null;
  stages: ObjectStage["stages"];
  gates: StageGate[];
  parts: StagePackagePart[];
  package: StagePackageVersion | null;
  signers: StageSigner[];
  can_send: boolean;
  can_change: boolean;
}

// --- Team as data (plan package 2.7) ---

export type TeamAccess = "lead" | "section" | "reviewer" | "executor" | "client" | "none";

export interface TeamMember {
  id: number | null;
  party: string;
  /** team — added on the object; server — sign-in set up on the server; ai — the ИИ-ГИП. */
  source: "team" | "server" | "ai";
  kind: "person" | "company";
  name: string;
  contact_name: string;
  contact: string;
  works_as: string;
  sections: string[];
  section_names: string[];
  access: TeamAccess;
  access_label: string;
  proxy_id: number | null;
  proxy_name: string | null;
  confirm_inputs: boolean;
  active: boolean;
  /** An outside party this participant signs for (a signer key), or "". */
  signs_as?: string;
  signs_as_label?: string;
  signed_in: boolean;
  invite_until: string | null;
  last_seen_at: string | null;
  open_tasks: number;
  open_task_id?: number | null;
}

export interface TeamSection {
  key: string;
  name: string;
  origin: "template" | "added";
  members: number;
}

export interface TeamView {
  members: TeamMember[];
  sections: TeamSection[];
  levels: { key: TeamAccess; label: string; hint: string }[];
  /** The outside parties of the object template that sign stage results. */
  signers?: { key: string; label: string }[];
  can_edit: boolean;
}

export interface TeamMemberRequest {
  kind: "person" | "company";
  name: string;
  contact_name: string;
  contact: string;
  works_as: string;
  sections: string[];
  access: TeamAccess;
  proxy_id: number | null;
  confirm_inputs: boolean;
  active: boolean;
  signs_as?: string;
}

export interface InviteInfo {
  object_name: string;
  invited_by: string;
  name: string;
  works_as: string;
  access_label: string;
  expires_at: string;
}

// --- Design and visualisation (plan package 2.9) -----------------------------------------

export interface RoomViewPhoto {
  id: string;
  at: string;
  image_url: string;
}

/** One view the design assignment needs: what is handed in now, and photos of the model. */
export interface TaskViewSlot {
  key: string;
  label: string;
  file: string | null;
  version: number | null;
  image_url: string | null;
  photos: RoomViewPhoto[];
}

export interface RoomView {
  key: string;
  label: string;
  state: "approved" | "review" | "none";
  version: number | null;
  image_url: string | null;
  outdated: boolean;
}

export interface DesignViews {
  task_id: number | null;
  task_title: string | null;
  made_by: string | null;
  items: RoomView[];
  approved: number;
  total: number;
  can_show: boolean;
  can_change: boolean;
  shown: boolean;
  shown_at: string | null;
  shown_by: string | null;
}

export interface FinishRow {
  surface: "Пол" | "Стены" | "Потолок";
  finish: string;
  chosen: boolean;
  rooms: string[];
  area_m2: number;
}

export interface DesignMaterials {
  rows: FinishRow[];
  rooms: number;
  rooms_without_finish: string[];
}

// --- Standing instructions of the ИИ-ГИП (plan package 2.11) -----------------------------

export interface AiRoutineRun {
  at: string;
  label: string;
  task_id: number | null;
  wait: string;
}

export interface AiRoutine {
  key: string;
  /** The stages it works on; empty means every stage. */
  stages: string[];
  /** The same stages in people's words, in the same order. */
  stage_names: string[];
  stage_label: string;
  title: string;
  when: string;
  prepares: string;
  approver_label: string;
  /** Changes nothing (a summary, draft photos): goes without anyone's approval. */
  auto: boolean;
  enabled: boolean;
  runs: number;
  decided: number;
  returned: number;
  returned_pct: number | null;
  last: AiRoutineRun | null;
}

export interface AiDigest {
  day: string;
  at: string;
  text: string;
  wait: string;
}

export interface AiRoutines {
  items: AiRoutine[];
  can_edit: boolean;
  digest: AiDigest | null;
}

// --- Notifications (plan package 2.14) ----------------------------------------------------

export interface NotificationItem {
  id: number;
  kind: "ball" | "decisions" | "documents" | "digest" | "self";
  title: string;
  body: string;
  link: string;
  created_at: string;
  read: boolean;
  sent: boolean;
  send_error: string;
}

export interface NotificationPrefs {
  channel: "portal" | "telegram";
  ball: boolean;
  decisions: boolean;
  documents: boolean;
  digest: boolean;
}

export interface Notifications {
  items: NotificationItem[];
  unread: number;
  prefs: NotificationPrefs;
  telegram: { available: boolean; linked: boolean };
  answered_within_day: number;
  answered_total: number;
}

export interface TaskRework {
  task_id: number;
  title: string;
  version: number;
  reason: string;
}

export interface TaskMetrics {
  decided: number;
  admission_avg_hours: number | null;
  results: number;
  reworked: number;
  reworks: TaskRework[];
}

/** A restart of the portal announced by the deploy: by `at` at the latest (ISO time). */
export interface RestartAnnouncement {
  at: string | null;
}

/** An edit of the object template the portal could not read (plan К2). */
export interface TemplateRefusal {
  /** The file is gone (deleted or renamed), not unreadable. */
  missing: boolean;
  /** Why, in words. */
  reason: string;
  /** The file, from the root of the object's folder. */
  file: string;
  /** The refused edit (the file's time), or when the file was found gone. */
  changed_at: string;
  /** The time of the file version the portal works by; null when it has none. */
  good_since: string | null;
}

export interface TemplateStatus {
  refused: TemplateRefusal | null;
}

/** A file a person takes into their own program, or one they returned. */
export interface WorkFile {
  name: string;
  url: string;
  /** Opens in the browser (a PDF to look at). */
  view: boolean;
}

export interface ReturnPart {
  key: string;
  title: string;
  lines: string[];
}

export interface ReturnDecision {
  by: string;
  at: string;
}

/** What may be added to the edit, each only on the word of the one who leads the object. */
export interface ReturnChoices {
  remove_missing: boolean;
  windows: boolean;
  new: string[];
  missing: number;
}

/** Files returned for a section with what they change; nothing is written until decided. */
export interface WorkReturn {
  section: string;
  number: number;
  by: string;
  at: string;
  files: WorkFile[];
  parts: ReturnPart[];
  choices: ReturnChoices;
  /** Empty when the edit can be written in; otherwise why not. */
  blocked: string;
  applied: ReturnDecision | null;
  dismissed: ReturnDecision | null;
}

export interface WorkSection {
  key: string;
  title: string;
  note: string;
  files: WorkFile[];
  accepts: string[];
  several: boolean;
  waiting: WorkReturn | null;
  /** Writing a return in rebuilds a contractor's package; without one, the sheets alone. */
  package?: boolean;
  last_applied: WorkReturn | null;
  /** For the page of the standard: who leads the part, what comes back, what the portal makes. */
  leads: string;
  returns: string;
  makes: string;
  /** The layers of the part's drawing; empty for a part without one. */
  layers: string[];
  /** The object of the plot a section lies over; empty for a part of the house. */
  object?: string;
}

export interface WorkFilesView {
  sections: WorkSection[];
  /** The layers of the plan of the house under every part's drawing. */
  base_layers: string[];
  /** The columns of a table of points, in their order. */
  columns: string[];
  /** Why a record of a section kept as data is not a section now. */
  refused?: string[];
}

/** An object of the plot: a zone that waits for its file, or one detailed in a file. */
export interface PlotObject {
  name: string;
  kind: "zone" | "object";
  note: string;
  /** When it came into the model of the plot, and when its present file did. */
  since: string;
  file_at: string;
  files: WorkFile[];
  waiting: WorkReturn | null;
  /** Where its sections, packages and releases are led, when it is an object of its own. */
  own?: OwnPortal | null;
}

/** The portal of an object led apart: it answers on the same server, on ports of its own. */
export interface OwnPortal {
  name: string;
  code: string;
  http: number;
  https: number;
}

export interface PlotObjectsView {
  objects: PlotObject[];
  /** Why the list is empty. */
  note: string;
}

/** The model of the whole plot to turn on the page, and what to look at in it. */
export interface PlotScene {
  /** Null until the plot is built for the first time. */
  model_url: string | null;
  built_at: string;
  targets: PlotTarget[];
  /** Boxes of what else stands on the plot and may hide a building from the camera. */
  around: number[][];
}

/** A building by its box, mm of the plot's frame: west, south, bottom, east, north, top. */
export interface PlotTarget {
  name: string;
  box: number[];
}

/** A release: the set of versions the ГИП approved, kept with fingerprints. */
export interface ReleaseSummary {
  number: number;
  by: string;
  at: string;
  note: string;
  /** Package key → its version in the release. */
  packages: Record<string, string>;
  /** The clashes of the parts standing when the release was made. */
  clashes: string[];
  files: number;
  /** Kept files that are gone or no longer match their fingerprint. */
  broken: string[];
  albums: { key: string; title: string }[];
}

/** A part of the package the signed-in person leads, on their first screen. */
export interface StartOwn {
  key: string;
  title: string;
  /** «122 точки». */
  size: string;
  given_at: string | null;
  /** The files were made from the table and the house as they are now; null where not kept. */
  fresh: boolean | null;
  /** Their own returns and the drafts the ИИ-ГИП made at their word (`draft`). */
  returned: {
    number: number;
    at: string;
    state: "waiting" | "applied" | "dismissed";
    draft?: boolean;
  }[];
  clashes: string[];
  clashes_all: string[];
  /** Nobody of the team answers for the part: the one who leads the object leads it. */
  stand_in?: boolean;
}

/** A returned file that waits for the decision of the one who leads the object. */
export interface StartDecision {
  section: string;
  title: string;
  number: number;
  by: string;
  at: string;
  summary: string[];
  check: { task: number; state: string; state_label: string; excerpt: string } | null;
}

export interface StartNextRelease {
  number: number;
  previous: number | null;
  packages: string[];
  changed: string[];
  /** null while the tables do not count. */
  clashes: number | null;
}

export interface HandedAlbum {
  key: string;
  title: string;
  /** The latest release, the one a new mark is put on. */
  release: number;
  handed: { release: number; at: string; by: string } | null;
  newer: boolean;
  /** The link an outside person opens the handed album by, without signing in. */
  link?: { path: string; url: string; opened_at: string | null } | null;
}

/** What the link of a handed album opens: this album alone. */
export interface SiteSheets {
  title: string;
  release: number;
  made_at: string;
  /** When sheets other than the earlier handed ones took their place. */
  replaced_at: string | null;
  pages: number;
  /** A contractor's sheets; false for the client's album. */
  sheets: boolean;
  url: string;
}

/** What to buy by the latest release; only `number: null` before the first one. */
export interface Purchase {
  number: number | null;
  previous?: number | null;
  packages?: { key: string; title: string; version: string; lines: number; money: number }[];
  money?: number;
  changed?: { package: string; name: string; was: number; now: number; money: number }[];
  handed?: HandedAlbum[];
}

export interface StartView {
  own: StartOwn[];
  decisions: StartDecision[] | null;
  next_release: StartNextRelease | null;
  purchase: Purchase | null;
}

export interface ReleaseNext {
  number: number;
  packages: Record<string, string>;
  titles: Record<string, string>;
  clashes: string[];
}

export interface ReleaseCompare {
  a: number;
  b: number;
  files: { path: string; group: string; change: string }[];
  lines: { package: string; name: string; was: number; now: number; money: number }[];
  money: number;
  packages: Record<string, [string, string]>;
}

/** The latest release as the client is shown it; `number` is null before the first one. */
export interface ShownProject {
  number: number | null;
  at?: string;
  views?: { name: string; title: string }[];
  model?: string;
  rooms?: { number: number; name: string; area_m2: number }[];
  total_usd?: number | null;
  contingency_pct?: number | null;
  accuracy?: string;
}
