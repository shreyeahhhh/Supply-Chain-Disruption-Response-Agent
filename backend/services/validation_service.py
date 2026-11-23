"""Deterministic validation of one generation attempt (BRD §5.1, §5.2 Constraint Validation).

For every proposed scenario, independently: compute figures from case data, run all four
mandatory checks, validate evidence per claim, derive feasibility (all four checks pass AND
evidence-supported), and persist scenario, actions, results and evidence checks through the
T3 repositories. The LLM never decides feasibility: it supplies only IDs, quantities and refs.

``next_step`` encodes the BRD rule for fewer than two feasible scenarios without relaxing,
overriding or manufacturing anything: regenerate while the attempt budget remains, otherwise
manual review.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum

from models.domain import ResponseScenario, ScenarioAction, derive_validation_status
from models.enums import ScenarioValidationStatus
from models.ids import scenario_id as make_scenario_id
from persistence.repositories import Repositories
from services.case_context import CaseContext
from services.comparison_service import RankInput
from services.constraint_service import CheckOutcome, run_checks
from services.evidence_validator import EvidenceIndex, EvidenceValidation, validate_evidence
from services.scenario_calculator import ProposalInput, ScenarioFigures, calculate
from services.scenario_identity import first_occurrences, proposal_identity

MIN_SCENARIOS = 2
MIN_FEASIBLE = 2
_EPOCH = datetime(2000, 1, 1, tzinfo=timezone.utc)  # placeholder timestamp; status derivation ignores it


class NextStep(StrEnum):
    RISK_COMPARISON = "risk_comparison"
    REGENERATE = "regenerate"
    MANUAL_REVIEW = "manual_review"


@dataclass(frozen=True)
class ScenarioValidation:
    scenario_id: str
    proposal: ProposalInput
    figures: ScenarioFigures
    checks: tuple[CheckOutcome, ...]
    evidence: EvidenceValidation
    status: ScenarioValidationStatus

    @property
    def feasible(self) -> bool:
        return self.status == ScenarioValidationStatus.FEASIBLE

    def rank_input(self) -> RankInput:
        return RankInput(scenario_id=self.scenario_id, title=self.proposal.title, validation_status=self.status,
                         total_cost_cents=self.figures.total_cost_cents, lead_time_days=self.figures.lead_time_days,
                         latest_delivery_date=self.figures.latest_delivery_date.isoformat()
                         if self.figures.latest_delivery_date else "",
                         risk_score=self.figures.risk_score, cited_chunk_ids=self.evidence.cited_chunk_ids)

    def feedback(self) -> dict:
        """Structured reasons for regeneration (failed checks and unsupported claims)."""
        return {
            "scenario_id": self.scenario_id,
            "failed_checks": {c.check.value: list(c.violations) for c in self.checks if not c.passed},
            "unsupported_claims": [{"claim": e.claim_ref, "tag": str(getattr(e.required_tag, "value", e.required_tag)),
                                    "reason": e.failure_reason} for e in self.evidence.checks if not e.passed],
        }


@dataclass(frozen=True)
class AttemptValidation:
    scenarios: tuple[ScenarioValidation, ...]

    @property
    def feasible_ids(self) -> list[str]:
        return [s.scenario_id for s in self.scenarios if s.feasible]

    @property
    def distinct_feasible_ids(self) -> list[str]:
        """Feasible scenarios that are distinct plans (services.scenario_identity); the first of each plan is kept.

        Routing counts these, so equivalent plans (a split quantity, reordered actions) can never make up the
        BRD minimum of two feasible scenarios. Feasibility of each scenario is unchanged.
        """
        feasible = [s for s in self.scenarios if s.feasible]
        keep, _ = first_occurrences([proposal_identity(s.proposal) for s in feasible])
        return [feasible[i].scenario_id for i in keep]

    @property
    def meets_minimum(self) -> bool:
        return len(self.distinct_feasible_ids) >= MIN_FEASIBLE

    def feedback(self) -> list[dict]:
        out = [s.feedback() for s in self.scenarios if not s.feasible]
        distinct = set(self.distinct_feasible_ids)
        keys = {s.scenario_id: proposal_identity(s.proposal) for s in self.scenarios}
        for s in self.scenarios:
            if s.feasible and s.scenario_id not in distinct:
                same = next(d for d in self.distinct_feasible_ids if keys[d] == keys[s.scenario_id])
                out.append({"scenario_id": s.scenario_id, "failed_checks": {}, "unsupported_claims": [],
                            "equivalent_to": same,
                            "reason": "same plan as another scenario once quantities are combined per supplier "
                                      "and logistics option; propose a genuinely different plan"})
        return out


def next_step(feasible_count: int, attempt_in_budget: int, max_attempts: int) -> NextStep:
    """BRD §5.2/§6: >=2 feasible -> comparison; otherwise regenerate or manual review. Never relaxes a check."""
    if feasible_count >= MIN_FEASIBLE:
        return NextStep.RISK_COMPARISON
    if attempt_in_budget < max_attempts:
        return NextStep.REGENERATE
    return NextStep.MANUAL_REVIEW


def validate_scenario(scenario_id: str, proposal: ProposalInput, ctx: CaseContext,
                      index: EvidenceIndex) -> ScenarioValidation:
    figures = calculate(proposal, ctx)
    checks = run_checks(proposal, figures, ctx)
    evidence = validate_evidence(scenario_id, proposal, ctx, index)
    status = derive_validation_status([c.to_model(scenario_id, _EPOCH) for c in checks], evidence.evidence_supported)
    return ScenarioValidation(scenario_id, proposal, figures, tuple(checks), evidence, status)


class ValidationService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    def validate_attempt(
        self,
        *,
        run_id: str,
        budget_seq: int,
        attempt_in_budget: int,
        proposals: list[ProposalInput],
        ctx: CaseContext,
        evidence: EvidenceIndex,
        now: datetime,
        persist: bool = True,
    ) -> AttemptValidation:
        if len(proposals) < MIN_SCENARIOS:
            raise ValueError("at least two scenarios are required per attempt (BRD §5.1)")
        validations = tuple(
            validate_scenario(make_scenario_id(run_id, budget_seq, attempt_in_budget, idx), proposal, ctx, evidence)
            for idx, proposal in enumerate(proposals))
        if persist:
            self._persist(run_id, budget_seq, attempt_in_budget, validations, now)
        return AttemptValidation(validations)

    def _persist(self, run_id, budget_seq, attempt_in_budget, validations, now) -> None:
        models = []
        for idx, v in enumerate(validations):
            actions = tuple(
                ScenarioAction(action_idx=i, supplier_id=a.supplier_id, item_id=a.item_id, quantity=a.quantity,
                               logistics_option_id=a.logistics_option_id, delivery_date=f.delivery_date,
                               line_purchase_cost_cents=f.line_purchase_cost_cents,
                               required_tags=v.evidence.required_tags_by_action[i], evidence_refs=a.evidence_refs)
                for i, (a, f) in enumerate(zip(v.proposal.actions, v.figures.actions)))
            models.append(ResponseScenario(
                scenario_id=v.scenario_id, run_id=run_id, budget_seq=budget_seq, attempt_in_budget=attempt_in_budget,
                idx=idx, title=v.proposal.title or f"Scenario {idx + 1}", use_on_hand_units=v.proposal.use_on_hand_units,
                actions=actions, total_cost_cents=v.figures.total_cost_cents,
                purchase_cost_cents=v.figures.purchase_cost_cents, logistics_cost_cents=v.figures.logistics_cost_cents,
                lead_time_days=v.figures.lead_time_days, latest_delivery_date=v.figures.latest_delivery_date,
                risk_score=v.figures.risk_score, cost_breakdown=v.figures.breakdown(),
                assumptions=tuple(_claim(c) for c in v.proposal.assumptions),
                trade_offs=tuple(_claim(c) for c in v.proposal.trade_offs),
                risk_narrative=v.proposal.risk_narrative or None, created_at=now))
        cited = {v.scenario_id: list(v.evidence.cited_chunk_ids) for v in validations}
        with self.repos.scenarios.db.transaction():
            self.repos.scenarios.add_scenarios(models, cited_chunks=cited)
            for v in validations:
                self.repos.scenarios.record_validation(
                    v.scenario_id, [c.to_model(v.scenario_id, now) for c in v.checks], list(v.evidence.checks),
                    evidence_supported=v.evidence.evidence_supported, validated_at=now)


def _claim(claim) -> dict:
    return {"text": claim.text, "evidence_refs": list(claim.evidence_refs),
            "label": "Evidenced" if claim.evidence_refs else "Not Evidenced: model assumption"}
