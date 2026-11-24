/**
 * Workflow timeline derived from the run's recorded node events (GET /runs/{id}/history). Display only: the
 * states come from what the backend recorded; nothing is predicted or inferred beyond "not reached yet".
 */
import type { NodeName, RunSummary } from "@/api/types";

export const BRD_STAGES: NodeName[] = ["signal_intake", "supplier_context", "policy_retrieval", "scenario_generation",
  "constraint_validation", "risk_comparison", "manager_approval", "reporting"];

export type StageState = "completed" | "active" | "awaiting" | "paused" | "failed" | "routed" | "pending" | "not_reached";

export interface NodeEventView {
  step: number;
  node: NodeName;
  status: "started" | "succeeded" | "failed" | "interrupted";
  route: string | null;
  detail: Record<string, unknown> | null;
  started_at: string;
  finished_at: string | null;
}

export interface Stage {
  node: NodeName;
  state: StageState;
  events: NodeEventView[];
}

const TERMINAL = new Set(["completed", "closed", "escalated", "failed"]);

export function stageState(node: NodeName, events: NodeEventView[], run: Pick<RunSummary, "status" | "current_node">): StageState {
  const last = events[events.length - 1];
  if (!last) {
    if (run.status === "in_progress" && run.current_node === node) return "active";
    return TERMINAL.has(run.status) || run.status === "manual_review" || run.status === "awaiting_approval" ? "not_reached" : "pending";
  }
  if (last.status === "interrupted") return node === "manager_approval" ? "awaiting" : "paused";
  if (last.status === "failed") return "failed";
  if (last.status === "started") return "active";
  if (last.route === "manual_review") return "routed";
  if (last.route === "controlled_error") return "failed";
  return "completed";
}

export function deriveStages(rawEvents: Array<Record<string, unknown>>, run: Pick<RunSummary, "status" | "current_node">) {
  const events = rawEvents.map((e) => e as unknown as NodeEventView).sort((a, b) => a.step - b.step);
  const byNode = (n: NodeName) => events.filter((e) => e.node === n);
  const stages: Stage[] = BRD_STAGES.map((node) => ({ node, events: byNode(node), state: stageState(node, byNode(node), run) }));
  const control: Stage[] = (["manual_review", "controlled_error"] as NodeName[])
    .filter((n) => byNode(n).length > 0)
    .map((node) => ({ node, events: byNode(node), state: stageState(node, byNode(node), run) }));
  return { stages, control, events };
}

export const STATE_META: Record<StageState, { label: string; tone: "success" | "info" | "warning" | "danger" | "neutral" }> = {
  completed: { label: "Completed", tone: "success" },
  active: { label: "In progress", tone: "info" },
  awaiting: { label: "Waiting for the manager", tone: "warning" },
  paused: { label: "Waiting for further review", tone: "warning" },
  failed: { label: "Stopped", tone: "danger" },
  routed: { label: "Sent for further review", tone: "warning" },
  pending: { label: "Not started", tone: "neutral" },
  not_reached: { label: "Not reached yet", tone: "neutral" },
};

/** Short human description of a node event's recorded detail (only fields the backend recorded). */
export function eventSummary(e: NodeEventView): string | null {
  const d = e.detail ?? {};
  const parts: string[] = [];
  if (typeof d.retrieval_round === "number") parts.push(`retrieval round ${d.retrieval_round}`);
  if (typeof d.overall === "string") parts.push(`evidence ${String(d.overall).replace(/_/g, " ")}`);
  if (typeof d.attempt_in_budget === "number") parts.push(`budget ${String(d.budget_seq ?? 1)}, attempt ${d.attempt_in_budget}`);
  if (typeof d.trigger === "string" && d.trigger !== "initial") parts.push(`trigger ${String(d.trigger).replace(/_/g, " ")}`);
  if (typeof d.scenarios === "number" && typeof d.feasible !== "number") parts.push(`${d.scenarios} scenarios`);
  if (typeof d.feasible === "number") {
    parts.push(`${d.feasible} of ${String(d.scenarios)} feasible`);
    if (typeof d.distinct_feasible === "number" && d.distinct_feasible !== d.feasible) parts.push(`${d.distinct_feasible} distinct`);
  }
  if (Array.isArray(d.ranked)) parts.push(`${d.ranked.length} feasible scenarios ranked`);
  if (typeof d.decision === "string") parts.push(`decision: ${String(d.decision).replace(/_/g, " ")}`);
  if (typeof d.reason === "string") parts.push(`reason: ${String(d.reason).replace(/_/g, " ")}`);
  if (typeof d.action === "string") parts.push(`action: ${String(d.action).replace(/_/g, " ")}`);
  if (Array.isArray(d.data_flags)) parts.push(d.data_flags.length ? `${d.data_flags.length} data flag(s)` : "no data flags");
  if (typeof d.error_code === "string") parts.push(String(d.error_code));
  return parts.length ? parts.join(" · ") : null;
}
