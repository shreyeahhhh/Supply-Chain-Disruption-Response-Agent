/**
 * NEXUS display vocabulary: the single source of the plain business wording used on customer-facing screens.
 *
 * - Only labels, explanations and colours live here. Every state, check result, reason and figure still comes
 *   from the backend; nothing here decides or recomputes anything.
 * - Backend identifiers (statuses, workflow nodes, check names, reason codes) are kept as keys, and the original
 *   technical name is kept alongside so it can still be shown under "Technical details".
 * - Terms deliberately avoid implying that NEXUS chooses a plan: a Supply-Chain Manager always decides.
 */
import type { Tone } from "@/components/ui/Badge";
import type { NodeName, WorkflowStatus } from "@/api/types";

// ---- workflow status ---------------------------------------------------------------------------------------------
export interface StatusMeta {
  label: string;
  tone: Tone;
  /** Sort order for queues: states that need a person first. */
  order: number;
  /** Who acts next, in plain words (null when nobody needs to act). */
  whoActs: string | null;
  /** One sentence on what this state means for the case. */
  meaning: string;
}

export const STATUS_META: Record<WorkflowStatus, StatusMeta> = {
  awaiting_approval: { label: "Awaiting manager approval", tone: "warning", order: 0, whoActs: "Supply-Chain Manager",
    meaning: "Response plans that pass every company check are ready. A Supply-Chain Manager approves one, rejects them, or requests new plans." },
  manual_review: { label: "Needs further review", tone: "warning", order: 1, whoActs: "Supply-Chain Manager",
    meaning: "NEXUS could not finish on its own. A Supply-Chain Manager reviews the reason and decides how to continue." },
  in_progress: { label: "Being analysed", tone: "info", order: 2, whoActs: null,
    meaning: "NEXUS is checking the report, finding supporting documents and drafting response plans." },
  failed: { label: "Could not be processed", tone: "danger", order: 3, whoActs: null,
    meaning: "NEXUS stopped safely before producing response plans, for example because the report was incomplete." },
  escalated: { label: "Escalated outside NEXUS", tone: "neutral", order: 4, whoActs: null,
    meaning: "A Supply-Chain Manager escalated the case for handling outside NEXUS. No plan was selected." },
  completed: { label: "Plan approved", tone: "success", order: 5, whoActs: null,
    meaning: "A Supply-Chain Manager approved one response plan." },
  closed: { label: "Closed without a plan", tone: "neutral", order: 6, whoActs: null,
    meaning: "A Supply-Chain Manager closed the case without selecting a plan." },
};

/**
 * "Final report ready" is a separate state from "Plan approved": it is shown only when the backend reports that
 * the final report exists (``report_available``), never inferred from the status alone.
 */
export const REPORT_READY = { label: "Final report ready", tone: "success" as Tone,
  meaning: "The final report with the approved plan, its supporting documents and the decision record is available." };

// ---- workflow stages -------------------------------------------------------------------------------------------------
export interface StageMeta {
  label: string;
  /** What happens in this stage, in plain words. */
  description: string;
  /** The backend's own name, for technical details. */
  technical: string;
}

export const STAGE_META: Record<NodeName, StageMeta> = {
  signal_intake: { label: "Check the report", technical: "Signal Intake",
    description: "The disruption report is checked for completeness and for known suppliers and items." },
  supplier_context: { label: "Gather supplier data", technical: "Supplier Context",
    description: "Stock, supplier capacity, prices, approval status and delivery options are collected." },
  policy_retrieval: { label: "Find supporting documents", technical: "Policy Retrieval",
    description: "Approved contracts, procedures and policies relevant to the disruption are found." },
  scenario_generation: { label: "Draft response plans", technical: "Scenario Generation",
    description: "Possible response plans are drafted, each citing the documents that support it." },
  constraint_validation: { label: "Check plans against company rules", technical: "Constraint Validation",
    description: "Each plan is checked for stock, required delivery date, spend limit and approved suppliers, and its supporting documents are verified." },
  risk_comparison: { label: "Compare plans", technical: "Risk Comparison",
    description: "Plans that pass every check are compared on cost, delivery and risk. The comparison does not choose a plan." },
  manager_approval: { label: "Manager decision", technical: "Manager Approval",
    description: "A Supply-Chain Manager approves one plan, rejects them, or requests new plans." },
  reporting: { label: "Final report", technical: "Reporting",
    description: "The final report records the approved plan, its supporting documents and the decision." },
  manual_review: { label: "Further review", technical: "Manual Review",
    description: "A Supply-Chain Manager decides how to continue when NEXUS could not finish on its own." },
  controlled_error: { label: "Stopped safely", technical: "Controlled Error",
    description: "The workflow stopped safely because of an error; no plan was produced." },
};

/** Backward-compatible map of stage labels (used by lists and timelines). */
export const NODE_LABELS: Record<NodeName, string> = Object.fromEntries(
  Object.entries(STAGE_META).map(([k, v]) => [k, v.label])) as Record<NodeName, string>;

export function stageLabel(node: string | null | undefined): string {
  return node && node in STAGE_META ? STAGE_META[node as NodeName].label : node ?? "—";
}

// ---- further-review reasons ----------------------------------------------------------------------------------------
export const REVIEW_REASON_LABELS: Record<string, string> = {
  insufficient_feasible_scenarios: "Fewer than two response plans passed every check",
  not_evidenced: "No supporting document was found",
  insufficient_evidence: "Not enough supporting documents",
  stale_source: "A supporting document is out of date",
  index_outdated: "The document library needs updating",
  retrieval_error: "The document search failed",
  model_output_invalid: "The drafted plans could not be used",
  provider_error: "The plan-drafting service was unavailable",
  rate_limited: "The plan-drafting service was busy",
  context_budget_exceeded: "The request was too large for the plan-drafting service",
  manager_rejected: "A manager rejected all response plans",
  request_changes_budget_exhausted: "No redrafts remain after the manager's change requests",
};

// ---- the four deterministic checks (kept separate from evidence support) -------------------------------------------
export const CHECK_ORDER = ["stock", "lead_time", "spend_limit", "supplier_allowlist"] as const;

export const CHECK_LABELS: Record<string, { title: string; text: string; technical: string }> = {
  stock: { title: "Enough units", technical: "Stock availability",
    text: "On-hand stock plus ordered units cover the required quantity, within available stock and supplier capacity." },
  lead_time: { title: "Arrives by the required delivery date", technical: "Lead-time compliance",
    text: "Every delivery arrives on or before the required delivery date." },
  spend_limit: { title: "Within the approved spend limit", technical: "Spend-limit compliance",
    text: "Purchase and logistics cost together stay within the approved spend limit." },
  supplier_allowlist: { title: "Approved suppliers only", technical: "Supplier allowlist compliance",
    text: "Every supplier used is on the approved supplier list (not suspended or unapproved)." },
};

/** Evidence support is a separate validation from the four checks above and is always labelled separately. */
export const EVIDENCE_SUPPORT = {
  title: "Backed by supporting documents",
  technical: "Evidence support",
  text: "Each material action cites an approved, current document that permits it.",
  supported: "Backed by supporting documents",
  notSupported: "Not backed by supporting documents",
};

// ---- plan drafting attempts (technical details) --------------------------------------------------------------------
export const TRIGGER_LABELS: Record<string, string> = {
  initial: "First draft",
  auto_retry_insufficient_feasible: "Automatic redraft (fewer than two plans passed every check)",
  manager_request_changes: "Redraft requested by the manager",
  manual_review_regenerate: "Redraft requested in further review",
  manual_review_retry_retrieval: "Redraft after a new document search",
};

export const OUTCOME_LABELS: Record<string, string> = {
  scenarios_generated: "Plans drafted",
  model_output_invalid: "Drafted plans could not be used",
  provider_error: "Drafting service unavailable",
  rate_limited: "Drafting service busy",
  context_budget_exceeded: "Request too large",
};

// ---- terms -----------------------------------------------------------------------------------------------------------
export const TERMS = {
  plan: "response plan",
  plans: "response plans",
  Plan: "Response plan",
  Plans: "Response plans",
  passesChecks: "Passes every check",
  failsChecks: "Did not pass every check",
  approvedSupplier: "Approved supplier",
  notApprovedSupplier: "Not an approved supplier",
  supportingDocument: "Supporting document",
  supportingDocuments: "Supporting documents",
  /** lead_time_days of a plan */
  leadTime: "Expected delivery time",
  /** required_by_date of a case */
  requiredDate: "Required delivery date",
  /** the deterministic comparison's rank: never a recommendation */
  rank: "Position in comparison",
  rankShort: "Comparison rank",
  rationale: "Reason for the decision",
  technicalDetails: "Technical details",
  submittedByYou: "Submitted by you",
} as const;
