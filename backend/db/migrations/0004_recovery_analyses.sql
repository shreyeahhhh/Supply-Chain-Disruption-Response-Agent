-- =============================================================================
-- 0004_recovery_analyses.sql — additive (no existing table or row changed)
--
-- Recovery Advisor (docs/design/recovery_advisor.md). When a run is in manual review
-- because fewer than two distinct plans passed the four checks, a Supply-Chain Manager
-- may request an analysis of what would have to change for two compliant plans to
-- exist, and whether the approved documents allow that change.
--
-- An analysis is advisory: it changes no run status, decision, selection, scenario,
-- retry count or case value. Every figure is computed deterministically on a
-- hypothetical copy of the case; the model only assesses policy, with citations.
-- Rows are append-only (audit).
-- =============================================================================

CREATE TABLE recovery_analyses (
  run_id            TEXT NOT NULL,
  review_seq        INTEGER NOT NULL,
  analysis_seq      INTEGER NOT NULL CHECK (analysis_seq >= 1),
  requested_by      TEXT NOT NULL REFERENCES users (user_id),
  options_json      TEXT NOT NULL CHECK (json_valid(options_json)),
  assessment_json   TEXT CHECK (assessment_json IS NULL OR json_valid(assessment_json)),
  assessment_status TEXT NOT NULL CHECK (assessment_status IN ('assessed', 'assessment_unavailable', 'not_required')),
  llm_model         TEXT,
  index_build_id    TEXT,
  created_at        TEXT NOT NULL,
  PRIMARY KEY (run_id, review_seq, analysis_seq),
  FOREIGN KEY (run_id, review_seq) REFERENCES manual_review_cases (run_id, review_seq)
) STRICT;

CREATE TRIGGER recovery_analyses_rules BEFORE INSERT ON recovery_analyses
BEGIN
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = NEW.requested_by
                     AND u.role = 'supply_chain_manager' AND u.active = 1)
      THEN RAISE(ABORT, 'recovery analyses are requested by an active supply-chain manager')
    WHEN NOT EXISTS (SELECT 1 FROM manual_review_cases m WHERE m.run_id = NEW.run_id
                     AND m.review_seq = NEW.review_seq AND m.status = 'open'
                     AND m.reason_code = 'insufficient_feasible_scenarios')
      THEN RAISE(ABORT, 'recovery analyses are only allowed on an open review case for insufficient feasible scenarios')
    WHEN NEW.analysis_seq <> (SELECT COALESCE(MAX(a.analysis_seq), 0) + 1 FROM recovery_analyses a
                              WHERE a.run_id = NEW.run_id AND a.review_seq = NEW.review_seq)
      THEN RAISE(ABORT, 'recovery analyses are numbered consecutively per review case')
  END;
END;

CREATE TRIGGER recovery_analyses_immutable_u BEFORE UPDATE ON recovery_analyses
BEGIN SELECT RAISE(ABORT, 'recovery_analyses are immutable'); END;
CREATE TRIGGER recovery_analyses_immutable_d BEFORE DELETE ON recovery_analyses
BEGIN SELECT RAISE(ABORT, 'recovery_analyses are immutable'); END;
