-- =============================================================================
-- 0005_governance.sql — additive (no existing row changed)
--
-- BRD §4 stakeholder duties in the app (docs/design/admin_and_expert.md):
-- * knowledge_approvals: the Domain Expert approves, rejects or retires document
--   versions. Each environment records its own decisions; ingestion and retrieval
--   apply them on top of the approved knowledge pack (the pack files are never
--   edited by the app).
-- * admin_events: every user change by an Administrator, with before/after and reason.
-- * runtime_settings: versioned approved model and workflow settings.
-- All three are append-only. Users are never deleted.
-- =============================================================================

CREATE TABLE knowledge_approvals (
  decision_seq   INTEGER PRIMARY KEY,
  doc_id         TEXT NOT NULL,
  version        INTEGER NOT NULL CHECK (version >= 1),
  decision       TEXT NOT NULL CHECK (decision IN ('approve', 'reject', 'retire')),
  actor_id       TEXT NOT NULL REFERENCES users (user_id),
  reason         TEXT NOT NULL CHECK (length(trim(reason)) >= 10),
  approval_date  TEXT CHECK (approval_date IS NULL OR date(approval_date) IS approval_date),
  effective_date TEXT CHECK (effective_date IS NULL OR date(effective_date) IS effective_date),
  pdf_sha256     TEXT CHECK (pdf_sha256 IS NULL OR length(pdf_sha256) = 64),
  index_build_id TEXT,
  decided_at     TEXT NOT NULL,
  CHECK (decision <> 'approve' OR (approval_date IS NOT NULL AND effective_date IS NOT NULL AND pdf_sha256 IS NOT NULL))
) STRICT;

CREATE INDEX idx_knowledge_approvals_doc ON knowledge_approvals (doc_id, version);

CREATE TRIGGER knowledge_approvals_rules BEFORE INSERT ON knowledge_approvals
BEGIN
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = NEW.actor_id AND u.role = 'domain_expert' AND u.active = 1)
      THEN RAISE(ABORT, 'knowledge decisions are made by an active domain expert')
    WHEN NEW.decision IN ('approve', 'reject') AND EXISTS (
           SELECT 1 FROM knowledge_approvals k WHERE k.doc_id = NEW.doc_id AND k.version = NEW.version
             AND k.decision IN ('approve', 'reject'))
      THEN RAISE(ABORT, 'this document version already has an approval decision')
    WHEN NEW.decision = 'retire' AND EXISTS (
           SELECT 1 FROM knowledge_approvals k WHERE k.doc_id = NEW.doc_id AND k.version = NEW.version
             AND k.decision = 'retire')
      THEN RAISE(ABORT, 'this document version is already retired')
  END;
END;

CREATE TRIGGER knowledge_approvals_immutable_u BEFORE UPDATE ON knowledge_approvals
BEGIN SELECT RAISE(ABORT, 'knowledge_approvals are immutable'); END;
CREATE TRIGGER knowledge_approvals_immutable_d BEFORE DELETE ON knowledge_approvals
BEGIN SELECT RAISE(ABORT, 'knowledge_approvals are immutable'); END;

CREATE TABLE admin_events (
  event_seq   INTEGER PRIMARY KEY,
  actor_id    TEXT NOT NULL REFERENCES users (user_id),
  action      TEXT NOT NULL CHECK (action IN ('user_created', 'user_updated', 'settings_changed')),
  target      TEXT NOT NULL,
  before_json TEXT CHECK (before_json IS NULL OR json_valid(before_json)),
  after_json  TEXT NOT NULL CHECK (json_valid(after_json)),
  reason      TEXT NOT NULL CHECK (length(trim(reason)) >= 10),
  created_at  TEXT NOT NULL
) STRICT;

CREATE TRIGGER admin_events_rules BEFORE INSERT ON admin_events
WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = NEW.actor_id AND u.role = 'administrator' AND u.active = 1)
BEGIN SELECT RAISE(ABORT, 'administration changes are made by an active administrator'); END;
CREATE TRIGGER admin_events_immutable_u BEFORE UPDATE ON admin_events
BEGIN SELECT RAISE(ABORT, 'admin_events are immutable'); END;
CREATE TRIGGER admin_events_immutable_d BEFORE DELETE ON admin_events
BEGIN SELECT RAISE(ABORT, 'admin_events are immutable'); END;

CREATE TABLE runtime_settings (
  version     INTEGER PRIMARY KEY CHECK (version >= 1),
  values_json TEXT NOT NULL CHECK (json_valid(values_json)),
  changed_by  TEXT NOT NULL REFERENCES users (user_id),
  reason      TEXT NOT NULL CHECK (length(trim(reason)) >= 10),
  created_at  TEXT NOT NULL
) STRICT;

CREATE TRIGGER runtime_settings_rules BEFORE INSERT ON runtime_settings
BEGIN
  SELECT CASE
    WHEN NOT EXISTS (SELECT 1 FROM users u WHERE u.user_id = NEW.changed_by AND u.role = 'administrator' AND u.active = 1)
      THEN RAISE(ABORT, 'settings are changed by an active administrator')
    WHEN NEW.version <> (SELECT COALESCE(MAX(version), 0) + 1 FROM runtime_settings)
      THEN RAISE(ABORT, 'settings versions are consecutive')
  END;
END;
CREATE TRIGGER runtime_settings_immutable_u BEFORE UPDATE ON runtime_settings
BEGIN SELECT RAISE(ABORT, 'runtime_settings are immutable'); END;
CREATE TRIGGER runtime_settings_immutable_d BEFORE DELETE ON runtime_settings
BEGIN SELECT RAISE(ABORT, 'runtime_settings are immutable'); END;

-- Users: never deleted; the last active administrator cannot be deactivated or demoted.
CREATE TRIGGER users_no_delete BEFORE DELETE ON users
BEGIN SELECT RAISE(ABORT, 'users are deactivated, never deleted'); END;

CREATE TRIGGER users_keep_an_administrator BEFORE UPDATE OF role, active ON users
WHEN OLD.role = 'administrator' AND OLD.active = 1 AND (NEW.active = 0 OR NEW.role <> 'administrator')
  AND (SELECT COUNT(*) FROM users WHERE role = 'administrator' AND active = 1) <= 1
BEGIN SELECT RAISE(ABORT, 'the last active administrator cannot be deactivated or change role'); END;
