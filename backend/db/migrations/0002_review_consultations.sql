-- =============================================================================
-- 0002_review_consultations.sql — additive (no existing table changed)
--
-- * Decision 4 (T3 brief): Supply-Chain Managers remain the formal manual-review
--   decision-makers; Domain Expert consultation is recorded where applicable
--   (BRD §4, §6: "consults the Domain Expert for missing or stale evidence").
-- * Decision 2: one submitted disruption (case_id) can have many workflow runs;
--   index supports listing runs per case. Each run keeps its own run_id and history.
-- =============================================================================

CREATE INDEX idx_disruptions_case ON disruptions (case_id);

CREATE TABLE review_consultations (
  run_id            TEXT NOT NULL,
  review_seq        INTEGER NOT NULL,
  consulted_user_id TEXT NOT NULL REFERENCES users (user_id),    -- the Domain Expert consulted
  recorded_by       TEXT NOT NULL REFERENCES users (user_id),    -- the Supply-Chain Manager recording it
  notes             TEXT NOT NULL CHECK (length(trim(notes)) >= 10),
  consulted_at      TEXT NOT NULL,
  PRIMARY KEY (run_id, review_seq, consulted_user_id),
  FOREIGN KEY (run_id, review_seq) REFERENCES manual_review_cases (run_id, review_seq)
) STRICT;

CREATE TRIGGER review_consultations_rules BEFORE INSERT ON review_consultations
WHEN NOT EXISTS (SELECT 1 FROM review_consultations c WHERE c.run_id = NEW.run_id
                 AND c.review_seq = NEW.review_seq AND c.consulted_user_id = NEW.consulted_user_id)
BEGIN
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = NEW.consulted_user_id
                     AND u.role = 'domain_expert' AND u.active = 1)
      THEN RAISE(ABORT, 'consultations must name an active domain expert')
    WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = NEW.recorded_by
                     AND u.role = 'supply_chain_manager' AND u.active = 1)
      THEN RAISE(ABORT, 'consultations are recorded by an active supply-chain manager')
    WHEN NOT EXISTS (SELECT 1 FROM manual_review_cases m WHERE m.run_id = NEW.run_id
                     AND m.review_seq = NEW.review_seq AND m.status = 'open')
      THEN RAISE(ABORT, 'consultations can only be added to an open review case')
  END;
END;

CREATE TRIGGER review_consultations_immutable_u BEFORE UPDATE ON review_consultations
BEGIN SELECT RAISE(ABORT, 'review_consultations are immutable'); END;
CREATE TRIGGER review_consultations_immutable_d BEFORE DELETE ON review_consultations
BEGIN SELECT RAISE(ABORT, 'review_consultations are immutable'); END;
