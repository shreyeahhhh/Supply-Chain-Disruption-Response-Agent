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
  /** A5: the Supplier Context node's stored output (null before that node ran). */
  supplier_context?: SupplierContext | null;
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
  /** Recovery Advisor analyses, newest first (additive; absent on older backends). */
  recovery_analyses?: RecoveryAnalysis[];
}

// ---- Administration and knowledge approval (docs/design/admin_and_expert.md) -------------------------------
export interface AdminUser { user_id: string; display_name: string; role: Role; active: boolean }
export interface SettingSpec { label: string; kind: "choice" | "int" | "number"; choices?: string[]; min?: number; max?: number }
export interface AdminSettings {
  values: Record<string, string | number>;
  spec: Record<string, SettingSpec>;
  version: number | null;
  changed_by: string | null;
  changed_at: string | null;
  api_key_configured: boolean;
}
export interface SettingsVersion { version: number; values: Record<string, string | number>; changed_by: string; reason: string; created_at: string }
export interface AdminEvent { event_seq: number; actor_id: string; action: string; target: string; before: Record<string, unknown> | null; after: Record<string, unknown>; reason: string; created_at: string }
export interface KnowledgeDecision {
  decision: "approve" | "reject" | "retire"; actor_id: string; actor_name?: string | null; reason: string; decided_at: string;
  effective_date: string | null; index_build_id: string | null;
}
export interface KnowledgeDraft {
  doc_id: string; version: number; title: string; doc_type: string;
  status: "awaiting_approval" | "approved" | "rejected" | "retired";
  planned_effective_date: string; review_due_date: string; expiry_date: string | null;
  prepared_by: string | null; prepared_by_name: string | null;
  replaces: { version: number; review_due_date: string } | null;
  sections: Array<{ section_id: string; heading: string; tags: string[] }>;
  decision: KnowledgeDecision | null;
}
export interface DraftPreview { doc_id: string; version: number; title: string; sections: Array<{ section_id: string; heading: string; page: number; text: string; tags: string[] }> }

// ---- Notice Reader (docs/design/notice_reader.md) ------------------------------------------------------------
export interface NoticeField {
  value: string | number | null;
  quote: string | null;
  start: number | null;
  end: number | null;
  status: "read" | "not_found";
  reason: string | null;
}

export interface NoticeReading {
  source: { kind: "pdf" | "text" | "pasted"; name: string | null; characters: number };
  text: string;
  fields: Record<"supplier" | "item" | "disruption_type" | "remaining_capacity" | "notice_date", NoticeField>;
  severity_suggestion: NoticeField;
  summary: { value: string | null; status: "read" | "not_found"; reason: string | null };
  prefill: {
    affected_supplier_id: string | null; affected_item_id: string | null; disruption_type: string | null;
    affected_supplier_remaining_capacity: number | null; signal_date: string | null; description: string | null;
    required_demand_units: number | null;
  };
  read_count: number;
  field_count: number;
  instruction_like_text: Array<{ start: number; end: number }>;
  names: { supplier: string | null; item: string | null };
  model: string | null;
}

// ---- Recovery Advisor (docs/design/recovery_advisor.md) ------------------------------------------------------
export type RecoveryKind = "spend_limit" | "required_date" | "quantity" | "date_and_spend" | "unapproved_supplier";
export type PolicyStatus = "permitted" | "requires_new_authorisation" | "not_permitted" | "not_addressed";

export interface RecoveryPlan {
  use_on_hand_units: number;
  actions: Array<{ supplier_id: string; supplier_name: string; allowlist_status: string; quantity: number;
    logistics_option_id: string; mode: string; delivery_date: string | null }>;
  supply_units: number;
  total_cost_cents: number | null;
  latest_delivery_date: string | null;
  risk_score: number | null;
  checks: Record<string, boolean>;
}

export interface RecoveryOption {
  option_id: string;
  kind: RecoveryKind;
  available: boolean;
  current: Record<string, number | string>;
  required: Record<string, number | string | string[]> | null;
  plans: RecoveryPlan[];
  reason: string | null;
  count?: number;
  suppliers?: Array<{ supplier_id: string; name: string; allowlist_status: string }>;
}

export interface RecoveryAssessment {
  option_id: string;
  policy_status: PolicyStatus;
  model_status: PolicyStatus;
  explanation: string;
  override: string | null;
  citations: Array<{ chunk_id: string; doc_id: string; doc_name: string; version: number; page: number; section_id: string }>;
}

export interface RecoveryAnalysis {
  run_id: string;
  review_seq: number;
  analysis_seq: number;
  requested_by: string;
  options: {
    case: { case_id: string; required_demand_units: number; required_by_date: string; approved_spend_limit_cents: number;
      signal_date: string; severity: string; available_on_hand_units: number };
    sources: { supplier_ids: string[]; logistics_option_ids: string[]; on_hand_allowed: boolean; excluded_logistics_option_ids: string[] };
    candidates_evaluated: number;
    currently_feasible: number;
    options: RecoveryOption[];
  };
  assessment: { assessments: RecoveryAssessment[]; error?: string; validation_errors?: string[] } | null;
  assessment_status: "assessed" | "assessment_unavailable" | "not_required";
  llm_model: string | null;
  index_build_id: string | null;
  created_at: string;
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

// ---- Stage 4 (A3, A5, A6) --------------------------------------------------------------------------------
export interface Supplier {
  supplier_id: string;
  name: string;
  allowlist_status: "approved" | "not_approved" | "suspended";
  lead_time_days: number;
  capacity_units: number;
  unit_price_cents: number;
  risk_rating: number;
  contract_ref: string | null;
}

export interface InventoryItem {
  item_id: string;
  description: string;
  stock_on_hand: number;
  reorder_level: number;
  demand_units: number;
}

export interface LogisticsOption {
  option_id: string;
  route: string;
  mode: "air" | "sea" | "road" | "rail";
  cost_cents: number;
  transit_days: number;
  risk_rating: number;
}

export interface ReferenceData {
  suppliers: Supplier[];
  inventory_items: InventoryItem[];
  logistics_options: LogisticsOption[];
}

export interface SupplierContext {
  affected_supplier_id: string;
  affected_item_id: string;
  affected_supplier_remaining_capacity: number;
  inventory_item: InventoryItem | null;
  available_on_hand: number | null;
  suppliers: Record<string, Supplier & { case_capacity: number }>;
  logistics_options: Record<string, LogisticsOption>;
}

export interface ChunkDetail {
  chunk_id: string;
  doc_id: string;
  version: number;
  doc_name: string;
  doc_type: string;
  approval_status: string;
  approved_by: string | null;
  effective_date: string;
  review_due_date: string;
  expiry_date: string | null;
  page: number;
  section_id: string;
  section_heading: string | null;
  text: string;
  char_start: number;
  char_end: number;
  tags: Array<{ tag: string; scope_supplier_ids: string[] | null; scope_modes: string[] | null }>;
  index_build_id: string;
  in_active_index: boolean;
  validity: string;
  as_of: string;
}

export interface ProposalAction {
  supplier_id: string;
  item_id: string;
  quantity: number;
  logistics_option_id: string;
  evidence_refs: string[];
}

export interface Proposal {
  title: string;
  use_on_hand_units: number;
  on_hand_evidence_refs: string[];
  actions: ProposalAction[];
  assumptions: Array<{ text: string; evidence_refs: string[] }>;
  trade_offs: Array<{ text: string; evidence_refs: string[] }>;
  risk_narrative: string;
}
