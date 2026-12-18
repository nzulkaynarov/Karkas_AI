import type {
  BomVerifyResponse,
  DomainCode,
  GeometryStatusResponse,
  HealthResponse,
  IntakeCategory,
  IntakeFileItem,
  PackageSummary,
  PassportData,
  PassportUpdatePayload,
  QrStatusResponse,
  RfcItem,
} from "@/types/api";

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // ignore non-json body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => apiFetch<HealthResponse>("/api/health"),
  getPassport: () => apiFetch<PassportData>("/api/passport"),
  updatePassport: (payload: PassportUpdatePayload) =>
    apiFetch<PassportData>("/api/passport", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listIntakeFiles: () => apiFetch<IntakeFileItem[]>("/api/intake/files"),
  uploadIntakeFile: (category: IntakeCategory, file: File) => {
    const form = new FormData();
    form.append("category", category);
    form.append("file", file);
    return apiFetch<IntakeFileItem>("/api/intake/upload", {
      method: "POST",
      body: form,
    });
  },
  getGeometry: () => apiFetch<GeometryStatusResponse>("/api/geometry"),
  importGeometry: (filename: string, force: boolean) =>
    apiFetch<GeometryStatusResponse>("/api/geometry/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename, force }),
    }),
  listPackages: () => apiFetch<PackageSummary[]>("/api/packages"),
  uploadPackageFile: (pkg: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<PackageSummary>(`/api/packages/${pkg}/upload`, {
      method: "POST",
      body: form,
    });
  },
  verifyBom: (pkg: string) =>
    apiFetch<BomVerifyResponse>(`/api/packages/${pkg}/verify-bom`, {
      method: "POST",
    }),
  buildPackage: (pkg: string, version: string) =>
    apiFetch<PackageSummary>(`/api/packages/${pkg}/build`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version, approved: false }),
    }),
  approvePackage: (
    pkg: string,
    payload: {
      version: string;
      approver_name: string;
      approver_role: string;
      comment: string;
      confirmed: boolean;
    },
  ) =>
    apiFetch<PackageSummary>(`/api/packages/${pkg}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listRfcs: () => apiFetch<RfcItem[]>("/api/rfcs"),
  createRfc: (payload: {
    title: string;
    description: string;
    origin_domain: DomainCode;
    affected_domains: DomainCode[];
    author: string;
    red_zone: boolean;
    photo?: File | null;
  }) => {
    const form = new FormData();
    form.append("title", payload.title);
    form.append("description", payload.description);
    form.append("origin_domain", payload.origin_domain);
    form.append("affected_domains", JSON.stringify(payload.affected_domains));
    form.append("author", payload.author);
    form.append("red_zone", String(payload.red_zone));
    if (payload.photo) {
      form.append("photo", payload.photo);
    }
    return apiFetch<RfcItem>("/api/rfcs", {
      method: "POST",
      body: form,
    });
  },
  updateRfcStatus: (id: string, status: RfcItem["status"]) =>
    apiFetch<RfcItem>(`/api/rfcs/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    }),
  getQrStatus: (pkg: string, version: string) =>
    apiFetch<QrStatusResponse>(`/api/status/${pkg}/${version}`),
};
