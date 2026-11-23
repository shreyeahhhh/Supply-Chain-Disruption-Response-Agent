/**
 * Types mirroring the backend contracts (backend/models/api_models.py, backend/routers/*).
 * The frontend only displays these values; feasibility, ranking, selection and workflow state are
 * decided by the backend and are never recomputed here.
 */

export type Role =
  | "business_user"
  | "supply_chain_manager"
  | "domain_expert"
  | "administrator"
  | "compliance_reviewer";

export type WorkflowStatus =
  | "in_progress"
  | "awaiting_approval"
  | "manual_review"
  | "completed"
  | "closed"
  | "escalated"
  | "failed";

export type NodeName =
  | "signal_intake"
  | "supplier_context"
  | "policy_retrieval"
  | "scenario_generation"
  | "constraint_validation"
  | "risk_comparison"
  | "manager_approval"
  | "reporting"
  | "manual_review"
  | "controlled_error";

export interface Identity {
  user_id: string;
  display_name: string;
  role: Role;
}

export interface Me extends Identity {
  active: boolean;
}

export interface IdentitiesResponse {
  notice: string;
  identities: Identity[];
}

export interface PendingAction {
  kind: "manager_approval" | "manual_review";
  allowed_actions: string[];
  budget_seq?: number | null;
  attempt_in_budget?: number | null;
  feasible_scenario_ids?: string[] | null;
  review_seq?: number | null;
  reason_code?: string | null;
  detail?: Record<string, unknown> | null;
}

export interface CaseSubmissionResponse {
  run_id: string;
  status: WorkflowStatus;
  pending_action: PendingAction | null;
  case_id: string | null;
  current_node: string | null;
}

export interface RunSummary {
  run_id: string;
  case_id: string | null;
  status: WorkflowStatus;
  current_node: NodeName | null;
  submitted_by: string;
  created_at: string;
  updated_at: string;
  // A4: copied from the stored disruption and master data; null when the signal was rejected at intake
  severity?: string | null;
  disruption_type?: string | null;
  affected_supplier_id?: string | null;
  affected_supplier_name?: string | null;
  affected_item_id?: string | null;
  affected_item_description?: string | null;
  signal_date?: string | null;
  required_by_date?: string | null;
  required_demand_units?: number | null;
}

export interface CheckResult {
  scenario_id: string;
  check: "stock" | "lead_time" | "spend_limit" | "supplier_allowlist";
  passed: boolean;
  observed: string;
  threshold: string;
  violations: string[];
}

export interface EvidenceCheck {
  scenario_id: string;
  claim_ref: string;
  required_tag: string;
  passed: boolean;
  supporting_chunk_ids: string[];
  failure_reason: string | null;
}

export interface ScenarioView {
  scenario_id: string;
  validation_status: "pending" | "feasible" | "infeasible";
  evidence_supported?: boolean;
  total_cost_cents?: number | null;
  purchase_cost_cents?: number | null;
  logistics_cost_cents?: number | null;
  lead_time_days?: number | null;
  latest_delivery_date?: string | null;
  risk_score?: number | null;
  proposal: Record<string, unknown>;
  checks: CheckResult[];
  evidence_checks: EvidenceCheck[];
}

export interface RunDetail extends RunSummary {
  counters: Record<string, number>;
  case: Record<string, unknown> | null;
  data_flags: Array<Record<string, unknown>>;
  evidence: Record<string, unknown>;
  scenarios: ScenarioView[];
  feasible_scenario_ids: string[];
  comparison: Record<string, unknown> | null;
  pending_action: PendingAction | null;
  selected_scenario_id: string | null;
  manual_review: Record<string, unknown> | null;
  error: { code: string; message: string; node: string } | null;
  report_available: boolean;
  config: Record<string, unknown>;
}

export interface RunHistory {
  run: RunSummary;
  node_events: Array<Record<string, unknown>>;
  errors: Array<Record<string, unknown>>;
  generation_budgets: Array<Record<string, unknown>>;
  generation_attempts: Array<Record<string, unknown>>;
  decisions: Array<Record<string, unknown>>;
  review_cases: Array<Record<string, unknown>>;
  consultations: Array<Record<string, unknown>>;
}

export interface RunReport {
  run_id: string;
  selected_scenario_id: string;
  approval_decision_seq: number;
  created_at: string;
  report: Record<string, unknown>;
}

export interface KnowledgeSource {
  doc_id: string;
  version: number;
  name: string;
  doc_type: "contract" | "sop" | "supplier_policy";
  approval_status: "approved" | "draft" | "retired";
  approved_by: string | null;
  effective_date: string;
  review_due_date: string;
  expiry_date: string | null;
  validity: string;
  indexed: boolean;
}

export interface KnowledgeSourcesResponse {
  as_of: string;
  active_index_build: Record<string, unknown> | null;
  sources: KnowledgeSource[];
}

export interface Citation {
  chunk_id: string;
  doc_id: string;
  doc_name: string;
  version: number;
  doc_type: string;
  page: number;
  section_id: string;
  score: number;
  approval_status: string;
  evidence_status: string;
}

export type AnswerStatus = "Evidenced" | "Not Evidenced" | "Insufficient Evidence";

export interface QuestionResponse {
  question: string;
  status: AnswerStatus;
  answer: string | null;
  statements: Array<{ text: string; citations: string[] }>;
  citations: Citation[];
  excluded_sources: Array<{ doc_id: string; doc_name: string; version: number; status: string }>;
  reason: string | null;
  as_of: string;
  index_build_id: string | null;
  model: string | null;
  llm_called: boolean;
  usage: Record<string, unknown>;
}

export interface ReadyComponent {
  status: string;
  [key: string]: unknown;
}

export interface ReadyResponse {
  ready: boolean;
  components: Record<string, ReadyComponent>;
  config: Record<string, unknown>;
}
