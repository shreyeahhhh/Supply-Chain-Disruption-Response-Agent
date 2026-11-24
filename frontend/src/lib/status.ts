/** Display helpers for backend states. Wording lives in ./vocabulary; the states themselves come from the backend. */
import type { Tone } from "@/components/ui/Badge";
import type { WorkflowStatus } from "@/api/types";
import { REVIEW_REASON_LABELS, STATUS_META, NODE_LABELS, stageLabel } from "./vocabulary";

export { NODE_LABELS, REVIEW_REASON_LABELS, STATUS_META };
/** Plain stage name for a backend workflow node. */
export const nodeLabel = stageLabel;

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

export const EVIDENCE_REASONS = new Set(["not_evidenced", "insufficient_evidence", "stale_source", "index_outdated",
  "retrieval_error"]);
