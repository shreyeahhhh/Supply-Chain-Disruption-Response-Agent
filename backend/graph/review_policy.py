"""Manual-review allowed actions (plan §10), shared by the Manual Review node and the runner.

Two sets are computed:

* **envelope** (stored in ``manual_review_cases.allowed_actions_json`` when the case opens): the
  actions that may ever be taken for this case. ``close`` and ``escalate`` always; the retry actions
  only while ``manual_review_retries_used < MAX_MANUAL_REVIEW_RETRIES``; ``regenerate`` never for an
  evidence reason. The database enforces this envelope (insert and decision triggers).
* **currently allowed** (recomputed when the case opens, again when the node re-executes on resume,
  and by the runner before resuming): the envelope narrowed by the knowledge state, so a correction
  made *during* the pause (re-ingesting an approved source) can enable ``retry_retrieval``:

  - evidence reasons: ``retry_retrieval`` only if the knowledge fingerprint changed since the case
    opened **and** the deterministic pre-check passes (a non-persisting dry run of the same query
    plan is now fully evidenced, which covers stale, missing, outdated-index and retrieval-error causes);
  - generation reasons: ``regenerate`` only if the latest retrieval round was fully evidenced and
    the fingerprint is unchanged since that round; if it changed, only ``retry_retrieval``;
  - ``context_budget_exceeded``: the same prompt would be refused again, so only close/escalate.
"""

from __future__ import annotations

from typing import Callable

from models.enums import EVIDENCE_REVIEW_REASONS, ManualReviewAction, ManualReviewReason

ALWAYS = (ManualReviewAction.CLOSE, ManualReviewAction.ESCALATE)
_ORDER = [ManualReviewAction.RETRY_RETRIEVAL, ManualReviewAction.REGENERATE, ManualReviewAction.CLOSE,
          ManualReviewAction.ESCALATE]


def _ordered(actions) -> list[str]:
    chosen = set(actions)
    return [a.value for a in _ORDER if a in chosen]


def envelope(reason: ManualReviewReason, *, retries_used: int, max_retries: int) -> list[str]:
    actions = set(ALWAYS)
    if retries_used < max_retries:
        if reason in EVIDENCE_REVIEW_REASONS:
            actions.add(ManualReviewAction.RETRY_RETRIEVAL)
        elif reason != ManualReviewReason.CONTEXT_BUDGET_EXCEEDED:
            actions.update({ManualReviewAction.REGENERATE, ManualReviewAction.RETRY_RETRIEVAL})
    return _ordered(actions)


def currently_allowed(
    reason: ManualReviewReason,
    *,
    retries_used: int,
    max_retries: int,
    fingerprint_now: str,
    fingerprint_at_open: str,
    fingerprint_at_retrieval: str | None,
    last_round_evidenced: bool,
    evidence_precheck: Callable[[], bool],
) -> list[str]:
    allowed = set(ALWAYS)
    if retries_used < max_retries:
        if reason in EVIDENCE_REVIEW_REASONS:
            if fingerprint_now != fingerprint_at_open and evidence_precheck():
                allowed.add(ManualReviewAction.RETRY_RETRIEVAL)
        elif reason != ManualReviewReason.CONTEXT_BUDGET_EXCEEDED:
            if fingerprint_at_retrieval is not None and fingerprint_now != fingerprint_at_retrieval:
                allowed.add(ManualReviewAction.RETRY_RETRIEVAL)
            elif last_round_evidenced:
                allowed.add(ManualReviewAction.REGENERATE)
    stored = set(envelope(reason, retries_used=retries_used, max_retries=max_retries))
    return _ordered(a for a in allowed if a.value in stored)
