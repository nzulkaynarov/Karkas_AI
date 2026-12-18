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
  tbd_fields: string[];
  raw_markdown: string;
}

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
  status: "open" | "approved" | "rejected" | "resolved";
  author: string;
  photo_url: string | null;
  created_at: string;
  updated_at: string;
}

export interface QrStatusResponse {
  pkg: string;
  version: string;
  traffic_light: "green" | "amber" | "red";
  headline: string;
  message: string;
  current_approved_version: string | null;
  current_draft_version: string | null;
  signoff: SignoffRecord | null;
  latest_pdf_url: string | null;
}
