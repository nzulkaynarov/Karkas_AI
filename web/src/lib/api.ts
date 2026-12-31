import type {
  RestartAnnouncement,
  TemplateStatus,
  ActivityItem,
  ApprovedResult,
  TaskBoard,
  TaskCreatePayload,
  AiDesk,
  TaskDetail,
  TaskMetrics,
  TaskViewSlot,
  Notifications,
  NotificationPrefs,
  AiRoutines,
  DesignViews,
  DesignMaterials,
  TaskSummary,
  AiApplyResponse,
  AiChatMessage,
  AiChatResponse,
  AiStatusResponse,
  AssistantProposalDraft,
  AuthMe,
  BomPreviewResponse,
  BomVerifyResponse,
  DatasheetSearchResponse,
  DomainCode,
  EhSectionResponse,
  FurnishPhoto,
  GeometryStatusResponse,
  HealthResponse,
  IntakeCategory,
  IntakeFileItem,
  IssueDetail,
  InviteInfo,
  ObjectStage,
  ObjectClassView,
  StageAwaiting,
  StageGateView,
  TeamMemberRequest,
  TeamView,
  ProposalEffect,
  IssueLocation,
  IssueParty,
  IssueStatus,
  IssueSummary,
  JobRecord,
  MasterBudgetResponse,
  PackageSummary,
  PassportData,
  PassportUpdatePayload,
  QrStatusResponse,
  SiteSheets,
  RevisionDiffResponse,
  RfcItem,
  RoomPlanPuzzleReport,
  VisualRenderItem,
  WireVizDiagramItem,
  ReleaseCompare,
  ReleaseNext,
  ReleaseSummary,
  ShownProject,
  StartView,
  HandedAlbum,
  WorkFilesView,
  PlotObjectsView,
  PlotScene,
  WorkReturn,
} from "@/types/api";

export const UNAUTHORIZED_EVENT = "karkas:unauthorized";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  // Session cookie (HttpOnly, SameSite=Strict) is sent automatically for same-origin calls.
  const res = await fetch(url, { credentials: "same-origin", ...init });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // ignore non-json body
    }
    if (res.status === 401 && typeof window !== "undefined") {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    throw new ApiError(detail, res.status);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Where a return is decided on, by what it is a return of; a section otherwise. */
const RETURNS: Record<string, string> = { base: "base", object: "objects" };

export const api = {
  me: () => apiFetch<AuthMe>("/api/auth/me"),
  login: (token: string) =>
    apiFetch<AuthMe>("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    }),
  logout: () => apiFetch<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  health: () => apiFetch<HealthResponse>("/api/health"),
  getRestart: () => apiFetch<RestartAnnouncement>("/api/ops/restart"),
  getTemplateStatus: () => apiFetch<TemplateStatus>("/api/object/template"),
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
  getWorkFiles: () => apiFetch<WorkFilesView>("/api/work-files"),
  getPlotScene: () => apiFetch<PlotScene>("/api/objects/scene"),
  getPlotObjects: () => apiFetch<PlotObjectsView>("/api/objects"),
  /** An object's own file: measured and laid over the plot as a job; nothing changes yet. */
  returnPlotObject: (name: string, file: File) => {
    const form = new FormData();
    form.append("name", name);
    form.append("file", file);
    return apiFetch<JobRecord>("/api/objects/returns", { method: "POST", body: form });
  },
  listReleases: () => apiFetch<ReleaseSummary[]>("/api/releases"),
  getNextRelease: () => apiFetch<ReleaseNext>("/api/releases/next"),
  compareReleases: (a: number, b: number) =>
    apiFetch<ReleaseCompare>(`/api/releases/${a}/compare/${b}`),
  makeRelease: (note: string) =>
    apiFetch<{ number: number }>("/api/releases", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ note }),
    }),
  getShown: () => apiFetch<ShownProject>("/api/shown"),
  /** The first screen by what the person does: their part, the decisions, the purchase. */
  getStart: () => apiFetch<StartView>("/api/start"),
  markHanded: (album: string, release: number) =>
    apiFetch<HandedAlbum[]>("/api/handed", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ album, release }),
    }),
  unmarkHanded: (album: string, release: number) =>
    apiFetch<HandedAlbum[]>(`/api/handed/${album}/${release}`, { method: "DELETE" }),
  /** Another link for a handed album: the earlier one opens nothing. */
  renewHandedLink: (album: string) =>
    apiFetch<HandedAlbum[]>(`/api/handed/${album}/link`, { method: "POST" }),
  getSiteSheets: (code: string) => apiFetch<SiteSheets>(`/api/site/${code}`),
  /** A section's files back from the specialist: kept and compared, nothing is changed. */
  returnWorkFiles: (section: string, files: File[]) => {
    const form = new FormData();
    if (section === "base") {
      form.append("file", files[0]);
      return apiFetch<{ number: number }>("/api/base/returns", { method: "POST", body: form }).then(
        (kept) => apiFetch<WorkReturn>(`/api/base/returns/${kept.number}/view`),
      );
    }
    form.append("section", section);
    for (const file of files) form.append("files", file);
    return apiFetch<WorkReturn>("/api/section/returns", { method: "POST", body: form });
  },
  dismissWorkReturn: (section: string, number: number) =>
    apiFetch<WorkReturn>(`/api/${RETURNS[section] ?? "section"}/returns/${number}/dismiss`, {
      method: "POST",
    }),
  applyWorkReturn: (
    section: string,
    number: number,
    choice: { removeMissing: boolean; windows: boolean; taken: string[] },
  ) =>
    apiFetch<JobRecord>(`/api/${RETURNS[section] ?? "section"}/returns/${number}/apply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(
        section in RETURNS
          ? {
              confirm_base_geometry: true,
              windows: choice.windows,
              new: choice.taken,
              remove_missing: choice.removeMissing,
            }
          : { remove_missing: choice.removeMissing },
      ),
    }),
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
  admitPackage: (pkg: string, payload: { version: string; confirmed: boolean }) =>
    apiFetch<PackageSummary>(`/api/packages/${pkg}/admit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listIssues: (filters: { status?: string; room?: number; element?: string; mine?: boolean } = {}) => {
    const params = new URLSearchParams();
    if (filters.status) params.set("status", filters.status);
    if (filters.room != null) params.set("room", String(filters.room));
    if (filters.element) params.set("element", filters.element);
    if (filters.mine) params.set("mine", "true");
    const qs = params.toString();
    return apiFetch<IssueSummary[]>(`/api/issues${qs ? `?${qs}` : ""}`);
  },
  listActivity: () => apiFetch<ActivityItem[]>("/api/activity"),
  listLidarScans: () => apiFetch<RoomPlanPuzzleReport[]>("/api/lidar/scans"),
  getIssue: (id: number) => apiFetch<IssueDetail>(`/api/issues/${id}`),
  listIssueParties: () => apiFetch<IssueParty[]>("/api/issues/parties"),
  taskMetrics: (stage?: string) =>
    apiFetch<TaskMetrics>(`/api/tasks/metrics${stage ? `?stage=${encodeURIComponent(stage)}` : ""}`),
  createIssue: (payload: {
    title: string;
    description?: string;
    ball?: string;
    location?: Partial<IssueLocation>;
    originDomain?: DomainCode;
    affectedDomains?: DomainCode[];
    redZone?: boolean;
    /** Raised from the site as «it stops the work». */
    blocksWork?: boolean;
    files?: File[];
    /** Device-generated id: a retried submission returns the issue created first time. */
    clientId?: string;
  }) => {
    const form = new FormData();
    form.append("title", payload.title);
    if (payload.clientId) form.append("client_id", payload.clientId);
    form.append("description", payload.description ?? "");
    if (payload.ball) form.append("ball", payload.ball);
    if (payload.originDomain) form.append("origin_domain", payload.originDomain);
    form.append("affected_domains", JSON.stringify(payload.affectedDomains ?? []));
    form.append("red_zone", String(Boolean(payload.redZone)));
    form.append("blocks_work", String(Boolean(payload.blocksWork)));
    form.append("location", JSON.stringify(payload.location ?? {}));
    for (const file of payload.files ?? []) form.append("files", file);
    return apiFetch<IssueDetail>("/api/issues", { method: "POST", body: form });
  },
  commentIssue: (id: number, payload: { body: string; passBallTo?: string; files?: File[] }) => {
    const form = new FormData();
    form.append("body", payload.body);
    if (payload.passBallTo) form.append("pass_ball_to", payload.passBallTo);
    for (const file of payload.files ?? []) form.append("files", file);
    return apiFetch<IssueDetail>(`/api/issues/${id}/comments`, { method: "POST", body: form });
  },
  createProposal: (
    issueId: number,
    payload: { element_mark: string; width_mm?: number; height_mm?: number; sill_mm?: number; note?: string },
  ) =>
    apiFetch<IssueDetail>(`/api/issues/${issueId}/proposals`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  furnishPhotos: () => apiFetch<FurnishPhoto[]>("/api/furnish-photos"),
  assistProposal: (issueId: number) =>
    apiFetch<AssistantProposalDraft>(`/api/issues/${issueId}/assist`, { method: "POST" }),
  getProposalEffect: (issueId: number, proposalId: number) =>
    apiFetch<ProposalEffect>(`/api/issues/${issueId}/proposals/${proposalId}/effect`),
  retryProposalSummary: (issueId: number, proposalId: number) =>
    apiFetch<IssueDetail>(`/api/issues/${issueId}/proposals/${proposalId}/summary`, {
      method: "POST",
    }),
  decideProposal: (
    issueId: number,
    proposalId: number,
    payload: { decision: "accept" | "return" | "reject"; note?: string; confirm_base_geometry?: boolean },
  ) =>
    apiFetch<IssueDetail>(`/api/issues/${issueId}/proposals/${proposalId}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  dismissLidarScan: (scanId: string) =>
    apiFetch<RoomPlanPuzzleReport>(`/api/lidar/scans/${scanId}/dismiss`, { method: "POST" }),
  updateIssue: (
    id: number,
    payload: {
      status?: IssueStatus;
      ball?: string;
      note?: string;
      /** YYYY-MM-DD; "" clears it. */
      due_date?: string;
      affects_price?: boolean;
      affects_time?: boolean;
    },
  ) =>
    apiFetch<IssueDetail>(`/api/issues/${id}`, {
      method: "PATCH",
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
  getEhSection: () => apiFetch<EhSectionResponse>("/api/geometry/eh-section"),
  listWireViz: () => apiFetch<WireVizDiagramItem[]>("/api/wireviz"),
  listJobs: () => apiFetch<JobRecord[]>("/api/jobs"),
  triggerRebuild: (target: "all_eh" | "packages_only" = "all_eh", confirmBaseGeometry = false) =>
    apiFetch<JobRecord>("/api/jobs/rebuild", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target, confirm_base_geometry: confirmBaseGeometry }),
    }),
  getAiStatus: () => apiFetch<AiStatusResponse>("/api/ai/status"),
  /**
   * A question to the ИИ-ГИП, with files if any. `onStep` is told each thing it does while
   * the answer is prepared (the server sends them as lines of their own).
   */
  /** What was said on a recording, as text for the question's field. */
  aiHeard: async (audio: Blob, name: string): Promise<{ text: string }> => {
    const form = new FormData();
    form.append("audio", audio, name);
    const res = await fetch("/api/ai/heard", { method: "POST", credentials: "same-origin", body: form });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const data = (await res.json()) as { detail?: string };
        if (data.detail) detail = data.detail;
      } catch {
        // ignore non-json body
      }
      if (res.status === 401 && typeof window !== "undefined") {
        window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
      }
      throw new ApiError(detail, res.status);
    }
    return (await res.json()) as { text: string };
  },
  aiChat: async (
    message: string,
    history: AiChatMessage[],
    sessionId = "karkas-desk",
    files: File[] = [],
    onStep?: (step: string) => void,
  ): Promise<AiChatResponse> => {
    const init: RequestInit = { method: "POST", credentials: "same-origin" };
    if (files.length) {
      const form = new FormData();
      form.append("message", message);
      form.append("history", JSON.stringify(history));
      form.append("session_id", sessionId);
      for (const file of files) form.append("files", file);
      init.body = form;
      init.headers = { Accept: "application/x-ndjson" };
    } else {
      init.body = JSON.stringify({ message, history, session_id: sessionId });
      init.headers = { "Content-Type": "application/json", Accept: "application/x-ndjson" };
    }
    const res = await fetch("/api/ai/chat", init);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const data = (await res.json()) as { detail?: string };
        if (data.detail) detail = data.detail;
      } catch {
        // ignore non-json body
      }
      if (res.status === 401 && typeof window !== "undefined") {
        window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
      }
      throw new ApiError(detail, res.status);
    }
    const lined = (res.headers.get("content-type") ?? "").includes("ndjson");
    if (!lined || !res.body) return (await res.json()) as AiChatResponse;
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let rest = "";
    let done: AiChatResponse | undefined;
    for (;;) {
      const { value, done: ended } = await reader.read();
      rest += decoder.decode(value ?? new Uint8Array(), { stream: !ended });
      const lines = rest.split("\n");
      rest = lines.pop() ?? "";
      for (const line of lines) {
        if (!line.trim()) continue;
        const item = JSON.parse(line) as { step?: string; done?: AiChatResponse; error?: string };
        if (item.step) onStep?.(item.step);
        if (item.error) throw new ApiError(item.error, 502);
        if (item.done) done = item.done;
      }
      if (ended) break;
    }
    if (!done) throw new ApiError("ИИ-ГИП не ответил: повторите вопрос.", 502);
    return done;
  },
  applyAiProposal: (proposalId: string, confirmBaseGeometry = false) =>
    apiFetch<AiApplyResponse>(`/api/ai/proposals/${proposalId}/apply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm_base_geometry: confirmBaseGeometry }),
    }),
  uploadLidarScan: (file: File, roomNum: number | null) => {
    const form = new FormData();
    form.append("file", file);
    if (roomNum !== null) {
      form.append("room_num", String(roomNum));
    }
    return apiFetch<RoomPlanPuzzleReport>("/api/lidar/upload", {
      method: "POST",
      body: form,
    });
  },
  loadDemoLidar: () =>
    apiFetch<RoomPlanPuzzleReport>("/api/lidar/demo", {
      method: "POST",
    }),
  applyLidarScan: (scanId: string, confirmBaseGeometry: boolean, selectedElements?: string[]) =>
    apiFetch<JobRecord>(`/api/lidar/scans/${scanId}/apply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        selected_elements: selectedElements ?? null,
        confirm_base_geometry: confirmBaseGeometry,
      }),
    }),
  getBomPreview: (pkg: string) =>
    apiFetch<BomPreviewResponse>(`/api/packages/${pkg}/bom-preview`),
  getRevisionDiff: (pkg: string) =>
    apiFetch<RevisionDiffResponse>(`/api/packages/${pkg}/revisions-diff`),
  searchDatasheets: (q: string) =>
    apiFetch<DatasheetSearchResponse>(`/api/datasheets/search?q=${encodeURIComponent(q)}`),
  getBudget: () => apiFetch<MasterBudgetResponse>("/api/budget"),
  listVisuals: () => apiFetch<VisualRenderItem[]>("/api/visuals"),

  // Assignments
  getTaskBoard: () => apiFetch<TaskBoard>("/api/tasks/board"),
  listTasks: (filters: { stage?: string; mine?: boolean } = {}) => {
    const params = new URLSearchParams();
    if (filters.stage) params.set("stage", filters.stage);
    if (filters.mine) params.set("mine", "true");
    const qs = params.toString();
    return apiFetch<TaskSummary[]>(`/api/tasks${qs ? `?${qs}` : ""}`);
  },
  listApprovedResults: () => apiFetch<ApprovedResult[]>("/api/tasks/results"),
  getTask: (id: number) => apiFetch<TaskDetail>(`/api/tasks/${id}`),
  createTask: (payload: TaskCreatePayload) =>
    apiFetch<TaskDetail>("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  issueStage: (stage: string) =>
    apiFetch<TaskSummary[]>(`/api/tasks/stages/${stage}/issue`, { method: "POST" }),
  confirmTaskInputs: (id: number) =>
    apiFetch<TaskDetail>(`/api/tasks/${id}/inputs/confirm`, { method: "POST" }),
  submitTaskResult: (id: number, payload: { files: File[]; note: string; madeBy: string }) => {
    const form = new FormData();
    payload.files.forEach((f) => form.append("files", f));
    form.append("note", payload.note);
    form.append("made_by", payload.madeBy);
    return apiFetch<TaskDetail>(`/api/tasks/${id}/results`, { method: "POST", body: form });
  },
  /** The views the design assignment needs, with photos of the model for each. */
  taskViews: (id: number) => apiFetch<TaskViewSlot[]>(`/api/tasks/${id}/views`),
  /** Hand in room views: a new picture or a model photo per view; the rest stay as they were. */
  submitTaskViews: (id: number, picks: Record<string, File | string>) => {
    const form = new FormData();
    for (const [key, pick] of Object.entries(picks)) {
      if (typeof pick === "string") form.append(`photo:${key}`, pick);
      else form.append(`file:${key}`, pick);
    }
    return apiFetch<TaskDetail>(`/api/tasks/${id}/views`, { method: "POST", body: form });
  },
  /** Standing instructions of the ИИ-ГИП, how each went, and the summary of the day. */
  aiRoutines: () => apiFetch<AiRoutines>("/api/ai/routines"),
  setAiRoutine: (key: string, enabled: boolean) =>
    apiFetch<AiRoutines>(`/api/ai/routines/${key}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    }),
  notifications: () => apiFetch<Notifications>("/api/notifications"),
  readNotifications: (id?: number) =>
    apiFetch<Notifications>(`/api/notifications/read${id === undefined ? "" : `?id=${id}`}`, { method: "POST" }),
  saveNotificationPrefs: (prefs: NotificationPrefs) =>
    apiFetch<Notifications>("/api/notifications/prefs", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(prefs),
    }),
  sendSelfLink: (link: string, title: string) =>
    apiFetch<Notifications>("/api/notifications/self", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ link, title }),
    }),
  linkTelegram: () => apiFetch<{ link: string }>("/api/notifications/telegram/link", { method: "POST" }),
  unlinkTelegram: () => apiFetch<Notifications>("/api/notifications/telegram/unlink", { method: "POST" }),
  designViews: () => apiFetch<DesignViews>("/api/design/views"),
  showViewsToClient: () => apiFetch<DesignViews>("/api/design/show", { method: "POST" }),
  closeViewsShowing: () => apiFetch<DesignViews>("/api/design/show/close", { method: "POST" }),
  designMaterials: () => apiFetch<DesignMaterials>("/api/design/materials"),
  enterFor: (
    id: number,
    payload: {
      kind: "result" | "inputs" | "question";
      receivedVia: string;
      receivedOn: string;
      body: string;
      files: File[];
      finalConfirmed: boolean;
      madeBy: string;
    },
  ) => {
    const form = new FormData();
    form.append("kind", payload.kind);
    form.append("received_via", payload.receivedVia);
    form.append("received_on", payload.receivedOn);
    form.append("body", payload.body);
    form.append("final_confirmed", String(payload.finalConfirmed));
    form.append("made_by", payload.madeBy);
    payload.files.forEach((f) => form.append("files", f));
    return apiFetch<TaskDetail>(`/api/tasks/${id}/proxy`, { method: "POST", body: form });
  },
  approveTask: (id: number, version: number) => {
    const form = new FormData();
    form.append("version", String(version));
    return apiFetch<TaskDetail>(`/api/tasks/${id}/approve`, { method: "POST", body: form });
  },
  signTask: (
    id: number,
    payload: {
      decision: "signed" | "returned";
      note: string;
      via?: string;
      on?: string;
      files?: File[];
    },
  ) => {
    const form = new FormData();
    form.append("decision", payload.decision);
    form.append("note", payload.note);
    if (payload.via) form.append("via", payload.via);
    if (payload.on) form.append("on", payload.on);
    (payload.files ?? []).forEach((f) => form.append("files", f));
    return apiFetch<TaskDetail>(`/api/tasks/${id}/sign`, { method: "POST", body: form });
  },
  returnTask: (id: number, note: string) => {
    const form = new FormData();
    form.append("note", note);
    return apiFetch<TaskDetail>(`/api/tasks/${id}/return`, { method: "POST", body: form });
  },
  commentTask: (id: number, body: string) => {
    const form = new FormData();
    form.append("body", body);
    return apiFetch<TaskDetail>(`/api/tasks/${id}/comments`, { method: "POST", body: form });
  },
  getAiDesk: () => apiFetch<AiDesk>("/api/ai/desk"),
  getObjectStage: () => apiFetch<ObjectStage>("/api/object/stage"),
  getTeam: () => apiFetch<TeamView>("/api/team"),
  addTeamMember: (body: TeamMemberRequest) =>
    apiFetch<TeamView>("/api/team/members", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  updateTeamMember: (id: number, body: TeamMemberRequest) =>
    apiFetch<TeamView>(`/api/team/members/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  inviteMember: (id: number) =>
    apiFetch<{ link: string; expires_at: string }>(`/api/team/members/${id}/invite`, { method: "POST" }),
  revokeMember: (id: number) => apiFetch<TeamView>(`/api/team/members/${id}/revoke`, { method: "POST" }),
  addSection: (name: string) =>
    apiFetch<TeamView>("/api/team/sections", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }),
  getInvite: (token: string) => apiFetch<InviteInfo>(`/api/auth/invite/${encodeURIComponent(token)}`),
  join: (token: string, name: string) =>
    apiFetch<AuthMe>("/api/auth/join", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, name }),
    }),
  getStageGate: (stage: string) => apiFetch<StageGateView>(`/api/object/gates/${stage}`),
  sendStagePackage: (stage: string) =>
    apiFetch<StageGateView>(`/api/object/gates/${stage}/send`, { method: "POST" }),
  getObjectClass: () => apiFetch<ObjectClassView>("/api/object/class"),
  confirmObjectClass: (key: string) =>
    apiFetch<ObjectClassView>("/api/object/class", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ object_class: key }),
    }),
  awaitingSignature: () => apiFetch<StageAwaiting[]>("/api/object/awaiting-signature"),
  signStage: (
    stage: string,
    payload: {
      signer: string;
      decision: "signed" | "returned";
      note: string;
      via?: string;
      on?: string;
      files?: File[];
      norm?: string;
      place?: string;
      due?: string;
    },
  ) => {
    const form = new FormData();
    form.append("signer", payload.signer);
    form.append("decision", payload.decision);
    form.append("note", payload.note);
    if (payload.via) form.append("via", payload.via);
    if (payload.on) form.append("on", payload.on);
    if (payload.norm) form.append("norm", payload.norm);
    if (payload.place) form.append("place", payload.place);
    if (payload.due) form.append("due", payload.due);
    (payload.files ?? []).forEach((f) => form.append("files", f));
    return apiFetch<StageGateView>(`/api/object/gates/${stage}/sign`, { method: "POST", body: form });
  },
  instructAi: (payload: { text?: string; key?: string }) =>
    apiFetch<TaskDetail>("/api/ai/assignments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  retryAi: (id: number) => apiFetch<TaskDetail>(`/api/ai/assignments/${id}/retry`, { method: "POST" }),
};
