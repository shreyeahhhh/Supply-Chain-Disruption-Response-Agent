/** One typed function per backend endpoint (T10 API plus the documented read-only additions A1/A2). */
import { request } from "./client";
import type {
  CaseSubmissionResponse,
  ChunkDetail,
  ReferenceData,
  IdentitiesResponse,
  KnowledgeSourcesResponse,
  Me,
  QuestionResponse,
  ReadyResponse,
  RunDetail,
  RunHistory,
  RunReport,
  AdminEvent,
  AdminSettings,
  AdminUser,
  DraftPreview,
  KnowledgeDecision,
  KnowledgeDraft,
  NoticeReading,
  SettingsVersion,
  RecoveryAnalysis,
  RunSummary,
  WorkflowStatus,
} from "./types";

export const identityApi = {
  /** A2: demo identity directory (no identity required; 404 when disabled on the backend). */
  identities: (signal?: AbortSignal) => request<IdentitiesResponse>("/identities", { identity: null, signal }),
  /** A1: the user the given (or stored) X-User-Id resolves to. */
  me: (identity?: string, signal?: AbortSignal) =>
    request<Me>("/me", { identity, quiet401: identity !== undefined, signal }),
};

export const systemApi = {
  health: () => request<{ status: string; timestamp: string }>("/health", { identity: null }),
  ready: (signal?: AbortSignal) => request<ReadyResponse>("/ready", { signal }),
};

export const runsApi = {
  list: (params: { status?: WorkflowStatus; case_id?: string; limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    request<RunSummary[]>("/runs", { query: params, signal }),
  get: (runId: string, signal?: AbortSignal) => request<RunDetail>(`/runs/${encodeURIComponent(runId)}`, { signal }),
  history: (runId: string, signal?: AbortSignal) =>
    request<RunHistory>(`/runs/${encodeURIComponent(runId)}/history`, { signal }),
  report: (runId: string, signal?: AbortSignal) =>
    request<RunReport>(`/runs/${encodeURIComponent(runId)}/report`, { signal }),
  /** Uploads the signal as a .json file exactly as POST /cases expects (multipart field "file"). */
  submit: (file: File) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return request<CaseSubmissionResponse>("/cases", { method: "POST", form });
  },
  decide: (runId: string, body: { decision: "approve" | "reject" | "request_changes"; rationale: string;
    scenario_id?: string }) => request<RunDetail>(`/runs/${encodeURIComponent(runId)}/decision`, { json: body }),
  review: (runId: string, body: { action: "retry_retrieval" | "regenerate" | "close" | "escalate"; rationale: string }) =>
    request<RunDetail>(`/runs/${encodeURIComponent(runId)}/manual-review`, { json: body }),
  consult: (runId: string, body: { consulted_user_id: string; notes: string }) =>
    request<Record<string, unknown>>(`/runs/${encodeURIComponent(runId)}/manual-review/consultations`, { json: body }),
  /** Recovery Advisor: advisory analysis during further review (changes nothing in the run). */
  analyseRecovery: (runId: string) =>
    request<RecoveryAnalysis>(`/runs/${encodeURIComponent(runId)}/recovery-analysis`, { method: "POST" }),
  recoveryAnalyses: (runId: string, signal?: AbortSignal) =>
    request<RecoveryAnalysis[]>(`/runs/${encodeURIComponent(runId)}/recovery-analyses`, { signal }),
};

export const knowledgeApi = {
  sources: (params: { approval_status?: string; as_of?: string } = {}, signal?: AbortSignal) =>
    request<KnowledgeSourcesResponse>("/knowledge/sources", { query: params, signal }),
  ask: (body: { question: string; as_of?: string }) => request<QuestionResponse>("/knowledge/ask", { json: body }),
  /** A6: the cited passage with document, version, section, page, tags and validity on ``as_of``. */
  chunk: (chunkId: string, asOf?: string, signal?: AbortSignal) =>
    request<ChunkDetail>(`/knowledge/chunks/${encodeURIComponent(chunkId)}`, { query: { as_of: asOf }, signal }),
};

/** Administration (Administrator): users and approved settings; every change needs a reason. */
export const adminApi = {
  users: (signal?: AbortSignal) => request<AdminUser[]>("/admin/users", { signal }),
  createUser: (body: { user_id: string; display_name: string; role: string; reason: string }) =>
    request<AdminUser>("/admin/users", { json: body }),
  updateUser: (userId: string, body: { role?: string; active?: boolean; display_name?: string; reason: string }) =>
    request<AdminUser>(`/admin/users/${encodeURIComponent(userId)}`, { method: "PATCH", json: body }),
  settings: (signal?: AbortSignal) => request<AdminSettings>("/admin/settings", { signal }),
  changeSettings: (body: { values: Record<string, string | number>; reason: string }) =>
    request<AdminSettings>("/admin/settings", { method: "PUT", json: body }),
  settingsHistory: (signal?: AbortSignal) => request<SettingsVersion[]>("/admin/settings/history", { signal }),
  events: (signal?: AbortSignal) => request<AdminEvent[]>("/admin/events", { signal }),
};

/** Knowledge approval (Domain Expert decides; Administrator and Compliance can view). */
export const approvalsApi = {
  drafts: (signal?: AbortSignal) => request<KnowledgeDraft[]>("/knowledge/drafts", { signal }),
  preview: (docId: string, version: number, signal?: AbortSignal) =>
    request<DraftPreview>(`/knowledge/drafts/${encodeURIComponent(docId)}/${version}/preview`, { signal }),
  approve: (docId: string, version: number, reason: string) =>
    request<KnowledgeDecision>(`/knowledge/drafts/${encodeURIComponent(docId)}/${version}/approve`, { json: { reason } }),
  reject: (docId: string, version: number, reason: string) =>
    request<KnowledgeDecision>(`/knowledge/drafts/${encodeURIComponent(docId)}/${version}/reject`, { json: { reason } }),
  retire: (docId: string, version: number, reason: string) =>
    request<KnowledgeDecision>(`/knowledge/sources/${encodeURIComponent(docId)}/${version}/retire`, { json: { reason } }),
};

/** Notice Reader: read a supplier's notice (PDF/.txt file or pasted text). Read-only; creates nothing. */
export const noticesApi = {
  read: (input: { file: File } | { text: string }) => {
    const form = new FormData();
    if ("file" in input) form.append("file", input.file, input.file.name);
    else form.append("text", input.text);
    return request<NoticeReading>("/notices/read", { method: "POST", form });
  },
};

/** A3: master data as stored (suppliers, inventory items, logistics options). */
export const referenceApi = {
  get: (signal?: AbortSignal) => request<ReferenceData>("/reference", { signal }),
};
