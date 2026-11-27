"""Administration in the app (docs/design/admin_and_expert.md §2): users and approved model / workflow settings.

Users are added, re-roled, renamed, deactivated or reactivated, never deleted. Self-protection: an Administrator
cannot change their own role or active state; the database also refuses to deactivate or demote the last active
Administrator, and the service refuses to deactivate the last active Supply-Chain Manager while a case awaits a
decision. Every change carries a reason and is recorded in ``admin_events``.

Settings: only five approved settings are editable (model from the approved list, reasoning effort, drafting attempts,
further-review retries, model time budget). Each change is a new version in ``runtime_settings``. New runs record the
values in force when they start; running and paused runs keep the workflow limits they started with. Secrets and
evidence-shaping parameters (embedding, chunking, top-k, threshold, ranking weights) are not editable here.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable

from models.domain import User
from models.enums import Role, WorkflowStatus
from persistence.errors import ConstraintViolationError, RecordNotFoundError

_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
EFFORTS = ("low", "medium", "high")


class AdminError(ValueError):
    def __init__(self, message: str, *, status: int = 409, code: str = "conflict"):
        self.status = status
        self.code = code
        super().__init__(message)


def editable_settings(base) -> dict[str, dict[str, Any]]:
    """The approved settings, with their allowed values or ranges."""
    return {
        "groq_model": {"label": "Language model", "kind": "choice", "choices": list(base.groq_approved_models)},
        "groq_reasoning_effort": {"label": "Reasoning effort", "kind": "choice", "choices": list(EFFORTS)},
        "max_scenario_attempts": {"label": "Drafting attempts per round", "kind": "int", "min": 1, "max": 3},
        "max_manual_review_retries": {"label": "Further-review retries", "kind": "int", "min": 0, "max": 3},
        "groq_llm_time_budget_s": {"label": "Model time budget (seconds)", "kind": "number", "min": 10, "max": 120},
    }


class AdminService:
    def __init__(self, repos, base_settings, apply: Callable[[Any], None], *,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.repos = repos
        self.base = base_settings
        self.apply = apply  # swaps the Settings object used by the running services
        self.clock = clock

    # ---- users -------------------------------------------------------------------------------------------------------
    def list_users(self) -> list[dict[str, Any]]:
        return [{"user_id": u.user_id, "display_name": u.display_name, "role": u.role.value, "active": u.active}
                for u in self.repos.reference.list_users()]

    def create_user(self, *, actor_id: str, user_id: str, display_name: str, role: str, reason: str) -> dict:
        if not _ID.fullmatch(user_id or ""):
            raise AdminError("user ID: 1–64 letters, digits, '.', '_' or '-'", status=422, code="validation_error")
        name = (display_name or "").strip()
        if not 1 <= len(name) <= 120:
            raise AdminError("name: 1–120 characters", status=422, code="validation_error")
        try:
            role_v = Role(role)
        except ValueError:
            raise AdminError("unknown role", status=422, code="validation_error") from None
        try:
            self.repos.reference.get_user(user_id)
            raise AdminError(f"user {user_id} already exists")
        except RecordNotFoundError:
            pass
        user = User(user_id=user_id, display_name=name, role=role_v, active=True)
        self.repos.governance.create_user(user, actor_id=actor_id, reason=reason, at=self.clock())
        return {"user_id": user_id, "display_name": name, "role": role_v.value, "active": True}

    def update_user(self, *, actor_id: str, user_id: str, reason: str, role: str | None = None,
                    active: bool | None = None, display_name: str | None = None) -> dict:
        try:
            current = self.repos.reference.get_user(user_id)
        except RecordNotFoundError:
            raise AdminError("unknown user", status=404, code="not_found") from None
        if role is not None:
            try:
                Role(role)
            except ValueError:
                raise AdminError("unknown role", status=422, code="validation_error") from None
        if user_id == actor_id and ((role is not None and role != current.role.value)
                                    or (active is not None and active != current.active)):
            raise AdminError("you cannot change your own role or active state", status=403, code="forbidden")
        if display_name is not None and not 1 <= len(display_name.strip()) <= 120:
            raise AdminError("name: 1–120 characters", status=422, code="validation_error")
        losing_manager = (current.role == Role.SUPPLY_CHAIN_MANAGER and current.active
                          and (active is False or (role is not None and role != Role.SUPPLY_CHAIN_MANAGER.value)))
        if losing_manager:
            others = [u for u in self.repos.reference.list_users()
                      if u.role == Role.SUPPLY_CHAIN_MANAGER and u.active and u.user_id != user_id]
            waiting = [r for r in self.repos.runs.list_runs(limit=500)
                       if r.status in (WorkflowStatus.AWAITING_APPROVAL, WorkflowStatus.MANUAL_REVIEW)]
            if not others and waiting:
                raise AdminError(f"{len(waiting)} case(s) await a Supply-Chain Manager; keep at least one active manager")
        try:
            user = self.repos.governance.update_user(user_id, role=role, active=active,
                                                     display_name=None if display_name is None else display_name.strip(),
                                                     actor_id=actor_id, reason=reason, at=self.clock())
        except ConstraintViolationError as exc:
            raise AdminError(str(exc).split(":")[-1].strip() or "the change is not allowed") from None
        return {"user_id": user.user_id, "display_name": user.display_name, "role": user.role.value, "active": user.active}

    # ---- settings ----------------------------------------------------------------------------------------------------
    def _overrides(self) -> dict[str, Any]:
        latest = self.repos.governance.latest_settings()
        return {} if latest is None else dict(latest["values"])

    def current(self) -> dict[str, Any]:
        spec = editable_settings(self.base)
        overrides = self._overrides()
        latest = self.repos.governance.latest_settings()
        values = {k: overrides.get(k, getattr(self.base, k)) for k in spec}
        return {"values": values, "spec": spec, "version": None if latest is None else latest["version"],
                "changed_by": None if latest is None else latest["changed_by"],
                "changed_at": None if latest is None else latest["created_at"],
                "api_key_configured": self.base.groq_api_key_configured}

    def validate(self, values: dict[str, Any]) -> dict[str, Any]:
        spec = editable_settings(self.base)
        clean: dict[str, Any] = {}
        for k, v in values.items():
            if k not in spec:
                raise AdminError(f"{k} cannot be changed in the app", status=422, code="validation_error")
            s = spec[k]
            if s["kind"] == "choice":
                if v not in s["choices"]:
                    raise AdminError(f"{s['label']}: choose one of {', '.join(s['choices'])}", status=422,
                                     code="validation_error")
                clean[k] = v
            else:
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    raise AdminError(f"{s['label']}: a number is required", status=422, code="validation_error")
                if s["kind"] == "int" and int(v) != v:
                    raise AdminError(f"{s['label']}: a whole number is required", status=422, code="validation_error")
                if not s["min"] <= v <= s["max"]:
                    raise AdminError(f"{s['label']}: between {s['min']} and {s['max']}", status=422,
                                     code="validation_error")
                clean[k] = int(v) if s["kind"] == "int" else float(v)
        return clean

    def change_settings(self, *, actor_id: str, values: dict[str, Any], reason: str) -> dict[str, Any]:
        before = self.current()["values"]
        merged = {**before, **self.validate(values)}
        if merged == before:
            raise AdminError("nothing changed", status=422, code="validation_error")
        self.repos.governance.save_settings(merged, before=before, actor_id=actor_id, reason=reason, at=self.clock())
        self.apply(self.base.model_copy(update=merged))
        return self.current()

    def apply_saved(self) -> None:
        """At startup: apply the latest saved settings, ignoring values no longer allowed (e.g. a model removed
        from the approved list)."""
        overrides = self._overrides()
        if not overrides:
            return
        spec = editable_settings(self.base)
        safe = {}
        for k, v in overrides.items():
            try:
                safe.update(self.validate({k: v}))
            except AdminError:
                continue
        if safe:
            self.apply(self.base.model_copy(update={**{k: getattr(self.base, k) for k in spec}, **safe}))
