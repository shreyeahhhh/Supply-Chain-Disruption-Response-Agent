/**
 * Role-specific Overview content. Every number is a count over backend data already loaded by useOverviewData;
 * nothing is estimated or invented. Clicking a KPI applies the matching queue filter.
 */
import type { Role, RunSummary } from "@/api/types";
import type { Tone } from "@/components/ui";
import { EVIDENCE_REASONS, REVIEW_REASON_LABELS, OPEN_STATUSES, severityMeta, STATUS_META } from "@/lib/status";
import { knowledgeHealth, type QueueFilters } from "./derive";
import type { OverviewData } from "./useOverviewData";

export interface Kpi {
  key: string;
  label: string;
  value: number | string | null; // null while loading
  caption: string;
  tone?: Tone;
  filter?: Partial<QueueFilters>;
  href?: string;
}

export interface ActionItem {
  key: string;
  title: string;
  meta: string;
  tone: Tone;
  href: string;
}

interface Ctx {
  data: OverviewData;
  userId: string;
}

const by = (runs: RunSummary[], ...statuses: RunSummary["status"][]) => runs.filter((r) => statuses.includes(r.status));
const label = (r: RunSummary) => r.case_id ?? `Run ${r.run_id.slice(0, 8)}`;
const reasonOf = (data: OverviewData, r: RunSummary) => {
  const code = data.details.get(r.run_id)?.pending_action?.reason_code ?? null;
  return code ? (REVIEW_REASON_LABELS[code] ?? code) : null;
};
const reasonCode = (data: OverviewData, r: RunSummary) => data.details.get(r.run_id)?.pending_action?.reason_code ?? null;
const sev = (r: RunSummary) => severityMeta(r.severity)?.label;
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export function welcomeLine(role: Role, { data, userId }: Ctx): string {
  const runs = data.runs;
  if (!data.runsQuery.isSuccess) return "Loading the current operational picture…";
  switch (role) {
    case "supply_chain_manager": {
      const n = by(runs, "awaiting_approval", "manual_review").length;
      return n ? `${plural(n, "case")} need${n === 1 ? "s" : ""} your decision.` : "No cases need your decision right now.";
    }
    case "business_user": {
      const mine = runs.filter((r) => r.submitted_by === userId);
      const open = mine.filter((r) => OPEN_STATUSES.includes(r.status)).length;
      return mine.length ? `You have submitted ${plural(mine.length, "disruption")}; ${open} still in the workflow.`
        : "You have not submitted a disruption yet.";
    }
    case "domain_expert": {
      const reviews = by(runs, "manual_review");
      const evidence = reviews.filter((r) => EVIDENCE_REASONS.has(reasonCode(data, r) ?? "")).length;
      return reviews.length ? `${plural(reviews.length, "case")} ${reviews.length === 1 ? "needs" : "need"} further review; ${evidence} relate to supporting documents.`
        : "No cases need further review.";
    }
    case "compliance_reviewer": {
      const decisions = data.histories.reduce((n, h) => n + h.decisions.length, 0);
      return `${plural(decisions, "recorded decision")} and ${plural(by(runs, "completed").length, "final report")} available for audit.`;
    }
    case "administrator": {
      const ready = data.readyQuery.data?.ready;
      return `${ready === undefined ? "Checking platform readiness" : ready ? "All required services are ready" : "Some required services are not ready"} · ${plural(runs.length, "case")} recorded.`;
    }
  }
}

export function kpisFor(role: Role, { data, userId }: Ctx): Kpi[] {
  const loaded = data.runsQuery.isSuccess;
  const runs = data.runs;
  const n = (v: number) => (loaded ? v : null);
  const mine = runs.filter((r) => r.submitted_by === userId);
  const health = knowledgeHealth(data.sourcesQuery.data?.sources ?? []);
  switch (role) {
    case "supply_chain_manager":
      return [
        { key: "approval", label: "Awaiting manager approval", value: n(by(runs, "awaiting_approval").length), caption: "Plans that pass every check, ready for your decision", tone: "warning", filter: { status: "awaiting_approval" } },
        { key: "review", label: "Needs further review", value: n(by(runs, "manual_review").length), caption: "Cases you need to review", tone: "warning", filter: { status: "manual_review" } },
        { key: "progress", label: "In progress", value: n(by(runs, "in_progress").length), caption: "Workflow currently running", tone: "info", filter: { status: "in_progress" } },
        { key: "completed", label: "Completed", value: n(by(runs, "completed").length), caption: "Approved plans with a final report", tone: "success", filter: { status: "completed" } },
      ];
    case "business_user":
      return [
        { key: "mine", label: "My submissions", value: n(mine.length), caption: "Disruptions you submitted", filter: { status: "all", mineOnly: true } },
        { key: "mine-open", label: "In the workflow", value: n(mine.filter((r) => OPEN_STATUSES.includes(r.status)).length), caption: "Running, awaiting approval or in review", tone: "info", filter: { status: "open", mineOnly: true } },
        { key: "mine-done", label: "Reports ready", value: n(by(mine, "completed").length), caption: "Approved plans with a final report", tone: "success", filter: { status: "completed", mineOnly: true } },
        { key: "mine-failed", label: "Rejected at intake", value: n(by(mine, "failed").length), caption: "Signals that failed validation", tone: "danger", filter: { status: "failed", mineOnly: true } },
      ];
    case "domain_expert": {
      const reviews = by(runs, "manual_review");
      return [
        { key: "review", label: "Needs further review", value: n(reviews.length), caption: "Cases waiting for a manager decision", tone: "warning", filter: { status: "manual_review" } },
        { key: "evidence", label: "Evidence issues", value: loaded && !data.detailsLoading ? reviews.filter((r) => EVIDENCE_REASONS.has(reasonCode(data, r) ?? "")).length : null, caption: "Reviews caused by missing or stale evidence", tone: "warning", filter: { status: "manual_review" } },
        { key: "usable", label: "Usable documents", value: data.sourcesQuery.isSuccess ? `${health.usable} / ${health.approved}` : null, caption: "Approved documents valid as evidence today", tone: "success" },
        { key: "stale", label: "Documents not usable", value: data.sourcesQuery.isSuccess ? health.notUsable.length : null, caption: "Approved but stale, superseded or expired", tone: health.notUsable.length ? "warning" : "neutral" },
      ];
    }
    case "compliance_reviewer":
      return [
        { key: "completed", label: "Final reports", value: n(by(runs, "completed").length), caption: "Approved plans with an evidence-linked report", tone: "success", filter: { status: "completed" } },
        { key: "decisions", label: "Recorded decisions", value: loaded && !data.historiesLoading ? data.histories.reduce((a, h) => a + h.decisions.length, 0) : null, caption: data.historyCapped ? "In the 20 most recent cases" : "Approvals, rejections and reviews", tone: "accent" },
        { key: "closed", label: "Closed", value: n(by(runs, "closed").length), caption: "Closed by a manager without a plan", filter: { status: "closed" } },
        { key: "escalated", label: "Escalated", value: n(by(runs, "escalated").length), caption: "Escalated by a manager outside NEXUS", filter: { status: "escalated" } },
      ];
    case "administrator": {
      const ready = data.readyQuery.data;
      return [
        { key: "total", label: "Cases recorded", value: n(runs.length), caption: "All workflow runs", filter: { status: "all" } },
        { key: "open", label: "Open cases", value: n(runs.filter((r) => OPEN_STATUSES.includes(r.status)).length), caption: "Running, awaiting approval or in review", tone: "info", filter: { status: "open" } },
        { key: "failed", label: "Failed", value: n(by(runs, "failed").length), caption: "Rejected input or controlled errors", tone: "danger", filter: { status: "failed" } },
        { key: "ready", label: "Platform readiness", value: ready ? (ready.ready ? "Ready" : "Not ready") : null, caption: "Required services, from System Health", tone: ready?.ready ? "success" : "warning", href: "/system" },
      ];
    }
  }
}

export function actionsFor(role: Role, { data, userId }: Ctx): ActionItem[] {
  const runs = data.runs;
  const link = (r: RunSummary) => `/cases/${r.run_id}`;
  const out: ActionItem[] = [];
  if (role === "supply_chain_manager") {
    for (const r of by(runs, "awaiting_approval")) {
      const feasible = data.details.get(r.run_id)?.feasible_scenario_ids.length;
      out.push({ key: r.run_id, title: `${label(r)} · awaiting your approval`, tone: "warning", href: link(r),
        meta: [feasible !== undefined ? `${feasible} ${feasible === 1 ? "plan passes" : "plans pass"} every check` : null, sev(r)].filter(Boolean).join(" · ") });
    }
    for (const r of by(runs, "manual_review")) {
      out.push({ key: r.run_id, title: `${label(r)} · needs further review`, tone: "warning", href: link(r),
        meta: [reasonOf(data, r), sev(r)].filter(Boolean).join(" · ") || "Review required" });
    }
  } else if (role === "business_user") {
    const mine = runs.filter((r) => r.submitted_by === userId);
    for (const r of by(mine, "awaiting_approval")) out.push({ key: r.run_id, title: `${label(r)} · awaiting manager approval`, meta: sev(r) ?? "", tone: "warning", href: link(r) });
    for (const r of by(mine, "manual_review")) out.push({ key: r.run_id, title: `${label(r)} · needs further review`, meta: reasonOf(data, r) ?? "", tone: "warning", href: link(r) });
    for (const r of by(mine, "completed")) out.push({ key: r.run_id, title: `${label(r)} · report ready`, meta: "Approved plan with evidence", tone: "success", href: link(r) });
    for (const r of by(mine, "failed")) out.push({ key: r.run_id, title: `${label(r)} · rejected at intake`, meta: "Correct the signal and submit again", tone: "danger", href: link(r) });
  } else if (role === "domain_expert") {
    const reviews = by(runs, "manual_review");
    const evidence = reviews.filter((r) => EVIDENCE_REASONS.has(reasonCode(data, r) ?? ""));
    for (const r of evidence) out.push({ key: r.run_id, title: `${label(r)} · evidence needs inspection`, meta: reasonOf(data, r) ?? "", tone: "warning", href: link(r) });
    for (const d of knowledgeHealth(data.sourcesQuery.data?.sources ?? []).notUsable) {
      out.push({ key: `${d.doc_id}:${d.version}`, title: `${d.doc_id} v${d.version} · not usable as evidence`, meta: STATUS_TEXT[d.validity] ?? d.validity, tone: "warning", href: "/knowledge" });
    }
    for (const r of reviews.filter((x) => !evidence.includes(x))) out.push({ key: r.run_id, title: `${label(r)} · needs further review`, meta: reasonOf(data, r) ?? "", tone: "neutral", href: link(r) });
  } else if (role === "compliance_reviewer") {
    for (const r of by(runs, "completed")) out.push({ key: r.run_id, title: `${label(r)} · final report available`, meta: "Decision, rationale and evidence recorded", tone: "success", href: link(r) });
    for (const r of by(runs, "closed", "escalated")) out.push({ key: r.run_id, title: `${label(r)} · ${STATUS_META[r.status].label.toLowerCase()}`, meta: "Manual-review outcome recorded", tone: "neutral", href: link(r) });
  } else if (role === "administrator") {
    const ready = data.readyQuery.data;
    for (const [name, c] of Object.entries(ready?.components ?? {})) {
      if (c.status !== "ok" && c.status !== "configured") out.push({ key: name, title: `${COMPONENT_TEXT[name] ?? name} · ${c.status}`, meta: "See System Health", tone: "danger", href: "/system" });
    }
    for (const r of by(runs, "failed")) out.push({ key: r.run_id, title: `${label(r)} · failed`, meta: "Rejected input or controlled error", tone: "danger", href: link(r) });
  }
  return out;
}

const STATUS_TEXT: Record<string, string> = {
  stale_review_expired: "Review date passed", superseded: "Superseded by a newer version", expired: "Expired",
  not_yet_effective: "Not yet effective", unapproved: "Not approved",
};
const COMPONENT_TEXT: Record<string, string> = {
  database: "Database", checkpointer: "Workflow checkpoints", groq_api_key: "LLM provider", embedding_model: "Embedding model",
  vector_index: "Vector index",
};
