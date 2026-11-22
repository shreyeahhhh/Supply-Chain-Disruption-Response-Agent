"""Closed vocabularies shared by Pydantic models, graph state and the SQLite schema.

Every enum value here appears verbatim in a CHECK constraint in
``db/migrations/0001_initial_schema.sql``; ``tests/persistence/test_schema_enums.py``
keeps the two in sync.
"""

from __future__ import annotations

from enum import StrEnum


class NodeName(StrEnum):
    # The eight mandatory BRD v1.3 nodes (section 5.2), in workflow order.
    SIGNAL_INTAKE = "signal_intake"
    SUPPLIER_CONTEXT = "supplier_context"
    POLICY_RETRIEVAL = "policy_retrieval"
    SCENARIO_GENERATION = "scenario_generation"
    CONSTRAINT_VALIDATION = "constraint_validation"
    RISK_COMPARISON = "risk_comparison"
    MANAGER_APPROVAL = "manager_approval"
    REPORTING = "reporting"
    # Control paths (decision D1): not agents, no LLM.
    MANUAL_REVIEW = "manual_review"
    CONTROLLED_ERROR = "controlled_error"


BRD_NODES: tuple[NodeName, ...] = tuple(list(NodeName)[:8])
CONTROL_NODES: tuple[NodeName, ...] = (NodeName.MANUAL_REVIEW, NodeName.CONTROLLED_ERROR)


class WorkflowStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    AWAITING_APPROVAL = "awaiting_approval"
    MANUAL_REVIEW = "manual_review"
    COMPLETED = "completed"
    CLOSED = "closed"
    ESCALATED = "escalated"
    FAILED = "failed"


TERMINAL_STATUSES = frozenset(
    {WorkflowStatus.COMPLETED, WorkflowStatus.CLOSED, WorkflowStatus.ESCALATED, WorkflowStatus.FAILED}
)

# Mirrors trigger workflow_runs_status_transition in the migration.
ALLOWED_STATUS_TRANSITIONS: dict[WorkflowStatus, frozenset[WorkflowStatus]] = {
    WorkflowStatus.IN_PROGRESS: frozenset(
        {WorkflowStatus.AWAITING_APPROVAL, WorkflowStatus.MANUAL_REVIEW, WorkflowStatus.COMPLETED, WorkflowStatus.FAILED}
    ),
    WorkflowStatus.AWAITING_APPROVAL: frozenset(
        {WorkflowStatus.IN_PROGRESS, WorkflowStatus.MANUAL_REVIEW, WorkflowStatus.FAILED}
    ),
    WorkflowStatus.MANUAL_REVIEW: frozenset(
        {WorkflowStatus.IN_PROGRESS, WorkflowStatus.CLOSED, WorkflowStatus.ESCALATED, WorkflowStatus.FAILED}
    ),
    WorkflowStatus.COMPLETED: frozenset(),
    WorkflowStatus.CLOSED: frozenset(),
    WorkflowStatus.ESCALATED: frozenset(),
    WorkflowStatus.FAILED: frozenset(),
}


class NodeEventStatus(StrEnum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class Role(StrEnum):
    BUSINESS_USER = "business_user"
    SUPPLY_CHAIN_MANAGER = "supply_chain_manager"
    DOMAIN_EXPERT = "domain_expert"
    ADMINISTRATOR = "administrator"
    COMPLIANCE_REVIEWER = "compliance_reviewer"


class AllowlistStatus(StrEnum):
    APPROVED = "approved"
    NOT_APPROVED = "not_approved"
    SUSPENDED = "suspended"


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TransportMode(StrEnum):
    AIR = "air"
    SEA = "sea"
    ROAD = "road"
    RAIL = "rail"


class DocType(StrEnum):
    CONTRACT = "contract"
    SOP = "sop"
    SUPPLIER_POLICY = "supplier_policy"


class DocApprovalStatus(StrEnum):
    APPROVED = "approved"
    DRAFT = "draft"
    RETIRED = "retired"


class EvidenceTag(StrEnum):
    ALTERNATE_SUPPLIER_SOURCING = "alternate_supplier_sourcing"
    EXPEDITED_AIR_FREIGHT = "expedited_air_freight"
    STANDARD_FREIGHT = "standard_freight"
    USE_ON_HAND_INVENTORY = "use_on_hand_inventory"
    SUPPLIER_ALLOWLIST_POLICY = "supplier_allowlist_policy"
    SPEND_APPROVAL_POLICY = "spend_approval_policy"


ACTION_TAGS = frozenset(
    {
        EvidenceTag.ALTERNATE_SUPPLIER_SOURCING,
        EvidenceTag.EXPEDITED_AIR_FREIGHT,
        EvidenceTag.STANDARD_FREIGHT,
        EvidenceTag.USE_ON_HAND_INVENTORY,
    }
)
BACKGROUND_TAGS = frozenset({EvidenceTag.SUPPLIER_ALLOWLIST_POLICY, EvidenceTag.SPEND_APPROVAL_POLICY})

# Plan section 9.1: which document types may carry each tag (mirrored by trigger).
TAG_ALLOWED_DOC_TYPES: dict[EvidenceTag, frozenset[DocType]] = {
    EvidenceTag.ALTERNATE_SUPPLIER_SOURCING: frozenset({DocType.CONTRACT, DocType.SUPPLIER_POLICY}),
    EvidenceTag.EXPEDITED_AIR_FREIGHT: frozenset({DocType.SOP}),
    EvidenceTag.STANDARD_FREIGHT: frozenset({DocType.SOP}),
    EvidenceTag.USE_ON_HAND_INVENTORY: frozenset({DocType.SOP}),
    EvidenceTag.SUPPLIER_ALLOWLIST_POLICY: frozenset({DocType.SUPPLIER_POLICY}),
    EvidenceTag.SPEND_APPROVAL_POLICY: frozenset({DocType.SUPPLIER_POLICY}),
}

# Sentinel used in evidence_checks.required_tag for narrative claims (membership check only).
MEMBERSHIP_ONLY = "membership_only"


class ChunkEvidenceStatus(StrEnum):
    """Status of one retrieved chunk (plan section 9.2 step 3)."""

    USABLE = "usable"
    STALE_REVIEW_EXPIRED = "stale_review_expired"
    SUPERSEDED = "superseded"
    BELOW_THRESHOLD = "below_threshold"


class EvidenceAssessmentStatus(StrEnum):
    """Status of one retrieval query (plan section 9.2 steps 1, 4, 5)."""

    EVIDENCED = "evidenced"
    NOT_EVIDENCED = "not_evidenced"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    STALE_SOURCE = "stale_source"
    INDEX_OUTDATED = "index_outdated"
    RETRIEVAL_ERROR = "retrieval_error"


class CheckName(StrEnum):
    """The four mandatory deterministic checks (BRD section 5.1)."""

    STOCK = "stock"
    LEAD_TIME = "lead_time"
    SPEND_LIMIT = "spend_limit"
    SUPPLIER_ALLOWLIST = "supplier_allowlist"


class ScenarioValidationStatus(StrEnum):
    PENDING = "pending"
    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"


class DecisionKind(StrEnum):
    APPROVAL = "approval"
    MANUAL_REVIEW = "manual_review"


class ApprovalDecision(StrEnum):
    """Manager Approval node outcomes (BRD section 5.2)."""

    APPROVE = "approve"
    REJECT = "reject"
    REQUEST_CHANGES = "request_changes"


class ManualReviewAction(StrEnum):
    """Manual review outcomes: BRD 'retry or close', plus escalate (plan A4)."""

    RETRY_RETRIEVAL = "retry_retrieval"
    REGENERATE = "regenerate"
    CLOSE = "close"
    ESCALATE = "escalate"


class ManualReviewStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class ManualReviewReason(StrEnum):
    NOT_EVIDENCED = "not_evidenced"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    STALE_SOURCE = "stale_source"
    INDEX_OUTDATED = "index_outdated"
    RETRIEVAL_ERROR = "retrieval_error"
    MODEL_OUTPUT_INVALID = "model_output_invalid"
    PROVIDER_ERROR = "provider_error"
    RATE_LIMITED = "rate_limited"
    CONTEXT_BUDGET_EXCEEDED = "context_budget_exceeded"
    INSUFFICIENT_FEASIBLE_SCENARIOS = "insufficient_feasible_scenarios"
    MANAGER_REJECTED = "manager_rejected"
    REQUEST_CHANGES_BUDGET_EXHAUSTED = "request_changes_budget_exhausted"


EVIDENCE_REVIEW_REASONS = frozenset(
    {
        ManualReviewReason.NOT_EVIDENCED,
        ManualReviewReason.INSUFFICIENT_EVIDENCE,
        ManualReviewReason.STALE_SOURCE,
        ManualReviewReason.INDEX_OUTDATED,
        ManualReviewReason.RETRIEVAL_ERROR,
    }
)


class BudgetGrant(StrEnum):
    INITIAL = "initial"
    MANUAL_REVIEW_RETRY = "manual_review_retry"


class GenerationTrigger(StrEnum):
    INITIAL = "initial"
    AUTO_RETRY_INSUFFICIENT_FEASIBLE = "auto_retry_insufficient_feasible"
    MANAGER_REQUEST_CHANGES = "manager_request_changes"
    MANUAL_REVIEW_REGENERATE = "manual_review_regenerate"
    MANUAL_REVIEW_RETRY_RETRIEVAL = "manual_review_retry_retrieval"


class GenerationOutcome(StrEnum):
    SCENARIOS_GENERATED = "scenarios_generated"
    MODEL_OUTPUT_INVALID = "model_output_invalid"
    PROVIDER_ERROR = "provider_error"
    RATE_LIMITED = "rate_limited"
    CONTEXT_BUDGET_EXCEEDED = "context_budget_exceeded"


def sql_in(enum_cls) -> str:
    """Render an enum as a SQL IN-list body, e.g. "'a','b'" (used by schema tests)."""
    return ",".join(f"'{member.value}'" for member in enum_cls)
