-- =============================================================================
-- 0001_initial_schema.sql — Supply Chain Disruption Response Agent (BRD v1.3)
-- This file is the BRD "database script". Applied by persistence/migrations.py,
-- which records it in schema_migrations with its SHA-256 (do not edit once applied;
-- add 0002_*.sql instead).
--
-- Conventions
--   * STRICT tables; money in integer cents; dates 'YYYY-MM-DD'; timestamps ISO-8601 UTC.
--   * JSON columns end in _json and must be valid JSON.
--   * Records that can be written around a LangGraph interrupt have stable keys and
--     a uniqueness constraint (plan §6.1). Validating BEFORE INSERT triggers skip when
--     the same key already exists, so an identical replay reaches the PK/UNIQUE
--     constraint and becomes a no-op under INSERT ... ON CONFLICT DO NOTHING, while a
--     plain duplicate INSERT fails with a constraint error.
--   * Audit records are append-only: UPDATE/DELETE are rejected by triggers.
-- =============================================================================

-- ===== Reference data (BRD §9) ==============================================
CREATE TABLE users (
  user_id      TEXT PRIMARY KEY,
  display_name TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 120),
  role         TEXT NOT NULL CHECK (role IN ('business_user','supply_chain_manager','domain_expert',
                                             'administrator','compliance_reviewer')),
  active       INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1))
) STRICT;

CREATE TABLE suppliers (
  supplier_id      TEXT PRIMARY KEY,
  name             TEXT NOT NULL,
  allowlist_status TEXT NOT NULL CHECK (allowlist_status IN ('approved','not_approved','suspended')),
  lead_time_days   INTEGER NOT NULL CHECK (lead_time_days >= 0),
  capacity_units   INTEGER NOT NULL CHECK (capacity_units >= 0),      -- 0 is valid (plan A18)
  unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),    -- incomplete rows rejected at import (A17)
  risk_rating      INTEGER NOT NULL CHECK (risk_rating BETWEEN 1 AND 5),
  contract_ref     TEXT
) STRICT;

CREATE TABLE inventory_items (
  item_id       TEXT PRIMARY KEY,
  description   TEXT NOT NULL,
  stock_on_hand INTEGER NOT NULL CHECK (stock_on_hand >= 0),
  reorder_level INTEGER NOT NULL CHECK (reorder_level >= 0),
  demand_units  INTEGER NOT NULL CHECK (demand_units >= 0)
) STRICT;

CREATE TABLE logistics_options (
  option_id    TEXT PRIMARY KEY,
  route        TEXT NOT NULL,
  mode         TEXT NOT NULL CHECK (mode IN ('air','sea','road','rail')),
  cost_cents   INTEGER NOT NULL CHECK (cost_cents >= 0),
  transit_days INTEGER NOT NULL CHECK (transit_days >= 0),
  risk_rating  INTEGER NOT NULL CHECK (risk_rating BETWEEN 1 AND 5)
) STRICT;

-- ===== Knowledge (PolicySource) ==============================================
CREATE TABLE policy_sources (
  doc_id          TEXT NOT NULL,
  version         INTEGER NOT NULL CHECK (version >= 1),
  name            TEXT NOT NULL,
  doc_type        TEXT NOT NULL CHECK (doc_type IN ('contract','sop','supplier_policy')),
  approval_status TEXT NOT NULL CHECK (approval_status IN ('approved','draft','retired')),
  approved_by     TEXT,
  effective_date  TEXT NOT NULL CHECK (date(effective_date) IS effective_date),
  review_due_date TEXT NOT NULL CHECK (date(review_due_date) IS review_due_date),
  file_name       TEXT NOT NULL,
  sha256          TEXT NOT NULL CHECK (length(sha256) = 64),
  page_count      INTEGER CHECK (page_count IS NULL OR page_count >= 1),
  registered_at   TEXT NOT NULL,
  PRIMARY KEY (doc_id, version),
  CHECK (review_due_date >= effective_date),
  CHECK (approval_status <> 'approved' OR approved_by IS NOT NULL)
) STRICT;

CREATE TABLE policy_sections (
  doc_id     TEXT NOT NULL,
  version    INTEGER NOT NULL,
  section_id TEXT NOT NULL,
  heading    TEXT NOT NULL,
  page_start INTEGER NOT NULL CHECK (page_start >= 1),
  page_end   INTEGER NOT NULL,
  PRIMARY KEY (doc_id, version, section_id),
  FOREIGN KEY (doc_id, version) REFERENCES policy_sources (doc_id, version),
  CHECK (page_end >= page_start)
) STRICT;

-- Claim tags are loaded ONLY from the Domain-Expert-approved manifest (plan §9.1).
CREATE TABLE section_tags (
  doc_id                  TEXT NOT NULL,
  version                 INTEGER NOT NULL,
  section_id              TEXT NOT NULL,
  tag                     TEXT NOT NULL CHECK (tag IN ('alternate_supplier_sourcing','expedited_air_freight',
                            'standard_freight','use_on_hand_inventory','supplier_allowlist_policy','spend_approval_policy')),
  scope_supplier_ids_json TEXT CHECK (scope_supplier_ids_json IS NULL OR
                            (json_valid(scope_supplier_ids_json) AND json_type(scope_supplier_ids_json) = 'array'
                             AND json_array_length(scope_supplier_ids_json) > 0)),
  scope_modes_json        TEXT CHECK (scope_modes_json IS NULL OR
                            (json_valid(scope_modes_json) AND json_type(scope_modes_json) = 'array'
                             AND json_array_length(scope_modes_json) > 0)),
  PRIMARY KEY (doc_id, version, section_id, tag),
  FOREIGN KEY (doc_id, version, section_id) REFERENCES policy_sections (doc_id, version, section_id),
  CHECK (scope_supplier_ids_json IS NULL OR tag = 'alternate_supplier_sourcing'),
  CHECK ((scope_modes_json IS NOT NULL) = (tag IN ('expedited_air_freight','standard_freight')))
) STRICT;

CREATE TABLE index_builds (
  index_build_id        TEXT PRIMARY KEY,
  embedding_model       TEXT NOT NULL,
  embedding_dim         INTEGER NOT NULL CHECK (embedding_dim > 0),
  normalized            INTEGER NOT NULL CHECK (normalized IN (0,1)),
  distance              TEXT NOT NULL,
  chunk_size            INTEGER NOT NULL CHECK (chunk_size BETWEEN 500 AND 800),
  chunk_overlap         INTEGER NOT NULL CHECK (chunk_overlap BETWEEN 50 AND 100),
  source_versions_json  TEXT NOT NULL CHECK (json_valid(source_versions_json)),
  manifest_sha256       TEXT NOT NULL CHECK (length(manifest_sha256) = 64),
  index_file_sha256     TEXT NOT NULL CHECK (length(index_file_sha256) = 64),
  built_at              TEXT NOT NULL,
  is_active             INTEGER NOT NULL CHECK (is_active IN (0,1))
) STRICT;
CREATE UNIQUE INDEX one_active_index ON index_builds (is_active) WHERE is_active = 1;

CREATE TABLE document_chunks (
  chunk_id       TEXT PRIMARY KEY,
  index_build_id TEXT NOT NULL REFERENCES index_builds (index_build_id),
  doc_id         TEXT NOT NULL,
  version        INTEGER NOT NULL,
  section_id     TEXT NOT NULL,
  page           INTEGER NOT NULL CHECK (page >= 1),
  chunk_index    INTEGER NOT NULL CHECK (chunk_index >= 0),
  char_start     INTEGER NOT NULL CHECK (char_start >= 0),
  char_end       INTEGER NOT NULL,
  text           TEXT NOT NULL CHECK (length(text) > 0),
  vector_row     INTEGER NOT NULL CHECK (vector_row >= 0),
  UNIQUE (index_build_id, vector_row),
  FOREIGN KEY (doc_id, version, section_id) REFERENCES policy_sections (doc_id, version, section_id),
  CHECK (char_end > char_start)
) STRICT;

CREATE VIEW chunk_tags AS
  SELECT c.chunk_id, t.tag, t.scope_supplier_ids_json, t.scope_modes_json
  FROM document_chunks c
  JOIN section_tags t ON t.doc_id = c.doc_id AND t.version = c.version AND t.section_id = c.section_id;

-- ===== Workflow runs and audit (WorkflowRun) ================================
CREATE TABLE workflow_runs (
  run_id                     TEXT PRIMARY KEY,           -- UUID4 = LangGraph thread_id
  submitted_by               TEXT NOT NULL REFERENCES users (user_id),
  status                     TEXT NOT NULL CHECK (status IN ('in_progress','awaiting_approval','manual_review',
                                                             'completed','closed','escalated','failed')),
  current_node               TEXT CHECK (current_node IS NULL OR current_node IN ('signal_intake','supplier_context',
                               'policy_retrieval','scenario_generation','constraint_validation','risk_comparison',
                               'manager_approval','reporting','manual_review','controlled_error')),
  budget_seq                 INTEGER NOT NULL DEFAULT 1 CHECK (budget_seq >= 1),
  attempt_in_budget          INTEGER NOT NULL DEFAULT 0 CHECK (attempt_in_budget >= 0),
  total_generation_attempts  INTEGER NOT NULL DEFAULT 0 CHECK (total_generation_attempts >= 0),
  manual_review_retries_used INTEGER NOT NULL DEFAULT 0 CHECK (manual_review_retries_used >= 0),
  max_scenario_attempts      INTEGER NOT NULL CHECK (max_scenario_attempts BETWEEN 1 AND 5),
  max_manual_review_retries  INTEGER NOT NULL CHECK (max_manual_review_retries BETWEEN 0 AND 5),
  llm_provider               TEXT NOT NULL CHECK (llm_provider = 'groq'),
  llm_model                  TEXT NOT NULL,
  llm_reasoning_effort       TEXT,
  embedding_model            TEXT NOT NULL,
  index_build_id             TEXT REFERENCES index_builds (index_build_id),
  config_json                TEXT NOT NULL CHECK (json_valid(config_json)),
  created_at                 TEXT NOT NULL,
  updated_at                 TEXT NOT NULL,
  CHECK (attempt_in_budget <= max_scenario_attempts),
  CHECK (manual_review_retries_used <= max_manual_review_retries),
  CHECK (total_generation_attempts <= max_scenario_attempts * (1 + max_manual_review_retries))
) STRICT;

CREATE TABLE disruptions (                               -- BRD §9 Disruption; one signal per run
  run_id                               TEXT PRIMARY KEY REFERENCES workflow_runs (run_id),
  case_id                              TEXT NOT NULL,
  disruption_type                      TEXT NOT NULL,
  affected_supplier_id                 TEXT NOT NULL REFERENCES suppliers (supplier_id),
  affected_item_id                     TEXT NOT NULL REFERENCES inventory_items (item_id),
  affected_supplier_remaining_capacity INTEGER NOT NULL DEFAULT 0 CHECK (affected_supplier_remaining_capacity >= 0),
  severity                             TEXT NOT NULL CHECK (severity IN ('low','medium','high','critical')),
  signal_date                          TEXT NOT NULL CHECK (date(signal_date) IS signal_date),
  required_by_date                     TEXT NOT NULL CHECK (date(required_by_date) IS required_by_date),
  required_demand_units                INTEGER NOT NULL CHECK (required_demand_units > 0),
  approved_spend_limit_cents           INTEGER NOT NULL CHECK (approved_spend_limit_cents > 0),
  description                          TEXT,
  source_filename                      TEXT NOT NULL,
  source_sha256                        TEXT NOT NULL CHECK (length(source_sha256) = 64),
  received_at                          TEXT NOT NULL,
  CHECK (required_by_date >= signal_date)
) STRICT;

CREATE TABLE node_events (
  run_id      TEXT NOT NULL REFERENCES workflow_runs (run_id),
  step        INTEGER NOT NULL CHECK (step >= 0),
  node        TEXT NOT NULL CHECK (node IN ('signal_intake','supplier_context','policy_retrieval',
                'scenario_generation','constraint_validation','risk_comparison','manager_approval',
                'reporting','manual_review','controlled_error')),
  status      TEXT NOT NULL CHECK (status IN ('started','succeeded','failed','interrupted')),
  route       TEXT,
  detail_json TEXT CHECK (detail_json IS NULL OR json_valid(detail_json)),
  started_at  TEXT NOT NULL,
  finished_at TEXT,
  PRIMARY KEY (run_id, step, node)
) STRICT;

CREATE TABLE run_errors (
  run_id     TEXT NOT NULL REFERENCES workflow_runs (run_id),
  step       INTEGER NOT NULL,
  node       TEXT NOT NULL CHECK (node IN ('signal_intake','supplier_context','policy_retrieval',
               'scenario_generation','constraint_validation','risk_comparison','manager_approval',
               'reporting','manual_review','controlled_error')),
  error_code TEXT NOT NULL,
  message    TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (run_id, step, node)
) STRICT;

-- ===== Evidence (RetrievedEvidence) ==========================================
CREATE TABLE retrieved_evidence (
  run_id          TEXT NOT NULL REFERENCES workflow_runs (run_id),
  retrieval_round INTEGER NOT NULL CHECK (retrieval_round >= 1),
  query_id        TEXT NOT NULL,
  query_text      TEXT NOT NULL,
  doc_type        TEXT NOT NULL CHECK (doc_type IN ('contract','sop','supplier_policy')),
  tag             TEXT CHECK (tag IS NULL OR tag IN ('alternate_supplier_sourcing','expedited_air_freight',
                    'standard_freight','use_on_hand_inventory','supplier_allowlist_policy','spend_approval_policy')),
  rank            INTEGER NOT NULL CHECK (rank BETWEEN 1 AND 3),           -- top-3 (BRD §5)
  chunk_id        TEXT NOT NULL REFERENCES document_chunks (chunk_id),
  score           REAL NOT NULL,
  doc_id          TEXT NOT NULL,
  doc_name        TEXT NOT NULL,
  version         INTEGER NOT NULL,
  approval_status TEXT NOT NULL CHECK (approval_status = 'approved'),      -- approved evidence only
  page            INTEGER NOT NULL CHECK (page >= 1),
  section_id      TEXT NOT NULL,
  evidence_status TEXT NOT NULL CHECK (evidence_status IN ('usable','stale_review_expired','superseded','below_threshold')),
  created_at      TEXT NOT NULL,
  PRIMARY KEY (run_id, retrieval_round, query_id, rank),
  UNIQUE (run_id, retrieval_round, query_id, chunk_id)
) STRICT;

CREATE TABLE evidence_assessments (
  run_id          TEXT NOT NULL REFERENCES workflow_runs (run_id),
  retrieval_round INTEGER NOT NULL CHECK (retrieval_round >= 1),
  query_id        TEXT NOT NULL,
  doc_type        TEXT NOT NULL CHECK (doc_type IN ('contract','sop','supplier_policy')),
  tag             TEXT,
  status          TEXT NOT NULL CHECK (status IN ('evidenced','not_evidenced','insufficient_evidence',
                                                  'stale_source','index_outdated','retrieval_error')),
  detail          TEXT,
  assessed_at     TEXT NOT NULL,
  PRIMARY KEY (run_id, retrieval_round, query_id)
) STRICT;

-- ===== Generation budgets and attempts =======================================
CREATE TABLE generation_budgets (
  run_id                  TEXT NOT NULL REFERENCES workflow_runs (run_id),
  budget_seq              INTEGER NOT NULL CHECK (budget_seq >= 1),
  max_attempts            INTEGER NOT NULL CHECK (max_attempts BETWEEN 1 AND 5),
  granted_by              TEXT NOT NULL CHECK (granted_by IN ('initial','manual_review_retry')),
  granted_by_decision_seq INTEGER,
  granted_at              TEXT NOT NULL,
  PRIMARY KEY (run_id, budget_seq),
  CHECK ((granted_by = 'initial') = (budget_seq = 1)),
  CHECK ((granted_by = 'manual_review_retry') = (granted_by_decision_seq IS NOT NULL))
) STRICT;

CREATE TABLE generation_attempts (
  run_id                  TEXT NOT NULL,
  budget_seq              INTEGER NOT NULL,
  attempt_in_budget       INTEGER NOT NULL CHECK (attempt_in_budget >= 1),
  trigger                 TEXT NOT NULL CHECK (trigger IN ('initial','auto_retry_insufficient_feasible',
                            'manager_request_changes','manual_review_regenerate','manual_review_retry_retrieval')),
  trigger_decision_seq    INTEGER,
  feedback_json           TEXT NOT NULL CHECK (json_valid(feedback_json)),
  outcome                 TEXT CHECK (outcome IS NULL OR outcome IN ('scenarios_generated','model_output_invalid',
                            'provider_error','rate_limited','context_budget_exceeded')),
  llm_latency_ms          INTEGER CHECK (llm_latency_ms IS NULL OR llm_latency_ms >= 0),
  prompt_tokens           INTEGER CHECK (prompt_tokens IS NULL OR prompt_tokens >= 0),
  completion_tokens       INTEGER CHECK (completion_tokens IS NULL OR completion_tokens >= 0),
  rate_limit_429_count    INTEGER NOT NULL DEFAULT 0 CHECK (rate_limit_429_count >= 0),
  rate_limit_wait_ms      INTEGER NOT NULL DEFAULT 0 CHECK (rate_limit_wait_ms >= 0),
  rate_limit_headers_json TEXT CHECK (rate_limit_headers_json IS NULL OR json_valid(rate_limit_headers_json)),
  evidence_chunk_count    INTEGER CHECK (evidence_chunk_count IS NULL OR evidence_chunk_count >= 0),
  started_at              TEXT NOT NULL,
  PRIMARY KEY (run_id, budget_seq, attempt_in_budget),
  FOREIGN KEY (run_id, budget_seq) REFERENCES generation_budgets (run_id, budget_seq),
  CHECK ((trigger IN ('manager_request_changes','manual_review_regenerate','manual_review_retry_retrieval'))
         = (trigger_decision_seq IS NOT NULL)),
  CHECK (rate_limit_headers_json IS NULL OR
         (instr(lower(rate_limit_headers_json), 'authorization') = 0 AND instr(lower(rate_limit_headers_json), 'api-key') = 0))
) STRICT;

-- ===== Scenarios, validation (ResponseScenario, ConstraintResult) =============
CREATE TABLE response_scenarios (
  scenario_id          TEXT PRIMARY KEY,                   -- {run_id}:b{budget}:a{attempt}:s{idx}
  run_id               TEXT NOT NULL,
  budget_seq           INTEGER NOT NULL,
  attempt_in_budget    INTEGER NOT NULL,
  idx                  INTEGER NOT NULL CHECK (idx >= 0),
  title                TEXT NOT NULL,
  use_on_hand_units    INTEGER NOT NULL CHECK (use_on_hand_units >= 0),
  total_cost_cents     INTEGER CHECK (total_cost_cents IS NULL OR total_cost_cents >= 0),
  purchase_cost_cents  INTEGER CHECK (purchase_cost_cents IS NULL OR purchase_cost_cents >= 0),
  logistics_cost_cents INTEGER CHECK (logistics_cost_cents IS NULL OR logistics_cost_cents >= 0),
  lead_time_days       INTEGER CHECK (lead_time_days IS NULL OR lead_time_days >= 0),
  latest_delivery_date TEXT CHECK (latest_delivery_date IS NULL OR date(latest_delivery_date) IS latest_delivery_date),
  risk_score           REAL CHECK (risk_score IS NULL OR risk_score BETWEEN 1.0 AND 5.0),
  cost_breakdown_json  TEXT NOT NULL CHECK (json_valid(cost_breakdown_json)),
  assumptions_json     TEXT NOT NULL CHECK (json_valid(assumptions_json)),
  trade_offs_json      TEXT NOT NULL CHECK (json_valid(trade_offs_json)),
  risk_narrative       TEXT,                               -- LLM text, display only
  evidence_supported   INTEGER CHECK (evidence_supported IS NULL OR evidence_supported IN (0,1)),
  validation_status    TEXT NOT NULL DEFAULT 'pending' CHECK (validation_status IN ('pending','feasible','infeasible')),
  created_at           TEXT NOT NULL,
  validated_at         TEXT,
  UNIQUE (run_id, budget_seq, attempt_in_budget, idx),
  FOREIGN KEY (run_id, budget_seq, attempt_in_budget)
    REFERENCES generation_attempts (run_id, budget_seq, attempt_in_budget),
  CHECK (scenario_id = run_id || ':b' || budget_seq || ':a' || attempt_in_budget || ':s' || idx),
  CHECK ((validation_status = 'pending') = (evidence_supported IS NULL)),
  CHECK ((validation_status = 'pending') = (validated_at IS NULL)),
  CHECK (validation_status <> 'feasible' OR evidence_supported = 1)
) STRICT;

CREATE TABLE scenario_actions (
  scenario_id              TEXT NOT NULL REFERENCES response_scenarios (scenario_id),
  action_idx               INTEGER NOT NULL CHECK (action_idx >= 0),
  supplier_id              TEXT NOT NULL REFERENCES suppliers (supplier_id),
  item_id                  TEXT NOT NULL REFERENCES inventory_items (item_id),
  quantity                 INTEGER NOT NULL CHECK (quantity > 0),
  logistics_option_id      TEXT NOT NULL REFERENCES logistics_options (option_id),
  delivery_date            TEXT CHECK (delivery_date IS NULL OR date(delivery_date) IS delivery_date),
  line_purchase_cost_cents INTEGER CHECK (line_purchase_cost_cents IS NULL OR line_purchase_cost_cents >= 0),
  required_tags_json       TEXT NOT NULL CHECK (json_valid(required_tags_json)),
  evidence_refs_json       TEXT NOT NULL CHECK (json_valid(evidence_refs_json)),
  PRIMARY KEY (scenario_id, action_idx)
) STRICT;

CREATE TABLE constraint_results (
  scenario_id  TEXT NOT NULL REFERENCES response_scenarios (scenario_id),
  check_name   TEXT NOT NULL CHECK (check_name IN ('stock','lead_time','spend_limit','supplier_allowlist')),
  passed       INTEGER NOT NULL CHECK (passed IN (0,1)),
  observed     TEXT NOT NULL,
  threshold    TEXT NOT NULL,
  violation    TEXT,
  detail_json  TEXT NOT NULL CHECK (json_valid(detail_json)),
  evaluated_at TEXT NOT NULL,
  PRIMARY KEY (scenario_id, check_name),
  CHECK ((passed = 0) = (violation IS NOT NULL))
) STRICT;

CREATE TABLE evidence_checks (
  scenario_id               TEXT NOT NULL REFERENCES response_scenarios (scenario_id),
  claim_ref                 TEXT NOT NULL CHECK (claim_ref = 'on_hand' OR claim_ref GLOB 'action:[0-9]*'
                              OR claim_ref GLOB 'assumption:[0-9]*' OR claim_ref GLOB 'trade_off:[0-9]*'),
  required_tag              TEXT NOT NULL CHECK (required_tag IN ('membership_only','alternate_supplier_sourcing',
                              'expedited_air_freight','standard_freight','use_on_hand_inventory')),
  passed                    INTEGER NOT NULL CHECK (passed IN (0,1)),
  supporting_chunk_ids_json TEXT NOT NULL CHECK (json_valid(supporting_chunk_ids_json)),
  failure_reason            TEXT,
  PRIMARY KEY (scenario_id, claim_ref, required_tag),
  CHECK ((passed = 0) = (failure_reason IS NOT NULL))
) STRICT;

CREATE TABLE scenario_evidence (
  scenario_id TEXT NOT NULL REFERENCES response_scenarios (scenario_id),
  chunk_id    TEXT NOT NULL REFERENCES document_chunks (chunk_id),
  PRIMARY KEY (scenario_id, chunk_id)
) STRICT;

CREATE TABLE comparisons (
  run_id            TEXT NOT NULL REFERENCES workflow_runs (run_id),
  budget_seq        INTEGER NOT NULL,
  attempt_in_budget INTEGER NOT NULL,
  ranking_json      TEXT NOT NULL CHECK (json_valid(ranking_json) AND json_array_length(ranking_json) >= 2),
  rationale_json    TEXT NOT NULL CHECK (json_valid(rationale_json)),
  weights_json      TEXT NOT NULL CHECK (json_valid(weights_json)),
  created_at        TEXT NOT NULL,
  PRIMARY KEY (run_id, budget_seq, attempt_in_budget),
  CHECK (instr(ranking_json, '"selected"') = 0)          -- comparison never selects
) STRICT;

-- ===== Human review (ManagerDecision) =========================================
CREATE TABLE manual_review_cases (
  run_id                        TEXT NOT NULL REFERENCES workflow_runs (run_id),
  review_seq                    INTEGER NOT NULL CHECK (review_seq >= 1),
  reason_code                   TEXT NOT NULL CHECK (reason_code IN ('not_evidenced','insufficient_evidence',
                                  'stale_source','index_outdated','retrieval_error','model_output_invalid',
                                  'provider_error','rate_limited','context_budget_exceeded',
                                  'insufficient_feasible_scenarios','manager_rejected',
                                  'request_changes_budget_exhausted')),
  status                        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
  detail_json                   TEXT CHECK (detail_json IS NULL OR json_valid(detail_json)),
  allowed_actions_json          TEXT NOT NULL CHECK (json_valid(allowed_actions_json)),
  knowledge_fingerprint_at_open TEXT NOT NULL CHECK (length(knowledge_fingerprint_at_open) = 64),
  opened_at                     TEXT NOT NULL,
  outcome_decision_seq          INTEGER,
  resolved_at                   TEXT,
  PRIMARY KEY (run_id, review_seq),
  CHECK ((status = 'resolved') = (outcome_decision_seq IS NOT NULL)),
  CHECK ((status = 'resolved') = (resolved_at IS NOT NULL))
) STRICT;
CREATE UNIQUE INDEX one_open_review_per_run ON manual_review_cases (run_id) WHERE status = 'open';

CREATE TABLE manager_decisions (
  run_id            TEXT NOT NULL REFERENCES workflow_runs (run_id),
  decision_seq      INTEGER NOT NULL CHECK (decision_seq >= 1),
  kind              TEXT NOT NULL CHECK (kind IN ('approval','manual_review')),
  decision          TEXT NOT NULL CHECK (decision IN ('approve','reject','request_changes',
                                                      'retry_retrieval','regenerate','close','escalate')),
  scenario_id       TEXT REFERENCES response_scenarios (scenario_id),
  budget_seq        INTEGER,
  attempt_in_budget INTEGER,
  review_seq        INTEGER,
  rationale         TEXT NOT NULL CHECK (length(trim(rationale)) >= 10),
  actor_id          TEXT NOT NULL REFERENCES users (user_id),     -- approver / reviewer identity
  interrupt_id      TEXT NOT NULL,
  grants_new_budget INTEGER NOT NULL DEFAULT 0 CHECK (grants_new_budget IN (0,1)),
  decided_at        TEXT NOT NULL,
  PRIMARY KEY (run_id, decision_seq),
  UNIQUE (run_id, interrupt_id),
  FOREIGN KEY (run_id, review_seq) REFERENCES manual_review_cases (run_id, review_seq),
  CHECK (
    (kind = 'approval' AND decision IN ('approve','reject','request_changes')
       AND review_seq IS NULL AND budget_seq IS NOT NULL AND attempt_in_budget IS NOT NULL AND grants_new_budget = 0)
    OR
    (kind = 'manual_review' AND decision IN ('retry_retrieval','regenerate','close','escalate')
       AND review_seq IS NOT NULL AND scenario_id IS NULL
       AND grants_new_budget = (decision IN ('retry_retrieval','regenerate')))
  ),
  CHECK (decision <> 'approve' OR scenario_id IS NOT NULL)
) STRICT;

-- Selected plan: separate from feasibility (response_scenarios) and ranking (comparisons).
CREATE TABLE scenario_selections (
  run_id                TEXT PRIMARY KEY REFERENCES workflow_runs (run_id),   -- at most one per run
  scenario_id           TEXT NOT NULL REFERENCES response_scenarios (scenario_id),
  approval_decision_seq INTEGER NOT NULL,
  selected_at           TEXT NOT NULL,
  FOREIGN KEY (run_id, approval_decision_seq) REFERENCES manager_decisions (run_id, decision_seq)
) STRICT;

CREATE TABLE reports (
  run_id                TEXT PRIMARY KEY REFERENCES scenario_selections (run_id),
  selected_scenario_id  TEXT NOT NULL REFERENCES response_scenarios (scenario_id),
  approval_decision_seq INTEGER NOT NULL,
  report_json           TEXT NOT NULL CHECK (json_valid(report_json)),
  created_at            TEXT NOT NULL
) STRICT;

CREATE INDEX idx_scenarios_attempt ON response_scenarios (run_id, budget_seq, attempt_in_budget, validation_status);
CREATE INDEX idx_decisions_run_kind ON manager_decisions (run_id, kind, decision);
CREATE INDEX idx_evidence_run_round ON retrieved_evidence (run_id, retrieval_round);

-- =============================================================================
-- Triggers
-- =============================================================================

-- ---- append-only / immutable records ---------------------------------------
CREATE TRIGGER disruptions_immutable_u BEFORE UPDATE ON disruptions BEGIN SELECT RAISE(ABORT, 'disruptions are immutable'); END;
CREATE TRIGGER disruptions_immutable_d BEFORE DELETE ON disruptions BEGIN SELECT RAISE(ABORT, 'disruptions are immutable'); END;
CREATE TRIGGER run_errors_immutable_u BEFORE UPDATE ON run_errors BEGIN SELECT RAISE(ABORT, 'run_errors are append-only'); END;
CREATE TRIGGER run_errors_immutable_d BEFORE DELETE ON run_errors BEGIN SELECT RAISE(ABORT, 'run_errors are append-only'); END;
CREATE TRIGGER evidence_immutable_u BEFORE UPDATE ON retrieved_evidence BEGIN SELECT RAISE(ABORT, 'retrieved_evidence is append-only'); END;
CREATE TRIGGER evidence_immutable_d BEFORE DELETE ON retrieved_evidence BEGIN SELECT RAISE(ABORT, 'retrieved_evidence is append-only'); END;
CREATE TRIGGER assessments_immutable_u BEFORE UPDATE ON evidence_assessments BEGIN SELECT RAISE(ABORT, 'evidence_assessments are append-only'); END;
CREATE TRIGGER assessments_immutable_d BEFORE DELETE ON evidence_assessments BEGIN SELECT RAISE(ABORT, 'evidence_assessments are append-only'); END;
CREATE TRIGGER budgets_immutable_u BEFORE UPDATE ON generation_budgets BEGIN SELECT RAISE(ABORT, 'generation_budgets are append-only'); END;
CREATE TRIGGER budgets_immutable_d BEFORE DELETE ON generation_budgets BEGIN SELECT RAISE(ABORT, 'generation_budgets are append-only'); END;
CREATE TRIGGER attempts_immutable_d BEFORE DELETE ON generation_attempts BEGIN SELECT RAISE(ABORT, 'generation_attempts are append-only'); END;
CREATE TRIGGER scenarios_immutable_d BEFORE DELETE ON response_scenarios BEGIN SELECT RAISE(ABORT, 'response_scenarios are append-only'); END;
CREATE TRIGGER actions_immutable_u BEFORE UPDATE ON scenario_actions BEGIN SELECT RAISE(ABORT, 'scenario_actions are immutable'); END;
CREATE TRIGGER actions_immutable_d BEFORE DELETE ON scenario_actions BEGIN SELECT RAISE(ABORT, 'scenario_actions are immutable'); END;
CREATE TRIGGER results_immutable_u BEFORE UPDATE ON constraint_results BEGIN SELECT RAISE(ABORT, 'constraint_results are immutable'); END;
CREATE TRIGGER results_immutable_d BEFORE DELETE ON constraint_results BEGIN SELECT RAISE(ABORT, 'constraint_results are immutable'); END;
CREATE TRIGGER evchecks_immutable_u BEFORE UPDATE ON evidence_checks BEGIN SELECT RAISE(ABORT, 'evidence_checks are immutable'); END;
CREATE TRIGGER evchecks_immutable_d BEFORE DELETE ON evidence_checks BEGIN SELECT RAISE(ABORT, 'evidence_checks are immutable'); END;
CREATE TRIGGER scenario_evidence_immutable_u BEFORE UPDATE ON scenario_evidence BEGIN SELECT RAISE(ABORT, 'scenario_evidence is immutable'); END;
CREATE TRIGGER scenario_evidence_immutable_d BEFORE DELETE ON scenario_evidence BEGIN SELECT RAISE(ABORT, 'scenario_evidence is immutable'); END;
CREATE TRIGGER comparisons_immutable_u BEFORE UPDATE ON comparisons BEGIN SELECT RAISE(ABORT, 'comparisons are immutable'); END;
CREATE TRIGGER comparisons_immutable_d BEFORE DELETE ON comparisons BEGIN SELECT RAISE(ABORT, 'comparisons are immutable'); END;
CREATE TRIGGER reviews_immutable_d BEFORE DELETE ON manual_review_cases BEGIN SELECT RAISE(ABORT, 'manual_review_cases are append-only'); END;
CREATE TRIGGER decisions_immutable_u BEFORE UPDATE ON manager_decisions BEGIN SELECT RAISE(ABORT, 'manager_decisions are immutable'); END;
CREATE TRIGGER decisions_immutable_d BEFORE DELETE ON manager_decisions BEGIN SELECT RAISE(ABORT, 'manager_decisions are immutable'); END;
CREATE TRIGGER selections_immutable_u BEFORE UPDATE ON scenario_selections BEGIN SELECT RAISE(ABORT, 'scenario_selections are immutable'); END;
CREATE TRIGGER selections_immutable_d BEFORE DELETE ON scenario_selections BEGIN SELECT RAISE(ABORT, 'scenario_selections are immutable'); END;
CREATE TRIGGER reports_immutable_u BEFORE UPDATE ON reports BEGIN SELECT RAISE(ABORT, 'reports are immutable'); END;
CREATE TRIGGER reports_immutable_d BEFORE DELETE ON reports BEGIN SELECT RAISE(ABORT, 'reports are immutable'); END;
CREATE TRIGGER node_events_immutable_d BEFORE DELETE ON node_events BEGIN SELECT RAISE(ABORT, 'node_events are append-only'); END;
CREATE TRIGGER workflow_runs_no_delete BEFORE DELETE ON workflow_runs BEGIN SELECT RAISE(ABORT, 'workflow_runs cannot be deleted'); END;
CREATE TRIGGER section_tags_immutable_u BEFORE UPDATE ON section_tags BEGIN SELECT RAISE(ABORT, 'section_tags come from the approved manifest and are immutable'); END;

-- ---- knowledge -------------------------------------------------------------
CREATE TRIGGER section_tags_rules BEFORE INSERT ON section_tags
WHEN NOT EXISTS (SELECT 1 FROM section_tags t WHERE t.doc_id = NEW.doc_id AND t.version = NEW.version
                 AND t.section_id = NEW.section_id AND t.tag = NEW.tag)
BEGIN
  SELECT CASE
    WHEN (SELECT doc_type FROM policy_sources WHERE doc_id = NEW.doc_id AND version = NEW.version) NOT IN (
           CASE NEW.tag
             WHEN 'alternate_supplier_sourcing' THEN 'contract'
             WHEN 'supplier_allowlist_policy' THEN 'supplier_policy'
             WHEN 'spend_approval_policy' THEN 'supplier_policy'
             ELSE 'sop' END,
           CASE NEW.tag WHEN 'alternate_supplier_sourcing' THEN 'supplier_policy' ELSE '-' END)
      THEN RAISE(ABORT, 'tag not allowed for this document type')
    WHEN NEW.tag = 'expedited_air_freight' AND
         (SELECT COUNT(*) FROM json_each(NEW.scope_modes_json) WHERE value <> 'air') > 0
      THEN RAISE(ABORT, 'expedited_air_freight scope must be air only')
    WHEN NEW.tag = 'standard_freight' AND
         (SELECT COUNT(*) FROM json_each(NEW.scope_modes_json) WHERE value NOT IN ('sea','road','rail')) > 0
      THEN RAISE(ABORT, 'standard_freight scope must be sea/road/rail only')
  END;
END;

-- ---- workflow runs: insert and status machine --------------------------------
CREATE TRIGGER workflow_runs_insert_state BEFORE INSERT ON workflow_runs
WHEN NOT EXISTS (SELECT 1 FROM workflow_runs r WHERE r.run_id = NEW.run_id)
BEGIN
  SELECT CASE
    WHEN NEW.status <> 'in_progress' OR NEW.budget_seq <> 1 OR NEW.attempt_in_budget <> 0
         OR NEW.total_generation_attempts <> 0 OR NEW.manual_review_retries_used <> 0
      THEN RAISE(ABORT, 'a new run must start in_progress with zeroed counters')
    WHEN instr(lower(NEW.config_json), 'api_key"') > 0 OR instr(NEW.config_json, 'gsk_') > 0
      THEN RAISE(ABORT, 'config_json must not contain secrets')
  END;
END;

CREATE TRIGGER workflow_runs_terminal_immutable BEFORE UPDATE ON workflow_runs
WHEN OLD.status IN ('completed','closed','escalated','failed')
BEGIN SELECT RAISE(ABORT, 'terminal runs are immutable'); END;

CREATE TRIGGER workflow_runs_counters_monotonic BEFORE UPDATE ON workflow_runs
WHEN NEW.budget_seq < OLD.budget_seq OR NEW.total_generation_attempts < OLD.total_generation_attempts
  OR NEW.manual_review_retries_used < OLD.manual_review_retries_used
  OR NEW.run_id <> OLD.run_id OR NEW.submitted_by <> OLD.submitted_by
  OR NEW.max_scenario_attempts <> OLD.max_scenario_attempts
  OR NEW.max_manual_review_retries <> OLD.max_manual_review_retries
BEGIN SELECT RAISE(ABORT, 'run identity, limits and counters cannot move backwards'); END;

CREATE TRIGGER workflow_runs_status_transition BEFORE UPDATE OF status ON workflow_runs
WHEN NEW.status <> OLD.status AND NOT (
     (OLD.status = 'in_progress'       AND NEW.status IN ('awaiting_approval','manual_review','completed','failed'))
  OR (OLD.status = 'awaiting_approval' AND NEW.status IN ('in_progress','manual_review','failed'))
  OR (OLD.status = 'manual_review'     AND NEW.status IN ('in_progress','closed','escalated','failed')))
BEGIN SELECT RAISE(ABORT, 'invalid workflow status transition'); END;

-- Manager approval requires >= 2 feasible scenarios of the CURRENT attempt and a comparison.
CREATE TRIGGER workflow_runs_to_awaiting_approval BEFORE UPDATE OF status ON workflow_runs
WHEN NEW.status = 'awaiting_approval' AND OLD.status <> 'awaiting_approval' AND (
     NOT EXISTS (SELECT 1 FROM comparisons c WHERE c.run_id = NEW.run_id
                 AND c.budget_seq = NEW.budget_seq AND c.attempt_in_budget = NEW.attempt_in_budget)
  OR (SELECT COUNT(*) FROM response_scenarios s WHERE s.run_id = NEW.run_id AND s.budget_seq = NEW.budget_seq
      AND s.attempt_in_budget = NEW.attempt_in_budget AND s.validation_status = 'feasible') < 2)
BEGIN SELECT RAISE(ABORT, 'approval requires a comparison of at least two feasible scenarios of the current attempt'); END;

CREATE TRIGGER workflow_runs_to_completed BEFORE UPDATE OF status ON workflow_runs
WHEN NEW.status = 'completed' AND OLD.status <> 'completed'
 AND NOT EXISTS (SELECT 1 FROM reports p WHERE p.run_id = NEW.run_id)
BEGIN SELECT RAISE(ABORT, 'a run can only complete after its report exists'); END;

CREATE TRIGGER workflow_runs_resume_after_approval BEFORE UPDATE OF status ON workflow_runs
WHEN OLD.status = 'awaiting_approval' AND NEW.status = 'in_progress'
 AND NOT EXISTS (SELECT 1 FROM manager_decisions d WHERE d.run_id = NEW.run_id AND d.kind = 'approval'
                 AND d.decision IN ('approve','request_changes')
                 AND d.budget_seq = OLD.budget_seq AND d.attempt_in_budget = OLD.attempt_in_budget)
BEGIN SELECT RAISE(ABORT, 'leaving approval requires an approve or request_changes decision for the current attempt'); END;

CREATE TRIGGER workflow_runs_reject_to_review BEFORE UPDATE OF status ON workflow_runs
WHEN OLD.status = 'awaiting_approval' AND NEW.status = 'manual_review'
 AND NOT EXISTS (SELECT 1 FROM manager_decisions d WHERE d.run_id = NEW.run_id AND d.kind = 'approval'
                 AND d.decision IN ('reject','request_changes')
                 AND d.budget_seq = OLD.budget_seq AND d.attempt_in_budget = OLD.attempt_in_budget)
BEGIN SELECT RAISE(ABORT, 'moving from approval to manual review requires a reject or request_changes decision'); END;

CREATE TRIGGER workflow_runs_resume_after_review BEFORE UPDATE OF status ON workflow_runs
WHEN OLD.status = 'manual_review' AND NEW.status IN ('in_progress','closed','escalated')
 AND NOT EXISTS (SELECT 1 FROM manager_decisions d WHERE d.run_id = NEW.run_id AND d.kind = 'manual_review'
                 AND d.review_seq = (SELECT MAX(review_seq) FROM manual_review_cases m WHERE m.run_id = NEW.run_id)
                 AND d.decision = CASE NEW.status WHEN 'closed' THEN 'close' WHEN 'escalated' THEN 'escalate'
                                                  ELSE d.decision END
                 AND (NEW.status <> 'in_progress' OR d.decision IN ('retry_retrieval','regenerate')))
BEGIN SELECT RAISE(ABORT, 'leaving manual review requires the matching reviewer decision'); END;

-- No plan may be selected while a case is under manual review or closed/escalated.
CREATE TRIGGER workflow_runs_no_review_after_selection BEFORE UPDATE OF status ON workflow_runs
WHEN NEW.status IN ('manual_review','closed','escalated') AND NEW.status <> OLD.status
 AND EXISTS (SELECT 1 FROM scenario_selections x WHERE x.run_id = NEW.run_id)
BEGIN SELECT RAISE(ABORT, 'a run with a selected scenario cannot enter manual review, closed or escalated'); END;

-- ---- node events --------------------------------------------------------------
CREATE TRIGGER node_events_status_transition BEFORE UPDATE OF status ON node_events
WHEN NEW.status <> OLD.status AND (OLD.status IN ('succeeded','failed') OR NEW.status = 'started')
BEGIN SELECT RAISE(ABORT, 'invalid node event status transition'); END;

CREATE TRIGGER node_events_key_immutable BEFORE UPDATE ON node_events
WHEN NEW.run_id <> OLD.run_id OR NEW.step <> OLD.step OR NEW.node <> OLD.node OR NEW.started_at <> OLD.started_at
BEGIN SELECT RAISE(ABORT, 'node event identity is immutable'); END;

-- ---- evidence -------------------------------------------------------------------
CREATE TRIGGER retrieved_evidence_rules BEFORE INSERT ON retrieved_evidence
WHEN NOT EXISTS (SELECT 1 FROM retrieved_evidence e WHERE e.run_id = NEW.run_id
                 AND e.retrieval_round = NEW.retrieval_round AND e.query_id = NEW.query_id AND e.rank = NEW.rank)
BEGIN
  SELECT CASE
    WHEN (SELECT ps.approval_status FROM document_chunks c
          JOIN policy_sources ps ON ps.doc_id = c.doc_id AND ps.version = c.version
          WHERE c.chunk_id = NEW.chunk_id) IS NOT 'approved'
      THEN RAISE(ABORT, 'only chunks of approved policy sources may be retrieved')
    WHEN NOT EXISTS (SELECT 1 FROM document_chunks c WHERE c.chunk_id = NEW.chunk_id
                     AND c.doc_id = NEW.doc_id AND c.version = NEW.version
                     AND c.page = NEW.page AND c.section_id = NEW.section_id)
      THEN RAISE(ABORT, 'evidence citation metadata does not match the chunk')
    WHEN (SELECT doc_type FROM policy_sources WHERE doc_id = NEW.doc_id AND version = NEW.version) <> NEW.doc_type
      THEN RAISE(ABORT, 'evidence doc_type does not match the policy source')
  END;
END;

-- ---- generation budgets and attempts --------------------------------------------
CREATE TRIGGER generation_budgets_rules BEFORE INSERT ON generation_budgets
WHEN NOT EXISTS (SELECT 1 FROM generation_budgets b WHERE b.run_id = NEW.run_id AND b.budget_seq = NEW.budget_seq)
BEGIN
  SELECT CASE
    WHEN NEW.budget_seq <> COALESCE((SELECT MAX(budget_seq) FROM generation_budgets WHERE run_id = NEW.run_id), 0) + 1
      THEN RAISE(ABORT, 'budget_seq must be sequential')
    WHEN NEW.max_attempts <> (SELECT max_scenario_attempts FROM workflow_runs WHERE run_id = NEW.run_id)
      THEN RAISE(ABORT, 'budget size must equal the run limit')
    WHEN NEW.granted_by = 'manual_review_retry' AND NOT EXISTS (
           SELECT 1 FROM manager_decisions d WHERE d.run_id = NEW.run_id
           AND d.decision_seq = NEW.granted_by_decision_seq AND d.grants_new_budget = 1)
      THEN RAISE(ABORT, 'a new budget must be granted by a manual-review retry decision')
  END;
END;

CREATE TRIGGER generation_attempts_rules BEFORE INSERT ON generation_attempts
WHEN NOT EXISTS (SELECT 1 FROM generation_attempts a WHERE a.run_id = NEW.run_id
                 AND a.budget_seq = NEW.budget_seq AND a.attempt_in_budget = NEW.attempt_in_budget)
BEGIN
  SELECT CASE
    WHEN NEW.attempt_in_budget > (SELECT max_attempts FROM generation_budgets
                                  WHERE run_id = NEW.run_id AND budget_seq = NEW.budget_seq)
      THEN RAISE(ABORT, 'attempt exceeds the generation budget')
    WHEN NEW.attempt_in_budget <> COALESCE((SELECT MAX(attempt_in_budget) FROM generation_attempts
                                            WHERE run_id = NEW.run_id AND budget_seq = NEW.budget_seq), 0) + 1
      THEN RAISE(ABORT, 'attempts must be sequential within a budget')
    WHEN NEW.budget_seq <> (SELECT MAX(budget_seq) FROM generation_budgets WHERE run_id = NEW.run_id)
      THEN RAISE(ABORT, 'attempts are only allowed in the latest budget')
    WHEN (SELECT status FROM workflow_runs WHERE run_id = NEW.run_id) <> 'in_progress'
      THEN RAISE(ABORT, 'generation requires an in_progress run')
  END;
END;

CREATE TRIGGER generation_attempts_update BEFORE UPDATE ON generation_attempts
WHEN OLD.outcome IS NOT NULL
  OR NEW.run_id <> OLD.run_id OR NEW.budget_seq <> OLD.budget_seq OR NEW.attempt_in_budget <> OLD.attempt_in_budget
  OR NEW.trigger <> OLD.trigger OR NEW.trigger_decision_seq IS NOT OLD.trigger_decision_seq
  OR NEW.feedback_json <> OLD.feedback_json OR NEW.started_at <> OLD.started_at
BEGIN SELECT RAISE(ABORT, 'an attempt may only record its outcome once'); END;

-- ---- scenarios and validation -------------------------------------------------------
CREATE TRIGGER response_scenarios_insert BEFORE INSERT ON response_scenarios
WHEN NOT EXISTS (SELECT 1 FROM response_scenarios s WHERE s.scenario_id = NEW.scenario_id)
BEGIN
  SELECT CASE
    WHEN NEW.validation_status <> 'pending'
      THEN RAISE(ABORT, 'scenarios are inserted as pending; validation is a separate step')
    WHEN (SELECT status FROM workflow_runs WHERE run_id = NEW.run_id) <> 'in_progress'
      THEN RAISE(ABORT, 'scenarios can only be generated while the run is in_progress')
  END;
END;

CREATE TRIGGER response_scenarios_validation BEFORE UPDATE ON response_scenarios
BEGIN
  SELECT CASE
    WHEN OLD.validation_status <> 'pending'
      THEN RAISE(ABORT, 'validated scenarios are immutable')
    WHEN NEW.scenario_id <> OLD.scenario_id OR NEW.run_id <> OLD.run_id OR NEW.budget_seq <> OLD.budget_seq
         OR NEW.attempt_in_budget <> OLD.attempt_in_budget OR NEW.idx <> OLD.idx
         OR NEW.use_on_hand_units <> OLD.use_on_hand_units
         OR NEW.total_cost_cents IS NOT OLD.total_cost_cents OR NEW.lead_time_days IS NOT OLD.lead_time_days
         OR NEW.risk_score IS NOT OLD.risk_score
      THEN RAISE(ABORT, 'only the validation outcome of a scenario may change')
    WHEN NEW.validation_status <> 'pending'
         AND (SELECT COUNT(*) FROM constraint_results r WHERE r.scenario_id = NEW.scenario_id) <> 4
      THEN RAISE(ABORT, 'all four deterministic checks must be recorded before validation')
    WHEN NEW.validation_status = 'feasible' AND (
           (SELECT COUNT(*) FROM constraint_results r WHERE r.scenario_id = NEW.scenario_id AND r.passed = 1) <> 4
        OR EXISTS (SELECT 1 FROM evidence_checks e WHERE e.scenario_id = NEW.scenario_id AND e.passed = 0)
        OR NOT EXISTS (SELECT 1 FROM evidence_checks e WHERE e.scenario_id = NEW.scenario_id AND e.passed = 1
                       AND e.required_tag <> 'membership_only'))
      THEN RAISE(ABORT, 'feasible requires all four checks passed and supported evidence')
    WHEN NEW.validation_status = 'infeasible' AND NEW.evidence_supported = 1
         AND (SELECT COUNT(*) FROM constraint_results r WHERE r.scenario_id = NEW.scenario_id AND r.passed = 1) = 4
      THEN RAISE(ABORT, 'a scenario passing every check with supported evidence cannot be marked infeasible')
    WHEN NEW.evidence_supported = 1
         AND EXISTS (SELECT 1 FROM evidence_checks e WHERE e.scenario_id = NEW.scenario_id AND e.passed = 0)
      THEN RAISE(ABORT, 'evidence_supported contradicts failed evidence checks')
  END;
END;

CREATE TRIGGER scenario_actions_pending_only BEFORE INSERT ON scenario_actions
WHEN NOT EXISTS (SELECT 1 FROM scenario_actions a WHERE a.scenario_id = NEW.scenario_id AND a.action_idx = NEW.action_idx)
 AND (SELECT validation_status FROM response_scenarios WHERE scenario_id = NEW.scenario_id) IS NOT 'pending'
BEGIN SELECT RAISE(ABORT, 'actions can only be added to pending scenarios'); END;

CREATE TRIGGER constraint_results_pending_only BEFORE INSERT ON constraint_results
WHEN NOT EXISTS (SELECT 1 FROM constraint_results r WHERE r.scenario_id = NEW.scenario_id AND r.check_name = NEW.check_name)
 AND (SELECT validation_status FROM response_scenarios WHERE scenario_id = NEW.scenario_id) IS NOT 'pending'
BEGIN SELECT RAISE(ABORT, 'checks can only be recorded for pending scenarios'); END;

CREATE TRIGGER evidence_checks_pending_only BEFORE INSERT ON evidence_checks
WHEN NOT EXISTS (SELECT 1 FROM evidence_checks e WHERE e.scenario_id = NEW.scenario_id
                 AND e.claim_ref = NEW.claim_ref AND e.required_tag = NEW.required_tag)
 AND (SELECT validation_status FROM response_scenarios WHERE scenario_id = NEW.scenario_id) IS NOT 'pending'
BEGIN SELECT RAISE(ABORT, 'evidence checks can only be recorded for pending scenarios'); END;

CREATE TRIGGER comparisons_feasible_only BEFORE INSERT ON comparisons
WHEN NOT EXISTS (SELECT 1 FROM comparisons c WHERE c.run_id = NEW.run_id AND c.budget_seq = NEW.budget_seq
                 AND c.attempt_in_budget = NEW.attempt_in_budget)
BEGIN
  SELECT CASE
    WHEN EXISTS (SELECT 1 FROM json_each(NEW.ranking_json) j
                 WHERE NOT EXISTS (SELECT 1 FROM response_scenarios s WHERE s.scenario_id = j.value ->> 'scenario_id'
                                   AND s.run_id = NEW.run_id AND s.budget_seq = NEW.budget_seq
                                   AND s.attempt_in_budget = NEW.attempt_in_budget AND s.validation_status = 'feasible'))
      THEN RAISE(ABORT, 'a comparison may only rank feasible scenarios of the same attempt')
  END;
END;

-- ---- manual review cases ------------------------------------------------------------
CREATE TRIGGER manual_review_cases_insert BEFORE INSERT ON manual_review_cases
WHEN NOT EXISTS (SELECT 1 FROM manual_review_cases m WHERE m.run_id = NEW.run_id AND m.review_seq = NEW.review_seq)
BEGIN
  SELECT CASE
    WHEN NEW.status <> 'open' THEN RAISE(ABORT, 'review cases open in status open')
    WHEN (SELECT status FROM workflow_runs WHERE run_id = NEW.run_id) <> 'manual_review'
      THEN RAISE(ABORT, 'a review case requires the run to be in manual_review')
    WHEN NEW.review_seq <> COALESCE((SELECT MAX(review_seq) FROM manual_review_cases WHERE run_id = NEW.run_id), 0) + 1
      THEN RAISE(ABORT, 'review_seq must be sequential')
    WHEN NOT EXISTS (SELECT 1 FROM json_each(NEW.allowed_actions_json) WHERE value = 'close')
      OR NOT EXISTS (SELECT 1 FROM json_each(NEW.allowed_actions_json) WHERE value = 'escalate')
      THEN RAISE(ABORT, 'close and escalate must always be allowed')
    WHEN EXISTS (SELECT 1 FROM json_each(NEW.allowed_actions_json)
                 WHERE value NOT IN ('retry_retrieval','regenerate','close','escalate'))
      THEN RAISE(ABORT, 'unknown manual review action')
    WHEN NEW.reason_code IN ('not_evidenced','insufficient_evidence','stale_source','index_outdated','retrieval_error')
         AND EXISTS (SELECT 1 FROM json_each(NEW.allowed_actions_json) WHERE value = 'regenerate')
      THEN RAISE(ABORT, 'regeneration cannot resolve an evidence problem')
    WHEN (SELECT manual_review_retries_used >= max_manual_review_retries FROM workflow_runs WHERE run_id = NEW.run_id)
         AND EXISTS (SELECT 1 FROM json_each(NEW.allowed_actions_json) WHERE value IN ('retry_retrieval','regenerate'))
      THEN RAISE(ABORT, 'manual-review retry limit reached: only close or escalate allowed')
  END;
END;

CREATE TRIGGER manual_review_cases_update BEFORE UPDATE ON manual_review_cases
BEGIN
  SELECT CASE
    WHEN OLD.status = 'resolved' THEN RAISE(ABORT, 'resolved review cases are immutable')
    WHEN NEW.status <> 'resolved' OR NEW.run_id <> OLD.run_id OR NEW.review_seq <> OLD.review_seq
         OR NEW.reason_code <> OLD.reason_code OR NEW.allowed_actions_json <> OLD.allowed_actions_json
         OR NEW.knowledge_fingerprint_at_open <> OLD.knowledge_fingerprint_at_open OR NEW.opened_at <> OLD.opened_at
      THEN RAISE(ABORT, 'a review case may only move from open to resolved')
    WHEN NOT EXISTS (SELECT 1 FROM manager_decisions d WHERE d.run_id = NEW.run_id
                     AND d.decision_seq = NEW.outcome_decision_seq AND d.kind = 'manual_review'
                     AND d.review_seq = NEW.review_seq)
      THEN RAISE(ABORT, 'resolution must reference the reviewer decision for this case')
  END;
END;

-- ---- manager decisions ---------------------------------------------------------------
-- Identical replay (same interrupt_id and content) passes silently to the UNIQUE constraint;
-- a replay that changes anything is rejected.
CREATE TRIGGER manager_decisions_conflicting_replay BEFORE INSERT ON manager_decisions
WHEN EXISTS (SELECT 1 FROM manager_decisions d WHERE d.run_id = NEW.run_id
             AND (d.interrupt_id = NEW.interrupt_id OR d.decision_seq = NEW.decision_seq)
             AND (d.interrupt_id <> NEW.interrupt_id OR d.decision_seq <> NEW.decision_seq OR d.kind <> NEW.kind
                  OR d.decision <> NEW.decision OR d.scenario_id IS NOT NEW.scenario_id
                  OR d.actor_id <> NEW.actor_id OR d.rationale <> NEW.rationale
                  OR d.review_seq IS NOT NEW.review_seq OR d.budget_seq IS NOT NEW.budget_seq
                  OR d.attempt_in_budget IS NOT NEW.attempt_in_budget))
BEGIN SELECT RAISE(ABORT, 'conflicting decision replay'); END;

CREATE TRIGGER manager_decisions_rules BEFORE INSERT ON manager_decisions
WHEN NOT EXISTS (SELECT 1 FROM manager_decisions d WHERE d.run_id = NEW.run_id AND d.interrupt_id = NEW.interrupt_id)
BEGIN
  SELECT CASE
    WHEN NEW.decision_seq <> COALESCE((SELECT MAX(decision_seq) FROM manager_decisions WHERE run_id = NEW.run_id), 0) + 1
      THEN RAISE(ABORT, 'decision_seq must be sequential')
    WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = NEW.actor_id
                     AND u.role = 'supply_chain_manager' AND u.active = 1)
      THEN RAISE(ABORT, 'decisions must be made by an active supply-chain manager')
    -- approval decisions
    WHEN NEW.kind = 'approval' AND (SELECT status FROM workflow_runs WHERE run_id = NEW.run_id) <> 'awaiting_approval'
      THEN RAISE(ABORT, 'approval decisions require the run to be awaiting approval')
    WHEN NEW.kind = 'approval' AND (NEW.budget_seq, NEW.attempt_in_budget) IS NOT
         (SELECT budget_seq, attempt_in_budget FROM workflow_runs WHERE run_id = NEW.run_id)
      THEN RAISE(ABORT, 'approval decisions must refer to the current attempt')
    WHEN NEW.kind = 'approval' AND NEW.scenario_id IS NOT NULL AND NOT EXISTS (
           SELECT 1 FROM response_scenarios s WHERE s.scenario_id = NEW.scenario_id AND s.run_id = NEW.run_id
           AND s.budget_seq = NEW.budget_seq AND s.attempt_in_budget = NEW.attempt_in_budget)
      THEN RAISE(ABORT, 'scenario does not belong to this run and attempt')
    WHEN NEW.decision = 'approve' AND (SELECT validation_status FROM response_scenarios
                                       WHERE scenario_id = NEW.scenario_id) <> 'feasible'
      THEN RAISE(ABORT, 'only a feasible scenario can be approved')
    -- manual review decisions
    WHEN NEW.kind = 'manual_review' AND (SELECT status FROM workflow_runs WHERE run_id = NEW.run_id) <> 'manual_review'
      THEN RAISE(ABORT, 'manual-review decisions require the run to be in manual_review')
    WHEN NEW.kind = 'manual_review' AND NOT EXISTS (SELECT 1 FROM manual_review_cases m WHERE m.run_id = NEW.run_id
                                                    AND m.review_seq = NEW.review_seq AND m.status = 'open')
      THEN RAISE(ABORT, 'manual-review decisions require the open review case')
    WHEN NEW.kind = 'manual_review' AND NOT EXISTS (
           SELECT 1 FROM manual_review_cases m, json_each(m.allowed_actions_json) j
           WHERE m.run_id = NEW.run_id AND m.review_seq = NEW.review_seq AND j.value = NEW.decision)
      THEN RAISE(ABORT, 'action not allowed for this review case')
  END;
END;

-- ---- selection and report ---------------------------------------------------------------
CREATE TRIGGER scenario_selections_conflicting_replay BEFORE INSERT ON scenario_selections
WHEN EXISTS (SELECT 1 FROM scenario_selections x WHERE x.run_id = NEW.run_id
             AND (x.scenario_id <> NEW.scenario_id OR x.approval_decision_seq <> NEW.approval_decision_seq))
BEGIN SELECT RAISE(ABORT, 'a different scenario is already selected for this run'); END;

CREATE TRIGGER scenario_selections_rules BEFORE INSERT ON scenario_selections
WHEN NOT EXISTS (SELECT 1 FROM scenario_selections x WHERE x.run_id = NEW.run_id)
BEGIN
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM manager_decisions d WHERE d.run_id = NEW.run_id
                     AND d.decision_seq = NEW.approval_decision_seq AND d.kind = 'approval'
                     AND d.decision = 'approve' AND d.scenario_id = NEW.scenario_id)
      THEN RAISE(ABORT, 'selection requires the approve decision for this scenario')
    WHEN (SELECT validation_status FROM response_scenarios WHERE scenario_id = NEW.scenario_id) <> 'feasible'
      THEN RAISE(ABORT, 'only a feasible scenario can be selected')
    WHEN (SELECT status FROM workflow_runs WHERE run_id = NEW.run_id) NOT IN ('awaiting_approval','in_progress')
      THEN RAISE(ABORT, 'selection is not allowed in this run state')
  END;
END;

CREATE TRIGGER reports_conflicting_replay BEFORE INSERT ON reports
WHEN EXISTS (SELECT 1 FROM reports p WHERE p.run_id = NEW.run_id
             AND (p.selected_scenario_id <> NEW.selected_scenario_id OR p.approval_decision_seq <> NEW.approval_decision_seq
                  OR p.report_json <> NEW.report_json))
BEGIN SELECT RAISE(ABORT, 'a different report already exists for this run'); END;

CREATE TRIGGER reports_rules BEFORE INSERT ON reports
WHEN NOT EXISTS (SELECT 1 FROM reports p WHERE p.run_id = NEW.run_id)
BEGIN
  SELECT CASE
    WHEN (SELECT status FROM workflow_runs WHERE run_id = NEW.run_id) <> 'in_progress'
      THEN RAISE(ABORT, 'reports are generated only for an approved, in_progress run')
    WHEN NOT EXISTS (SELECT 1 FROM scenario_selections x WHERE x.run_id = NEW.run_id
                     AND x.scenario_id = NEW.selected_scenario_id AND x.approval_decision_seq = NEW.approval_decision_seq)
      THEN RAISE(ABORT, 'report must reference the approved selection')
  END;
END;
