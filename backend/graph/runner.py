"""Starting and resuming workflow runs (the seam the API will use in T10).

* ``start`` creates the ``workflow_runs`` row (run_id = LangGraph thread_id) and invokes the graph until
  it pauses (manager approval or manual review) or ends.
* ``decide`` / ``review`` validate a human decision **before** resuming (plan §11.3): the pending interrupt
  kind matches, the actor is an active supply-chain manager, the body is valid, an approved scenario is a
  feasible scenario of the current attempt, a review action is currently allowed (recomputed now, so a
  correction made during the pause is seen). An invalid request raises ``RequestRejected`` and the run
  stays paused. The resumed node validates again (defence in depth) and the database triggers enforce the
  same rules a third time.
* A second submission for an already-resolved pause finds no pending interrupt and is rejected (409).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from langgraph.types import Command

from config.settings import EMBEDDING_MODEL_NAME, LLM_PROVIDER
from graph.builder import RECURSION_LIMIT, build_graph
from graph.deps import GraphDeps
from graph.errors import DuplicateCaseReference, RequestRejected
from graph.nodes.workflow import RATIONALE_MIN_CHARS
from graph.state import make_initial_state
from models.domain import WorkflowRun
from models.enums import ApprovalDecision, ManualReviewAction, ManualReviewReason, Role
from models.ids import content_sha256, is_valid_run_id, new_run_id
from persistence.errors import RecordNotFoundError
from services.comparison_service import DEFAULT_WEIGHTS

_CASE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")  # the signal schema's EntityId pattern


def _declared_case_id(text: str | None) -> str | None:
    """The case reference a signal declares, read before the run is created so a duplicate never creates a run.
    Returns None for anything Signal Intake would reject anyway (not JSON, not an object, no valid case_id)."""
    if not isinstance(text, str):
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    case_id = data.get("case_id") if isinstance(data, dict) else None
    return case_id if isinstance(case_id, str) and _CASE_ID.match(case_id) else None


SUBMITTER_ROLES = {Role.BUSINESS_USER, Role.SUPPLY_CHAIN_MANAGER}


@dataclass(frozen=True)
class RunSnapshot:
    run_id: str
    status: str
    current_node: str | None
    pending: dict[str, Any] | None
    values: dict[str, Any]


class WorkflowRunner:
    def __init__(self, deps: GraphDeps, checkpointer):
        self.deps = deps
        self.graph, self.nodes = build_graph(deps, checkpointer)

    # ---- helpers ---------------------------------------------------------------------------
    @staticmethod
    def config(run_id: str) -> dict:
        return {"configurable": {"thread_id": run_id}, "recursion_limit": RECURSION_LIMIT}

    def _user(self, actor_id: str, roles: set[Role]):
        try:
            user = self.deps.repos.reference.get_user(actor_id)
        except RecordNotFoundError:
            raise RequestRejected("unknown user", status=401) from None
        if not user.active:
            raise RequestRejected("inactive user", status=401)
        if user.role not in roles:
            raise RequestRejected("role not permitted", status=403)
        return user

    def _run(self, run_id: str):
        if not is_valid_run_id(run_id):
            raise RequestRejected("unknown run", status=404)
        try:
            return self.deps.repos.runs.get_run(run_id)
        except RecordNotFoundError:
            raise RequestRejected("unknown run", status=404) from None

    def _check_recorded(self, run_id: str, pending: dict, **fields) -> bool:
        """Crash recovery: if the decision for this pause was already written (the process stopped after the
        write but before the checkpoint advanced), only an identical resubmission may resume the run."""
        recorded = self.deps.repos.decisions.get_decision_by_interrupt(run_id, pending["interrupt_id"])
        if recorded is None:
            return False
        same = (recorded.actor_id == fields["actor_id"] and recorded.rationale == fields["rationale"]
                and recorded.decision.value == fields["decision"] and recorded.scenario_id == fields.get("scenario_id"))
        if not same:
            raise RequestRejected("a different decision is already recorded for this pause", status=409)
        return True

    def snapshot(self, run_id: str) -> RunSnapshot:
        run = self._run(run_id)
        st = self.graph.get_state(self.config(run_id))
        pending = st.interrupts[0].value if st.interrupts else None
        return RunSnapshot(run_id, run.status.value, None if run.current_node is None else run.current_node.value,
                           pending, dict(st.values))

    # ---- start ---------------------------------------------------------------------------------
    def start(self, *, content: bytes, filename: str, content_type: str, actor_id: str,
              run_id: str | None = None) -> RunSnapshot:
        self._user(actor_id, SUBMITTER_ROLES)
        settings = self.deps.settings
        run_id = run_id or new_run_id()
        now = self.deps.clock()
        try:
            text = content.decode("utf-8") if len(content) <= settings.max_upload_bytes else None
            decode_error = None
        except UnicodeDecodeError:
            text, decode_error = None, "not UTF-8"
        config = {**settings.public_dict(), "ranking_weights": dict(DEFAULT_WEIGHTS),
                  "rationale_min_chars": RATIONALE_MIN_CHARS, "recursion_limit": RECURSION_LIMIT}
        model_config = {"llm_provider": LLM_PROVIDER, "llm_model": settings.groq_model,
                        "reasoning_effort": settings.groq_reasoning_effort, "embedding_model": EMBEDDING_MODEL_NAME,
                        "index_build_id": None}
        run = WorkflowRun(
            run_id=run_id, submitted_by=actor_id, max_scenario_attempts=settings.max_scenario_attempts,
            max_manual_review_retries=settings.max_manual_review_retries, llm_model=settings.groq_model,
            llm_reasoning_effort=settings.groq_reasoning_effort, embedding_model=EMBEDDING_MODEL_NAME,
            config=config, created_at=now, updated_at=now)
        case_ref = _declared_case_id(text)
        if case_ref is None:
            # Unreadable or invalid signal: Signal Intake will reject it on the controlled-error path.
            self.deps.repos.runs.create_run(run)
        else:
            holder = self.deps.repos.runs.create_run_claiming_case(run, case_ref)
            if holder is not None:  # no run was created
                raise DuplicateCaseReference(case_ref, *holder)
        raw_input = {"filename": filename, "content_type": content_type, "size_bytes": len(content),
                     "sha256": content_sha256(content), "text": text, "decode_error": decode_error,
                     "received_at": now.astimezone(timezone.utc).isoformat()}
        state = make_initial_state(run_id=run_id, actor_id=actor_id, config=config, model_config=model_config,
                                   raw_input=raw_input)
        self.graph.invoke(state, self.config(run_id))
        return self.snapshot(run_id)

    # ---- resume: manager approval ------------------------------------------------------------------
    def decide(self, run_id: str, *, actor_id: str, decision: str, rationale: str,
               scenario_id: str | None = None) -> RunSnapshot:
        snap = self.snapshot(run_id)
        pending = snap.pending
        if not pending or pending.get("kind") != "manager_approval":
            raise RequestRejected("the run is not awaiting a manager decision", status=409)
        self._user(actor_id, {Role.SUPPLY_CHAIN_MANAGER})
        try:
            choice = ApprovalDecision(decision)
        except ValueError:
            raise RequestRejected("decision must be approve, reject or request_changes", status=422) from None
        rationale = (rationale or "").strip()
        if len(rationale) < RATIONALE_MIN_CHARS:
            raise RequestRejected(f"rationale must be at least {RATIONALE_MIN_CHARS} characters", status=422)
        if choice == ApprovalDecision.APPROVE:
            feasible = self.deps.repos.scenarios.feasible_scenario_ids(run_id, pending["budget_seq"],
                                                                      pending["attempt_in_budget"])
            if not scenario_id or scenario_id not in feasible:
                raise RequestRejected("only a feasible scenario of this run's current attempt can be approved",
                                      status=409)
        elif scenario_id is not None:
            raise RequestRejected("scenario_id is only accepted with approve", status=422)
        self._check_recorded(run_id, pending, actor_id=actor_id, rationale=rationale, decision=choice.value,
                             scenario_id=scenario_id)
        self.graph.invoke(Command(resume={"decision": choice.value, "scenario_id": scenario_id,
                                          "rationale": rationale, "actor_id": actor_id,
                                          "interrupt_id": pending["interrupt_id"]}), self.config(run_id))
        return self.snapshot(run_id)

    # ---- resume: manual review -------------------------------------------------------------------------
    def allowed_review_actions(self, run_id: str) -> list[str]:
        snap = self.snapshot(run_id)
        if not snap.pending or snap.pending.get("kind") != "manual_review":
            raise RequestRejected("the run is not in manual review", status=409)
        case = next((c for c in self.deps.repos.decisions.list_review_cases(run_id)
                     if c.review_seq == snap.pending["review_seq"]), None)
        if case is None:
            raise RequestRejected("no review case for the pending review", status=409)
        return self.nodes.review_actions(snap.values, ManualReviewReason(snap.pending["reason_code"]),
                                         case.knowledge_fingerprint_at_open)

    def review(self, run_id: str, *, actor_id: str, action: str, rationale: str) -> RunSnapshot:
        snap = self.snapshot(run_id)
        pending = snap.pending
        if not pending or pending.get("kind") != "manual_review":
            raise RequestRejected("the run is not in manual review", status=409)
        self._user(actor_id, {Role.SUPPLY_CHAIN_MANAGER})
        try:
            ManualReviewAction(action)
        except ValueError:
            raise RequestRejected("action must be retry_retrieval, regenerate, close or escalate", status=422) from None
        rationale = (rationale or "").strip()
        if len(rationale) < RATIONALE_MIN_CHARS:
            raise RequestRejected(f"rationale must be at least {RATIONALE_MIN_CHARS} characters", status=422)
        recorded = self._check_recorded(run_id, pending, actor_id=actor_id, rationale=rationale, decision=action)
        if not recorded and action not in self.allowed_review_actions(run_id):
            raise RequestRejected(f"action {action!r} is not currently allowed for this review", status=409)
        self.graph.invoke(Command(resume={"action": action, "rationale": rationale, "actor_id": actor_id,
                                          "interrupt_id": pending["interrupt_id"]}), self.config(run_id))
        return self.snapshot(run_id)
