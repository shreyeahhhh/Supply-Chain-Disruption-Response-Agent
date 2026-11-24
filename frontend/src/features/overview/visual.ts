/**
 * Turns backend records into the shapes the dashboard visuals draw. Counting, grouping and labelling only:
 * no feasibility, ranking, selection or cost is computed, and missing data gives empty output, never estimates.
 */
import type { RunDetail, RunHistory, RunSummary, WorkflowStatus } from "@/api/types";
import type { Segment, Step, VizTone } from "@/components/viz/Viz";
import { STATUS_META } from "@/lib/vocabulary";
import { daysUntil } from "./derive";

/** Chart colours per status: distinct where the badge tones coincide (both waiting states are amber badges). */
const STATUS_CHART_TONE: Record<WorkflowStatus, VizTone> = {
  awaiting_approval: "accent", manual_review: "warning", in_progress: "info", completed: "success", closed: "neutral", escalated: "navy", failed: "danger",
};

/** Cases by workflow status, in workflow order, each linking to the filtered register. */
export function statusSegments(runs: RunSummary[]): Segment[] {
  const counts = new Map<WorkflowStatus, number>();
  for (const r of runs) counts.set(r.status, (counts.get(r.status) ?? 0) + 1);
  return (Object.keys(STATUS_META) as WorkflowStatus[]).sort((a, b) => STATUS_META[a].order - STATUS_META[b].order)
    .map((st) => ({ label: STATUS_META[st].label, value: counts.get(st) ?? 0, tone: STATUS_CHART_TONE[st] ?? "neutral", to: `/cases?status=${st}` }));
}

/**
 * The four phases a submitter cares about, from the backend status only:
 * Reported → Analysis → Manager decision → Outcome.
 */
export function casePhases(r: Pick<RunSummary, "status" | "case_id">): Step[] {
  const st = r.status;
  const steps: Step[] = [
    { label: "Reported", state: "done" }, { label: "Analysis", state: "todo" }, { label: "Decision", state: "todo" }, { label: "Outcome", state: "todo" },
  ];
  if (st === "in_progress") steps[1]!.state = "active";
  else if (st === "awaiting_approval" || st === "manual_review") { steps[1]!.state = "done"; steps[2]!.state = "waiting"; }
  else if (st === "completed" || st === "closed" || st === "escalated") { steps[1]!.state = "done"; steps[2]!.state = "done"; steps[3]!.state = "done"; }
  else if (st === "failed") {
    if (!r.case_id) steps[0]!.state = "failed";
    else steps[1]!.state = "failed";
  }
  return steps;
}

/** Recorded history events per local day over the last ``days`` days (oldest first). */
export function eventsByDay(histories: RunHistory[], days = 14, now: Date = new Date()): Array<{ key: string; label: string; value: number }> {
  const stamps: string[] = [];
  for (const h of histories) {
    stamps.push(h.run.created_at);
    for (const e of h.node_events) { const t = e.finished_at ?? e.started_at; if (typeof t === "string") stamps.push(t); }
    for (const d of h.decisions) if (typeof d.decided_at === "string") stamps.push(d.decided_at);
    for (const c of h.consultations) if (typeof c.consulted_at === "string") stamps.push(c.consulted_at);
  }
  const key = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const counts = new Map<string, number>();
  for (const t of stamps) { const k = key(new Date(t)); counts.set(k, (counts.get(k) ?? 0) + 1); }
  const out = [];
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i);
    out.push({ key: key(d), label: d.toLocaleDateString(undefined, { day: "numeric", month: "short" }), value: counts.get(key(d)) ?? 0 });
  }
  return out;
}

/** Plans per case as the backend recorded them: drafted, eligible for approval and evidence-supported. */
export function planSummary(d: RunDetail | undefined): { drafted: number; eligible: number; supported: number } | null {
  if (!d) return null;
  const eligible = d.pending_action?.feasible_scenario_ids?.length ?? d.feasible_scenario_ids.length;
  return { drafted: d.scenarios.length, eligible, supported: d.scenarios.filter((x) => x.evidence_supported).length };
}

/** Evidence coverage over loaded run details: plans whose cited claims all passed the evidence check. */
export function evidenceCoverage(details: RunDetail[]): { plans: number; supported: number; claims: number; claimsPassed: number } {
  let plans = 0, supported = 0, claims = 0, claimsPassed = 0;
  for (const d of details) {
    for (const sc of d.scenarios) {
      plans += 1;
      if (sc.evidence_supported) supported += 1;
      claims += sc.evidence_checks.length;
      claimsPassed += sc.evidence_checks.filter((c) => c.passed).length;
    }
  }
  return { plans, supported, claims, claimsPassed };
}

/** Urgency tone for a required delivery date. */
export function dueTone(isoDate: string | null | undefined): VizTone {
  if (!isoDate) return "neutral";
  const d = daysUntil(isoDate);
  return d < 0 ? "danger" : d <= 7 ? "warning" : "accent";
}

/** Generation attempts, errors and review cases recorded across the loaded histories. */
export function workflowTotals(histories: RunHistory[]): { attempts: number; errors: number; reviews: number; decisions: number } {
  return histories.reduce((a, h) => ({
    attempts: a.attempts + h.generation_attempts.length, errors: a.errors + h.errors.length,
    reviews: a.reviews + h.review_cases.length, decisions: a.decisions + h.decisions.length,
  }), { attempts: 0, errors: 0, reviews: 0, decisions: 0 });
}
