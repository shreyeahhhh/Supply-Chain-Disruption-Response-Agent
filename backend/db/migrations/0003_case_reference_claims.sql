-- =============================================================================
-- 0003_case_reference_claims.sql — additive (no existing table or row changed)
--
-- Duplicate-submission protection for case references (evaluator finding, 2026-11-25).
--
-- Policy: one case reference (case_id) may have at most ONE run that is
--   in_progress, awaiting_approval, manual_review or completed ("blocking" states).
-- A new run for the same reference is allowed again once every earlier run is
--   failed, closed or escalated (a legitimate retry after a rejected signal, a
--   closed case or an escalation). Decision 2 still holds: one case_id may have many
--   runs over time, each with its own run_id and audit history.
--
-- Enforcement:
-- * case_reference_claims holds one row per case_id (PRIMARY KEY), pointing at the
--   run that last claimed the reference. The claim is written in the same
--   BEGIN IMMEDIATE transaction that creates the run, so concurrent submissions are
--   serialised by SQLite's write lock and the second one sees the first claim.
-- * The triggers below are the database-level guard: a claim cannot be inserted or
--   moved while a blocking run exists for that case_id, whether that run is known
--   through an earlier claim or through its recorded disruption (which covers runs
--   created before this migration).
-- =============================================================================

CREATE TABLE case_reference_claims (
  case_id    TEXT PRIMARY KEY CHECK (length(case_id) BETWEEN 1 AND 64),
  run_id     TEXT NOT NULL REFERENCES workflow_runs (run_id),
  claimed_at TEXT NOT NULL
) STRICT;

CREATE TRIGGER case_reference_claims_insert_guard BEFORE INSERT ON case_reference_claims
WHEN EXISTS (SELECT 1 FROM disruptions d JOIN workflow_runs r ON r.run_id = d.run_id
             WHERE d.case_id = NEW.case_id AND r.run_id <> NEW.run_id
               AND r.status IN ('in_progress','awaiting_approval','manual_review','completed'))
BEGIN SELECT RAISE(ABORT, 'duplicate case reference: an active or completed run already exists'); END;

CREATE TRIGGER case_reference_claims_update_guard BEFORE UPDATE ON case_reference_claims
WHEN NEW.run_id <> OLD.run_id AND (
       EXISTS (SELECT 1 FROM workflow_runs r WHERE r.run_id = OLD.run_id
               AND r.status IN ('in_progress','awaiting_approval','manual_review','completed'))
    OR EXISTS (SELECT 1 FROM disruptions d JOIN workflow_runs r ON r.run_id = d.run_id
               WHERE d.case_id = NEW.case_id AND r.run_id <> NEW.run_id
                 AND r.status IN ('in_progress','awaiting_approval','manual_review','completed')))
BEGIN SELECT RAISE(ABORT, 'duplicate case reference: an active or completed run already exists'); END;

CREATE TRIGGER case_reference_claims_no_delete BEFORE DELETE ON case_reference_claims
BEGIN SELECT RAISE(ABORT, 'case_reference_claims rows are never deleted (they are moved on a legitimate retry)'); END;
