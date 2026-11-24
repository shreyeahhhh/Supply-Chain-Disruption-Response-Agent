/**
 * Pure helpers for the Overview. They only count, filter, order and label values returned by the backend
 * (GET /runs, GET /runs/{id}/history, GET /knowledge/sources). No business result (feasibility, ranking,
 * selection, cost) is computed here, and nothing is invented: an empty input gives empty output.
 */
import type { KnowledgeSource, RunHistory, RunSummary, WorkflowStatus } from "@/api/types";
import { nodeLabel, OPEN_STATUSES, REVIEW_REASON_LABELS, SEVERITY_META, STATUS_META, type Severity } from "@/lib/status";
import { OUTCOME_LABELS, TRIGGER_LABELS } from "@/features/workspace/labels";

export type Period = "all" | "7d" | "30d";

export interface QueueFilters {
  status: "all" | "open" | WorkflowStatus;
  severity: "all" | Severity;
  supplier: "all" | string;
  period: Period;
  search: string;
  mineOnly: boolean;
}

export const DEFAULT_FILTERS: QueueFilters = {
  status: "all", severity: "all", supplier: "all", period: "all", search: "", mineOnly: false,
};

export function withinPeriod(iso: string, period: Period, now: Date = new Date()): boolean {
  if (period === "all") return true;
  const days = period === "7d" ? 7 : 30;
  return now.getTime() - new Date(iso).getTime() <= days * 86_400_000;
}

export function filterRuns(runs: RunSummary[], f: QueueFilters, userId: string | null, now?: Date): RunSummary[] {
  const q = f.search.trim().toLowerCase();
  return runs.filter((r) => {
    if (f.mineOnly && r.submitted_by !== userId) return false;
    if (f.status === "open" && !OPEN_STATUSES.includes(r.status)) return false;
    if (f.status !== "all" && f.status !== "open" && r.status !== f.status) return false;
    if (f.severity !== "all" && r.severity !== f.severity) return false;
    if (f.supplier !== "all" && r.affected_supplier_id !== f.supplier) return false;
    if (!withinPeriod(r.created_at, f.period, now)) return false;
    if (q) {
      const hay = [r.case_id, r.affected_supplier_id, r.affected_supplier_name, r.affected_item_id,
        r.affected_item_description, r.disruption_type, r.run_id].filter(Boolean).join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

/** Queue order: cases needing action first (by workflow status), then severity, then most recently updated. */
export function queueOrder(a: RunSummary, b: RunSummary): number {
  const s = STATUS_META[a.status].order - STATUS_META[b.status].order;
  if (s !== 0) return s;
  const sa = a.severity && a.severity in SEVERITY_META ? SEVERITY_META[a.severity as Severity].order : 9;
  const sb = b.severity && b.severity in SEVERITY_META ? SEVERITY_META[b.severity as Severity].order : 9;
  if (sa !== sb) return sa - sb;
  return b.updated_at.localeCompare(a.updated_at);
}

export function countBy<T extends string>(values: Array<T | null | undefined>): Map<T, number> {
  const out = new Map<T, number>();
  for (const v of values) if (v) out.set(v, (out.get(v) ?? 0) + 1);
  return out;
}

export function suppliersOf(runs: RunSummary[]): Array<{ id: string; name: string }> {
  const map = new Map<string, string>();
  for (const r of runs) {
    if (r.affected_supplier_id) map.set(r.affected_supplier_id, r.affected_supplier_name ?? r.affected_supplier_id);
  }
  return [...map].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
}

// ---- knowledge health -----------------------------------------------------------------------------------
export interface KnowledgeHealth {
  total: number;
  approved: number;
  usable: number;
  notUsable: Array<{ doc_id: string; version: number; name: string; validity: string }>;
  indexed: number;
}

export function knowledgeHealth(sources: KnowledgeSource[]): KnowledgeHealth {
  return {
    total: sources.length,
    approved: sources.filter((s) => s.approval_status === "approved").length,
    usable: sources.filter((s) => s.validity === "usable").length,
    notUsable: sources.filter((s) => s.approval_status === "approved" && s.validity !== "usable")
      .map((s) => ({ doc_id: s.doc_id, version: s.version, name: s.name, validity: s.validity })),
    indexed: sources.filter((s) => s.indexed).length,
  };
}

// ---- activity derived from run histories -------------------------------------------------------------------
export type ActivityTone = "neutral" | "info" | "success" | "warning" | "danger" | "accent";

export type ActivityCategory = "submission" | "transition" | "generation" | "validation" | "decision" | "review" | "error";

export const ACTIVITY_CATEGORIES: Record<ActivityCategory, string> = {
  submission: "Case submissions",
  transition: "Workflow transitions",
  generation: "Scenario generation",
  validation: "Validation results",
  decision: "Manager decisions",
  review: "Further review",
  error: "Errors",
};

export interface ActivityItem {
  id: string;
  at: string;
  runId: string;
  caseId: string | null;
  kind: "submission" | "workflow" | "decision" | "consultation" | "error";
  /** Finer grouping used by Activity History filters. */
  category: ActivityCategory;
  title: string;
  detail?: string;
  actorId?: string;
  tone: ActivityTone;
  /** Generation and routing metadata (attempts, token counts, applied routes); Activity History hides it by default. */
  technical?: boolean;
}

const DECISION_TITLES: Record<string, string> = {
  approve: "Plan approved",
  reject: "All plans rejected",
  request_changes: "New plans requested",
  regenerate: "Further review: new plans requested",
  retry_retrieval: "Further review: document search repeated",
  close: "Further review: case closed",
  escalate: "Further review: case escalated",
};

function str(v: unknown): string | undefined {
  return typeof v === "string" ? v : undefined;
}

const REVIEW_DECISIONS = new Set(["regenerate", "retry_retrieval", "close", "escalate"]);

/**
 * Activity items from one run's recorded history. The default set is the Overview's compact feed; ``detailed``
 * adds every completed workflow node, each generation attempt, each manual review opened and every recorded
 * error (Activity History). Only recorded values are used; nothing is inferred.
 */
export function activityFromHistory(h: RunHistory, opts: { detailed?: boolean } = {}): ActivityItem[] {
  const runId = h.run.run_id;
  const caseId = h.run.case_id;
  const detailed = !!opts.detailed;
  const items: ActivityItem[] = [{
    id: `${runId}:submitted`, at: h.run.created_at, runId, caseId, kind: "submission", category: "submission",
    title: "Disruption submitted", actorId: h.run.submitted_by, tone: "neutral",
  }];
  for (const e of h.node_events) {
    const node = str(e.node) ?? "";
    const status = str(e.status);
    const route = str(e.route);
    const at = str(e.finished_at) ?? str(e.started_at) ?? h.run.created_at;
    const detail = (e.detail ?? {}) as Record<string, unknown>;
    const id = `${runId}:${String(e.step)}:${node}`;
    if (status === "interrupted") {
      items.push({ id, at, runId, caseId, kind: "workflow", category: node === "manager_approval" ? "transition" : "review",
        tone: "warning", title: node === "manager_approval" ? "Waiting for manager approval" : "Waiting for further review" });
    } else if (status === "failed" && node !== "signal_intake") { // intake rejections come from run errors below
      items.push({ id, at, runId, caseId, kind: "error", category: "error", tone: "danger", title: `Stopped at “${nodeLabel(node)}”`,
        detail: str(detail.error_code) });
    } else if (status === "succeeded") {
      if (route === "manual_review") {
        items.push({ id, at, runId, caseId, kind: "workflow", category: "transition", tone: "danger",
          title: `Sent for further review after “${nodeLabel(node)}”` });
      } else if (node === "scenario_generation") {
        items.push({ id, at, runId, caseId, kind: "workflow", category: "generation", tone: "info", title: "Response plans drafted",
          detail: typeof detail.scenarios === "number" ? `${detail.scenarios} plans · attempt ${String(detail.attempt_in_budget ?? "")}` : undefined });
      } else if (node === "constraint_validation") {
        const feasible = detail.feasible, total = detail.scenarios, distinct = detail.distinct_feasible;
        items.push({ id, at, runId, caseId, kind: "workflow", category: "validation", tone: route === "regenerate" ? "warning" : "info",
          title: route === "regenerate" ? "Fewer than two plans eligible for approval; drafting new plans" : "Plans checked against company rules",
          detail: typeof feasible === "number" && typeof total === "number"
            ? `${feasible} of ${total} plans eligible for approval${detailed && typeof distinct === "number" ? ` (${distinct} distinct)` : ""}`
            : undefined });
      } else if (node === "risk_comparison") {
        items.push({ id, at, runId, caseId, kind: "workflow", category: "transition", tone: "info", title: "Eligible plans compared" });
      } else if (node === "reporting") {
        items.push({ id, at, runId, caseId, kind: "workflow", category: "transition", tone: "success", title: "Final report issued" });
      } else if (detailed && node === "signal_intake") {
        items.push({ id, at, runId, caseId, kind: "workflow", category: "transition", tone: "neutral", title: "Disruption report accepted" });
      } else if (detailed && node === "supplier_context") {
        const flags = Array.isArray(detail.data_flags) ? detail.data_flags.length : null;
        items.push({ id, at, runId, caseId, kind: "workflow", category: "transition", tone: "neutral", title: "Supplier data gathered",
          detail: flags === null ? undefined : flags ? `${flags} data flag(s)` : "no data flags" });
      } else if (detailed && node === "policy_retrieval") {
        items.push({ id, at, runId, caseId, kind: "workflow", category: "transition", tone: "neutral", title: "Supporting documents found",
          detail: typeof detail.overall === "string" && detail.overall !== "evidenced" ? `evidence ${detail.overall.replace(/_/g, " ")}` : undefined });
      } else if (detailed && node === "manager_approval") {
        items.push({ id, at, runId, caseId, kind: "workflow", category: "transition", tone: "neutral",
          technical: true, title: "Manager decision applied", detail: route ? `route: ${route.replace(/_/g, " ")}` : undefined });
      } else if (detailed && node === "manual_review") {
        items.push({ id, at, runId, caseId, kind: "workflow", category: "review", tone: "neutral", technical: true, title: "Further review decision applied",
          detail: route ? `route: ${route.replace(/_/g, " ")}` : undefined });
      }
    }
  }
  if (detailed) {
    for (const a of h.generation_attempts) {
      const trigger = str(a.trigger) ?? "";
      const outcome = str(a.outcome);
      const tokens = typeof a.prompt_tokens === "number" && typeof a.completion_tokens === "number"
        ? `${a.prompt_tokens.toLocaleString()} prompt / ${a.completion_tokens.toLocaleString()} completion tokens` : null;
      items.push({ id: `${runId}:attempt:${String(a.budget_seq)}:${String(a.attempt_in_budget)}`, at: str(a.started_at) ?? h.run.created_at,
        runId, caseId, kind: "workflow", category: "generation", technical: true, tone: !outcome || outcome === "scenarios_generated" ? "info" : "warning",
        title: `Generation attempt ${String(a.attempt_in_budget)} (budget ${String(a.budget_seq)})`,
        detail: [TRIGGER_LABELS[trigger] ?? trigger.replace(/_/g, " "), outcome ? OUTCOME_LABELS[outcome] ?? outcome.replace(/_/g, " ") : null, tokens].filter(Boolean).join(" · ") });
    }
    for (const r of h.review_cases) {
      const code = str(r.reason_code) ?? "";
      items.push({ id: `${runId}:review:${String(r.review_seq)}`, at: str(r.opened_at) ?? h.run.updated_at, runId, caseId,
        kind: "workflow", category: "review", tone: "danger", title: `Further review ${String(r.review_seq)} opened`,
        detail: REVIEW_REASON_LABELS[code] ?? code.replace(/_/g, " ") });
    }
  }
  for (const d of h.decisions) {
    const decision = str(d.decision) ?? "";
    items.push({ id: `${runId}:decision:${String(d.decision_seq)}`, at: str(d.decided_at) ?? h.run.updated_at, runId, caseId,
      kind: "decision", category: REVIEW_DECISIONS.has(decision) ? "review" : "decision",
      title: DECISION_TITLES[decision] ?? "Decision recorded", detail: str(d.rationale),
      actorId: str(d.actor_id), tone: decision === "approve" ? "success" : decision === "reject" ? "danger" : "accent" });
  }
  for (const c of h.consultations) {
    items.push({ id: `${runId}:consult:${String(c.consulted_user_id)}:${String(c.review_seq)}`, at: str(c.consulted_at) ?? h.run.updated_at,
      runId, caseId, kind: "consultation", category: "review", title: "Domain Expert consulted", detail: str(c.notes),
      actorId: str(c.recorded_by), tone: "accent" });
  }
  for (const err of h.errors) {
    const node = str(err.node) ?? "";
    if (node === "signal_intake") {
      items.push({ id: `${runId}:error:${String(err.step)}`, at: str(err.created_at) ?? h.run.updated_at, runId, caseId,
        kind: "error", category: "error", title: "Disruption report rejected", detail: str(err.error_code), tone: "danger" });
    } else if (detailed) {
      items.push({ id: `${runId}:error:${String(err.step)}:${node}`, at: str(err.created_at) ?? h.run.updated_at, runId, caseId,
        kind: "error", category: "error", title: `Error at “${nodeLabel(node)}”`,
        detail: [str(err.error_code), str(err.message)].filter(Boolean).join(": "), tone: "danger" });
    }
  }
  return items;
}

export function mergeActivity(histories: RunHistory[], limit = 8, opts: { detailed?: boolean } = {}): ActivityItem[] {
  const seen = new Set<string>();
  return histories.flatMap((h) => activityFromHistory(h, opts))
    .filter((i) => (seen.has(i.id) ? false : (seen.add(i.id), true)))
    .sort((a, b) => b.at.localeCompare(a.at))
    .slice(0, limit);
}

export function statusLabel(s: WorkflowStatus): string {
  return STATUS_META[s].label;
}

// ---- role dashboards ------------------------------------------------------------------------------------------------

/** Statuses that wait for a Supply-Chain Manager. */
export const DECISION_STATUSES: WorkflowStatus[] = ["awaiting_approval", "manual_review"];

/**
 * Urgency order for decisions: the earliest required delivery date first (cases without one last), then severity,
 * then the oldest submission. Ordering only; it does not change or rank any plan.
 */
export function urgencyOrder(a: RunSummary, b: RunSummary): number {
  const da = a.required_by_date ?? "9999-12-31";
  const db = b.required_by_date ?? "9999-12-31";
  if (da !== db) return da.localeCompare(db);
  const sa = severityOrder(a.severity), sb = severityOrder(b.severity);
  if (sa !== sb) return sa - sb;
  return a.created_at.localeCompare(b.created_at);
}

function severityOrder(v: string | null | undefined): number {
  return v && v in SEVERITY_META ? SEVERITY_META[v as Severity].order : 9;
}

/** Cases waiting for a manager, most urgent first. */
export function decisionQueue(runs: RunSummary[]): RunSummary[] {
  return runs.filter((r) => DECISION_STATUSES.includes(r.status)).sort(urgencyOrder);
}

function localDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Whole days from today to an ISO date (negative when the date has passed). */
export function daysUntil(isoDate: string, now: Date = new Date()): number {
  return Math.round((Date.parse(`${isoDate}T00:00:00Z`) - Date.parse(`${localDay(now)}T00:00:00Z`)) / 86_400_000);
}

/** "in 14 days", "today", "2 days ago" for a required delivery date. */
export function dueLabel(isoDate: string | null | undefined, now: Date = new Date()): string | null {
  if (!isoDate) return null;
  const d = daysUntil(isoDate, now);
  if (d === 0) return "today";
  if (d > 0) return `in ${d} ${d === 1 ? "day" : "days"}`;
  return `${-d} ${d === -1 ? "day" : "days"} ago`;
}

export interface ConsultationItem { runId: string; caseId: string | null; at: string; recordedBy: string; notes: string; reviewSeq: number | null }

/** Consultations actually recorded with this expert (consulted_user_id), newest first. Nothing else is inferred. */
export function consultationsFor(histories: RunHistory[], userId: string): ConsultationItem[] {
  const out: ConsultationItem[] = [];
  for (const h of histories) {
    for (const c of h.consultations) {
      if (String(c.consulted_user_id) !== userId) continue;
      out.push({ runId: h.run.run_id, caseId: h.run.case_id, at: String(c.consulted_at ?? ""), recordedBy: String(c.recorded_by ?? ""),
        notes: String(c.notes ?? ""), reviewSeq: typeof c.review_seq === "number" ? c.review_seq : null });
    }
  }
  return out.sort((a, b) => b.at.localeCompare(a.at));
}

export interface DecisionItem { runId: string; caseId: string | null; at: string; actorId: string; decision: string; rationale: string; kind: string }

/** Recorded decisions (approvals and further-review actions), newest first; optionally only one person's. */
export function recordedDecisions(histories: RunHistory[], actorId?: string): DecisionItem[] {
  const out: DecisionItem[] = [];
  for (const h of histories) {
    for (const d of h.decisions) {
      if (actorId && String(d.actor_id) !== actorId) continue;
      out.push({ runId: h.run.run_id, caseId: h.run.case_id, at: String(d.decided_at ?? ""), actorId: String(d.actor_id ?? ""),
        decision: String(d.decision ?? ""), rationale: String(d.rationale ?? ""), kind: String(d.kind ?? "") });
    }
  }
  return out.sort((a, b) => b.at.localeCompare(a.at));
}
