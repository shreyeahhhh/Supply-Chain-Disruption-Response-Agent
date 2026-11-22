"""Stable identifiers for records that can be written around a LangGraph interrupt.

A node may run again from its first line after an interrupt or a crash. Every key
below is therefore *derived* from data that is identical on every re-execution
(run id, counters stored in graph state, document identity), never from a clock or
a fresh random value. The only random identifier is ``run_id``, generated exactly
once by the API before the graph is first invoked and then carried in state.
"""

from __future__ import annotations

import hashlib
import re
import uuid

_RUN_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_SAFE_PART_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def new_run_id() -> str:
    """UUID4 used as both ``workflow_runs.run_id`` and the LangGraph ``thread_id``."""
    return str(uuid.uuid4())


def is_valid_run_id(value: str) -> bool:
    return bool(_RUN_ID_RE.match(value or ""))


def _part(value: object, name: str) -> str:
    text = str(value)
    if not _SAFE_PART_RE.match(text):
        raise ValueError(f"{name} contains characters not allowed in identifiers: {text!r}")
    return text


def _non_negative(value: int, name: str) -> int:
    if not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def scenario_id(run_id: str, budget_seq: int, attempt_in_budget: int, idx: int) -> str:
    """``{run_id}:b{budget}:a{attempt}:s{idx}``: unique per run, budget, attempt and position."""
    if not is_valid_run_id(run_id):
        raise ValueError("run_id must be a UUID4 string")
    if budget_seq < 1 or attempt_in_budget < 1:
        raise ValueError("budget_seq and attempt_in_budget start at 1")
    return f"{run_id}:b{budget_seq}:a{attempt_in_budget}:s{_non_negative(idx, 'idx')}"


def chunk_id(doc_id: str, version: int, section_id: str, chunk_index: int) -> str:
    """``{doc_id}:v{version}:{section_id}:c{index}``: stable across re-ingestion of the same version."""
    return (
        f"{_part(doc_id, 'doc_id')}:v{_non_negative(version, 'version')}:"
        f"{_part(section_id, 'section_id')}:c{_non_negative(chunk_index, 'chunk_index')}"
    )


def interrupt_id(run_id: str, kind: str, seq: int) -> str:
    """Deterministic id of one human-review pause.

    ``kind`` is ``approval`` (seq = budget/attempt-derived approval counter) or
    ``manual_review`` (seq = review_seq). Re-executing the paused node yields the same
    id, so the decision written after ``interrupt()`` returns is keyed identically on
    every replay (UNIQUE(run_id, interrupt_id)).
    """
    if kind not in {"approval", "manual_review"}:
        raise ValueError("kind must be 'approval' or 'manual_review'")
    if not is_valid_run_id(run_id):
        raise ValueError("run_id must be a UUID4 string")
    return f"{run_id}:{kind}:{_non_negative(seq, 'seq')}"


def approval_interrupt_seq(budget_seq: int, attempt_in_budget: int, max_attempts: int) -> int:
    """Unique, monotone approval-pause number per (budget, attempt)."""
    if not (1 <= attempt_in_budget <= max_attempts):
        raise ValueError("attempt_in_budget out of range")
    return (budget_seq - 1) * max_attempts + attempt_in_budget


def content_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
