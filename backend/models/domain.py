"""Pydantic v2 models for the BRD v1.3 core data entities (section 9) and audit records.

Each model mirrors one table in ``db/migrations/0001_initial_schema.sql``. Invariants
are enforced twice: here (fail fast in Python) and in the database (CHECK constraints
and triggers), so neither layer relies on the other.
Money is integer cents; dates are ``date``; timestamps are timezone-aware ``datetime``.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from enum import Enum
from functools import lru_cache
from typing import Annotated, Any, get_args, get_origin

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from models.enums import (
    MEMBERSHIP_ONLY,
    TAG_ALLOWED_DOC_TYPES,
    AllowlistStatus,
    ApprovalDecision,
    BudgetGrant,
    CheckName,
    ChunkEvidenceStatus,
    DecisionKind,
    DocApprovalStatus,
    DocType,
    EvidenceAssessmentStatus,
    EvidenceTag,
    GenerationOutcome,
    GenerationTrigger,
    ManualReviewAction,
    ManualReviewReason,
    ManualReviewStatus,
    NodeEventStatus,
    NodeName,
    Role,
    ScenarioValidationStatus,
    Severity,
    TransportMode,
    WorkflowStatus,
)

EntityId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
RunId = Annotated[
    str, StringConstraints(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
]
Rationale = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)]
Cents = Annotated[int, Field(ge=0, strict=True)]
PositiveInt = Annotated[int, Field(gt=0, strict=True)]
NonNegInt = Annotated[int, Field(ge=0, strict=True)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=False)


def to_db_row(model: BaseModel, *, exclude: tuple[str, ...] = (), extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Convert a model to SQLite-ready values.

    Containers become canonical JSON text in a column named ``<field>_json``; bools become
    0/1; enums their value; dates/datetimes ISO-8601 text. ``exclude`` drops fields that are
    not columns of the target table; ``extra`` adds columns (e.g. a parent key).
    """
    row: dict[str, Any] = {}
    json_fields = _container_fields(type(model))
    for name, value in model:
        if name in exclude:
            continue
        if name in json_fields:
            row[f"{name}_json"] = None if value is None else json.dumps(
                _plain(value), sort_keys=True, separators=(",", ":")
            )
        elif isinstance(value, bool):
            row[name] = int(value)
        elif isinstance(value, Enum):
            row[name] = value.value
        elif isinstance(value, (datetime, date)):
            row[name] = value.isoformat()
        else:
            row[name] = value
    if extra:
        row.update(extra)
    return row


def from_db_row(model_cls: type[BaseModel], row: dict[str, Any], *, extra: dict[str, Any] | None = None):
    """Inverse of ``to_db_row``: ``<field>_json`` columns are decoded back into ``<field>``."""
    data: dict[str, Any] = {}
    for key, value in dict(row).items():
        if key.endswith("_json"):
            data[key[:-5]] = None if value is None else json.loads(value)
        else:
            data[key] = value
    if extra:
        data.update(extra)
    fields = set(model_cls.model_fields)
    return model_cls.model_validate({k: v for k, v in data.items() if k in fields})


def _is_container(annotation: Any) -> bool:
    origin = get_origin(annotation)
    if origin in (list, tuple, dict):
        return True
    if annotation in (list, tuple, dict):
        return True
    return any(_is_container(arg) for arg in get_args(annotation)) if origin is not None else False


@lru_cache(maxsize=None)
def _container_fields(model_cls: type[BaseModel]) -> frozenset[str]:
    """Fields whose declared type is (optionally) a list/tuple/dict: stored as ``<field>_json``."""
    return frozenset(name for name, info in model_cls.model_fields.items() if _is_container(info.annotation))


def _plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, BaseModel):
        return _plain(value.model_dump())
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


# ===== Reference data (BRD section 9) =========================================
class User(_Model):
    user_id: EntityId
    display_name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    role: Role
    active: bool = True


class Supplier(_Model):
    supplier_id: EntityId
    name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    allowlist_status: AllowlistStatus
    lead_time_days: NonNegInt
    capacity_units: NonNegInt  # zero is a valid state (plan A18)
    unit_price_cents: Cents
    risk_rating: Annotated[int, Field(ge=1, le=5, strict=True)]
    contract_ref: EntityId | None = None


class InventoryItem(_Model):
    item_id: EntityId
    description: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    stock_on_hand: NonNegInt
    reorder_level: NonNegInt
    demand_units: NonNegInt

    @property
    def available_on_hand(self) -> int:
        """Plan A11: H = max(stock_on_hand - reorder_level, 0)."""
        return max(self.stock_on_hand - self.reorder_level, 0)


class LogisticsOption(_Model):
    option_id: EntityId
    route: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    mode: TransportMode
    cost_cents: Cents  # flat per shipment leg (plan A13)
    transit_days: NonNegInt
    risk_rating: Annotated[int, Field(ge=1, le=5, strict=True)]


class Disruption(_Model):
    run_id: RunId
    case_id: EntityId
    disruption_type: Annotated[str, StringConstraints(min_length=3, max_length=80)]
    affected_supplier_id: EntityId
    affected_item_id: EntityId
    affected_supplier_remaining_capacity: NonNegInt = 0
    severity: Severity
    signal_date: date
    required_by_date: date
    required_demand_units: PositiveInt
    approved_spend_limit_cents: PositiveInt
    description: Annotated[str, StringConstraints(max_length=1000)] | None = None
    source_filename: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    source_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    received_at: AwareDatetime

    @model_validator(mode="after")
    def _dates(self):
        if self.required_by_date < self.signal_date:
            raise ValueError("required_by_date must not be earlier than signal_date")
        return self


# ===== Knowledge =================================================================
class PolicySource(_Model):
    doc_id: EntityId
    version: PositiveInt
    name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    doc_type: DocType
    approval_status: DocApprovalStatus
    approved_by: EntityId | None = None
    effective_date: date
    review_due_date: date
    file_name: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    page_count: PositiveInt | None = None
    registered_at: AwareDatetime

    @model_validator(mode="after")
    def _checks(self):
        if self.review_due_date < self.effective_date:
            raise ValueError("review_due_date must not precede effective_date")
        if self.approval_status == DocApprovalStatus.APPROVED and not self.approved_by:
            raise ValueError("approved documents must record approved_by")
        return self


class PolicySection(_Model):
    doc_id: EntityId
    version: PositiveInt
    section_id: EntityId
    heading: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    page_start: PositiveInt
    page_end: PositiveInt

    @model_validator(mode="after")
    def _pages(self):
        if self.page_end < self.page_start:
            raise ValueError("page_end must be >= page_start")
        return self


class SectionTag(_Model):
    """A claim tag granted to a section by the Domain-Expert-approved manifest (plan section 9.1)."""

    doc_id: EntityId
    version: PositiveInt
    section_id: EntityId
    doc_type: DocType  # of the owning document; validated against TAG_ALLOWED_DOC_TYPES
    tag: EvidenceTag
    scope_supplier_ids: tuple[EntityId, ...] | None = None
    scope_modes: tuple[TransportMode, ...] | None = None

    @model_validator(mode="after")
    def _tag_rules(self):
        if self.doc_type not in TAG_ALLOWED_DOC_TYPES[self.tag]:
            raise ValueError(f"tag {self.tag.value} is not allowed on {self.doc_type.value} documents")
        if self.tag == EvidenceTag.EXPEDITED_AIR_FREIGHT and set(self.scope_modes or ()) != {TransportMode.AIR}:
            raise ValueError("expedited_air_freight requires scope_modes == ['air']")
        if self.tag == EvidenceTag.STANDARD_FREIGHT:
            modes = set(self.scope_modes or ())
            if not modes or TransportMode.AIR in modes:
                raise ValueError("standard_freight requires non-empty, non-air scope_modes")
        if self.tag not in {EvidenceTag.EXPEDITED_AIR_FREIGHT, EvidenceTag.STANDARD_FREIGHT} and self.scope_modes:
            raise ValueError("scope_modes only applies to freight tags")
        if self.scope_supplier_ids is not None and self.tag != EvidenceTag.ALTERNATE_SUPPLIER_SOURCING:
            raise ValueError("scope_supplier_ids only applies to alternate_supplier_sourcing")
        if self.scope_supplier_ids is not None and len(self.scope_supplier_ids) == 0:
            raise ValueError("scope_supplier_ids must be null (any supplier) or non-empty")
        return self


class IndexBuild(_Model):
    index_build_id: EntityId
    embedding_model: str
    embedding_dim: PositiveInt
    normalized: bool
    distance: str
    chunk_size: Annotated[int, Field(ge=500, le=800, strict=True)]
    chunk_overlap: Annotated[int, Field(ge=50, le=100, strict=True)]
    source_versions: tuple[dict[str, Any], ...]
    manifest_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    index_file_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    built_at: AwareDatetime
    is_active: bool


class DocumentChunk(_Model):
    chunk_id: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    index_build_id: EntityId
    doc_id: EntityId
    version: PositiveInt
    section_id: EntityId
    page: PositiveInt
    chunk_index: NonNegInt
    char_start: NonNegInt
    char_end: PositiveInt
    text: Annotated[str, StringConstraints(min_length=1)]
    vector_row: NonNegInt

    @model_validator(mode="after")
    def _span(self):
        if self.char_end <= self.char_start:
            raise ValueError("char_end must be greater than char_start")
        return self


# ===== Workflow and audit =========================================================
class WorkflowRun(_Model):
    run_id: RunId
    submitted_by: EntityId
    status: WorkflowStatus = WorkflowStatus.IN_PROGRESS
    current_node: NodeName | None = None
    budget_seq: PositiveInt = 1
    attempt_in_budget: NonNegInt = 0
    total_generation_attempts: NonNegInt = 0
    manual_review_retries_used: NonNegInt = 0
    max_scenario_attempts: Annotated[int, Field(ge=1, le=5, strict=True)]
    max_manual_review_retries: Annotated[int, Field(ge=0, le=5, strict=True)]
    llm_provider: str = "groq"
    llm_model: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    llm_reasoning_effort: str | None = None
    embedding_model: str
    index_build_id: EntityId | None = None
    config: dict[str, Any]
    created_at: AwareDatetime
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def _limits(self):
        if self.llm_provider != "groq":
            raise ValueError("llm_provider must be 'groq'")
        if self.attempt_in_budget > self.max_scenario_attempts:
            raise ValueError("attempt_in_budget exceeds max_scenario_attempts")
        if self.manual_review_retries_used > self.max_manual_review_retries:
            raise ValueError("manual_review_retries_used exceeds max_manual_review_retries")
        if self.total_generation_attempts > self.max_scenario_attempts * (1 + self.max_manual_review_retries):
            raise ValueError("total_generation_attempts exceeds the hard bound")
        if any("key" in k.lower() and "configured" not in k.lower() for k in self.config):
            raise ValueError("config must not contain secrets")
        return self


class NodeEvent(_Model):
    run_id: RunId
    step: NonNegInt
    node: NodeName
    status: NodeEventStatus
    route: str | None = None
    detail: dict[str, Any] | None = None
    started_at: AwareDatetime
    finished_at: AwareDatetime | None = None


class RunError(_Model):
    run_id: RunId
    step: NonNegInt
    node: NodeName
    error_code: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    message: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    created_at: AwareDatetime


class RetrievedEvidence(_Model):
    """One retrieved chunk for one query (BRD section 9: chunk, score, source, version, citation)."""

    run_id: RunId
    retrieval_round: PositiveInt
    query_id: EntityId
    query_text: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    doc_type: DocType
    tag: EvidenceTag | None  # None for doc-type coverage queries
    rank: Annotated[int, Field(ge=1, le=3, strict=True)]  # top-3 (BRD section 5)
    chunk_id: str
    score: float
    doc_id: EntityId
    doc_name: str
    version: PositiveInt
    approval_status: DocApprovalStatus
    page: PositiveInt
    section_id: EntityId
    evidence_status: ChunkEvidenceStatus
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _approved_only(self):
        if self.approval_status != DocApprovalStatus.APPROVED:
            raise ValueError("only approved evidence may be retrieved")
        return self


class EvidenceAssessment(_Model):
    run_id: RunId
    retrieval_round: PositiveInt
    query_id: EntityId
    doc_type: DocType
    tag: EvidenceTag | None
    status: EvidenceAssessmentStatus
    detail: str | None = None
    assessed_at: AwareDatetime


class GenerationBudget(_Model):
    run_id: RunId
    budget_seq: PositiveInt
    max_attempts: Annotated[int, Field(ge=1, le=5, strict=True)]
    granted_by: BudgetGrant
    granted_by_decision_seq: PositiveInt | None = None
    granted_at: AwareDatetime

    @model_validator(mode="after")
    def _grant(self):
        if (self.granted_by == BudgetGrant.INITIAL) != (self.budget_seq == 1):
            raise ValueError("only budget 1 is the initial budget")
        if (self.granted_by == BudgetGrant.MANUAL_REVIEW_RETRY) != (self.granted_by_decision_seq is not None):
            raise ValueError("a manual-review budget must reference its decision")
        return self


class GenerationAttempt(_Model):
    run_id: RunId
    budget_seq: PositiveInt
    attempt_in_budget: PositiveInt
    trigger: GenerationTrigger
    trigger_decision_seq: PositiveInt | None = None
    feedback: tuple[dict[str, Any], ...] = ()
    outcome: GenerationOutcome | None = None
    llm_latency_ms: NonNegInt | None = None
    prompt_tokens: NonNegInt | None = None
    completion_tokens: NonNegInt | None = None
    rate_limit_429_count: NonNegInt = 0
    rate_limit_wait_ms: NonNegInt = 0
    rate_limit_headers: dict[str, str] | None = None
    evidence_chunk_count: NonNegInt | None = None
    started_at: AwareDatetime

    @model_validator(mode="after")
    def _trigger(self):
        needs_decision = {GenerationTrigger.MANAGER_REQUEST_CHANGES, GenerationTrigger.MANUAL_REVIEW_REGENERATE,
                          GenerationTrigger.MANUAL_REVIEW_RETRY_RETRIEVAL}
        if (self.trigger in needs_decision) != (self.trigger_decision_seq is not None):
            raise ValueError("human-triggered attempts must reference the decision; automatic ones must not")
        if self.rate_limit_headers and any(k.lower() in {"authorization", "x-api-key"} for k in self.rate_limit_headers):
            raise ValueError("auth headers must never be stored")
        return self


class ScenarioAction(_Model):
    action_idx: NonNegInt
    supplier_id: EntityId
    item_id: EntityId
    quantity: PositiveInt
    logistics_option_id: EntityId
    delivery_date: date | None = None  # Python-computed
    line_purchase_cost_cents: Cents | None = None  # Python-computed
    required_tags: tuple[EvidenceTag, ...] = ()
    evidence_refs: tuple[str, ...] = ()


class ConstraintResult(_Model):
    """BRD section 9: outcome of one deterministic check for one scenario."""

    scenario_id: str
    check_name: CheckName
    passed: bool
    observed: str
    threshold: str
    violation: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)
    evaluated_at: AwareDatetime

    @model_validator(mode="after")
    def _violation(self):
        if not self.passed and not self.violation:
            raise ValueError("a failed check must record its violation")
        if self.passed and self.violation:
            raise ValueError("a passed check must not record a violation")
        return self


class EvidenceCheck(_Model):
    scenario_id: str
    claim_ref: Annotated[str, StringConstraints(pattern=r"^(action:\d+|on_hand|assumption:\d+|trade_off:\d+)$")]
    required_tag: EvidenceTag | str = MEMBERSHIP_ONLY
    passed: bool
    supporting_chunk_ids: tuple[str, ...] = ()
    failure_reason: str | None = None

    @model_validator(mode="after")
    def _rules(self):
        if isinstance(self.required_tag, str) and self.required_tag != MEMBERSHIP_ONLY:
            EvidenceTag(self.required_tag)  # raises for unknown tags
        if not self.passed and not self.failure_reason:
            raise ValueError("a failed evidence check must record its reason")
        if self.passed and not self.supporting_chunk_ids and self.required_tag != MEMBERSHIP_ONLY:
            raise ValueError("a passed tag check must cite supporting chunks")
        return self


def derive_validation_status(
    results: list[ConstraintResult] | tuple[ConstraintResult, ...], evidence_supported: bool
) -> ScenarioValidationStatus:
    """BRD 5.1: feasible only if ALL four checks pass AND the scenario is evidence-supported."""
    names = {r.check_name for r in results}
    if names != set(CheckName) or len(results) != len(CheckName):
        raise ValueError("exactly one result per mandatory check is required")
    if all(r.passed for r in results) and evidence_supported:
        return ScenarioValidationStatus.FEASIBLE
    return ScenarioValidationStatus.INFEASIBLE


class ResponseScenario(_Model):
    """BRD section 9 ResponseScenario. Feasibility lives here; selection does NOT (see ScenarioSelection)."""

    scenario_id: str
    run_id: RunId
    budget_seq: PositiveInt
    attempt_in_budget: PositiveInt
    idx: NonNegInt
    title: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    use_on_hand_units: NonNegInt
    actions: tuple[ScenarioAction, ...]
    total_cost_cents: Cents | None = None
    purchase_cost_cents: Cents | None = None
    logistics_cost_cents: Cents | None = None
    lead_time_days: NonNegInt | None = None
    latest_delivery_date: date | None = None
    risk_score: Annotated[float, Field(ge=1.0, le=5.0)] | None = None
    cost_breakdown: dict[str, Any] = Field(default_factory=dict)
    assumptions: tuple[dict[str, Any], ...] = ()
    trade_offs: tuple[dict[str, Any], ...] = ()
    risk_narrative: str | None = None  # LLM text, display only
    evidence_supported: bool | None = None
    validation_status: ScenarioValidationStatus = ScenarioValidationStatus.PENDING
    created_at: AwareDatetime
    validated_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _consistency(self):
        from models.ids import scenario_id as make_id

        if self.scenario_id != make_id(self.run_id, self.budget_seq, self.attempt_in_budget, self.idx):
            raise ValueError("scenario_id must be the stable id derived from run/budget/attempt/idx")
        if not self.actions and self.use_on_hand_units == 0:
            raise ValueError("a scenario needs at least one action or on-hand use")
        if [a.action_idx for a in self.actions] != list(range(len(self.actions))):
            raise ValueError("action_idx must be 0..n-1 in order")
        if self.validation_status == ScenarioValidationStatus.PENDING:
            if self.evidence_supported is not None or self.validated_at is not None:
                raise ValueError("pending scenarios carry no validation outcome")
        else:
            if self.evidence_supported is None or self.validated_at is None:
                raise ValueError("validated scenarios must record evidence_supported and validated_at")
            if self.validation_status == ScenarioValidationStatus.FEASIBLE and not self.evidence_supported:
                raise ValueError("a feasible scenario must be evidence-supported")
        return self


class Comparison(_Model):
    run_id: RunId
    budget_seq: PositiveInt
    attempt_in_budget: PositiveInt
    ranking: tuple[dict[str, Any], ...]  # [{scenario_id, rank, score, ...}] over FEASIBLE scenarios only
    rationale: tuple[dict[str, Any], ...]
    weights: dict[str, float]
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _ranking(self):
        if len(self.ranking) < 2:
            raise ValueError("a comparison needs at least two feasible scenarios")
        if any("selected" in entry for entry in self.ranking):
            raise ValueError("comparison must not select a scenario")
        ranks = [entry.get("rank") for entry in self.ranking]
        if ranks != list(range(1, len(self.ranking) + 1)):
            raise ValueError("ranks must be 1..n in order")
        return self


class ManualReviewCase(_Model):
    run_id: RunId
    review_seq: PositiveInt
    reason_code: ManualReviewReason
    status: ManualReviewStatus = ManualReviewStatus.OPEN
    detail: dict[str, Any] | None = None
    allowed_actions: tuple[ManualReviewAction, ...]
    knowledge_fingerprint_at_open: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    opened_at: AwareDatetime
    outcome_decision_seq: PositiveInt | None = None
    resolved_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _status(self):
        resolved = self.status == ManualReviewStatus.RESOLVED
        if resolved != (self.outcome_decision_seq is not None) or resolved != (self.resolved_at is not None):
            raise ValueError("resolved cases need an outcome decision and time; open cases have neither")
        if not {ManualReviewAction.CLOSE, ManualReviewAction.ESCALATE} <= set(self.allowed_actions):
            raise ValueError("close and escalate are always allowed")
        return self


class ManagerDecision(_Model):
    """BRD section 9 ManagerDecision: approval decisions AND manual-review outcomes.

    Approver identity (``actor_id``), rationale and timestamp are mandatory.
    """

    run_id: RunId
    decision_seq: PositiveInt
    kind: DecisionKind
    decision: ApprovalDecision | ManualReviewAction
    scenario_id: str | None = None
    budget_seq: PositiveInt | None = None
    attempt_in_budget: PositiveInt | None = None
    review_seq: PositiveInt | None = None
    rationale: Rationale
    actor_id: EntityId
    interrupt_id: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    grants_new_budget: bool = False
    decided_at: AwareDatetime

    @model_validator(mode="after")
    def _pairing(self):
        if self.kind == DecisionKind.APPROVAL:
            if not isinstance(self.decision, ApprovalDecision):
                raise ValueError("approval decisions must be approve, reject or request_changes")
            if self.budget_seq is None or self.attempt_in_budget is None or self.review_seq is not None:
                raise ValueError("approval decisions reference budget/attempt, not a review case")
            if self.decision == ApprovalDecision.APPROVE and not self.scenario_id:
                raise ValueError("approve requires scenario_id")
            if self.grants_new_budget:
                raise ValueError("approval decisions never grant a new budget")
        else:
            if not isinstance(self.decision, ManualReviewAction):
                raise ValueError("manual-review decisions must be retry_retrieval, regenerate, close or escalate")
            if self.review_seq is None or self.scenario_id is not None:
                raise ValueError("manual-review decisions reference a review case and no scenario")
            grants = self.decision in {ManualReviewAction.RETRY_RETRIEVAL, ManualReviewAction.REGENERATE}
            if self.grants_new_budget != grants:
                raise ValueError("exactly retry_retrieval and regenerate grant a new budget")
        return self


class ReviewConsultation(_Model):
    """Domain Expert consultation during manual review (BRD §4/§6). Advisory only:
    the Supply-Chain Manager (``recorded_by``) remains the decision-maker."""

    run_id: RunId
    review_seq: PositiveInt
    consulted_user_id: EntityId
    recorded_by: EntityId
    notes: Rationale
    consulted_at: AwareDatetime


class ScenarioSelection(_Model):
    """The selected plan. Exists only after an approve decision; separate from feasibility and ranking."""

    run_id: RunId
    scenario_id: str
    approval_decision_seq: PositiveInt
    selected_at: AwareDatetime


class Report(_Model):
    run_id: RunId
    selected_scenario_id: str
    approval_decision_seq: PositiveInt
    report: dict[str, Any]
    created_at: AwareDatetime
