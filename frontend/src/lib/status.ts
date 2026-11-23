/** Display vocabulary for backend states. Labels and colours only; the states themselves come from the backend. */
import type { Tone } from "@/components/ui/Badge";
import type { NodeName, WorkflowStatus } from "@/api/types";

export const STATUS_META: Record<WorkflowStatus, { label: string; tone: Tone; order: number }> = {
  awaiting_approval: { label: "Awaiting approval", tone: "warning", order: 0 },
  manual_review: { label: "Manual review", tone: "danger", order: 1 },
  in_progress: { label: "In progress", tone: "info", order: 2 },
  failed: { label: "Failed", tone: "danger", order: 3 },
  escalated: { label: "Escalated", tone: "neutral", order: 4 },
  completed: { label: "Completed", tone: "success", order: 5 },
  closed: { label: "Closed", tone: "neutral", order: 6 },
};

export const OPEN_STATUSES: WorkflowStatus[] = ["awaiting_approval", "manual_review", "in_progress"];

export type Severity = "critical" | "high" | "medium" | "low";

export const SEVERITY_META: Record<Severity, { label: string; tone: Tone; order: number }> = {
  critical: { label: "Critical", tone: "danger", order: 0 },
  high: { label: "High", tone: "warning", order: 1 },
  medium: { label: "Medium", tone: "info", order: 2 },
  low: { label: "Low", tone: "neutral", order: 3 },
};

export function severityMeta(value: string | null | undefined) {
  return value && value in SEVERITY_META ? SEVERITY_META[value as Severity] : null;
}

export const NODE_LABELS: Record<NodeName, string> = {
  signal_intake: "Signal Intake",
  supplier_context: "Supplier Context",
  policy_retrieval: "Policy Retrieval",
  scenario_generation: "Scenario Generation",
  constraint_validation: "Constraint Validation",
  risk_comparison: "Risk Comparison",
  manager_approval: "Manager Approval",
  reporting: "Reporting",
  manual_review: "Manual Review",
  controlled_error: "Controlled Error",
};

export function nodeLabel(node: string | null | undefined): string {
  return node && node in NODE_LABELS ? NODE_LABELS[node as NodeName] : node ?? "—";
}

export const REVIEW_REASON_LABELS: Record<string, string> = {
  not_evidenced: "Evidence not found",
  insufficient_evidence: "Insufficient evidence",
  stale_source: "Stale source document",
  index_outdated: "Knowledge index out of date",
  retrieval_error: "Retrieval error",
  model_output_invalid: "Model output invalid",
  provider_error: "LLM provider error",
  rate_limited: "LLM rate limited",
  context_budget_exceeded: "Prompt budget exceeded",
  insufficient_feasible_scenarios: "Fewer than two feasible scenarios",
  manager_rejected: "Rejected by manager",
  request_changes_budget_exhausted: "Change requests exhausted the attempt budget",
};

export const EVIDENCE_REASONS = new Set(["not_evidenced", "insufficient_evidence", "stale_source", "index_outdated",
  "retrieval_error"]);
