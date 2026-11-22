"""LLM output contract for Scenario Generation (plan section 5.3).

Two layers:
1. ``build_wire_schema`` emits the JSON Schema sent to Groq with ``strict=True``. It uses
   only keywords documented for Groq strict mode: every object has
   ``additionalProperties: false`` and lists every property in ``required``. Validation
   keywords such as minItems/maxItems/minLength/pattern/minimum are deliberately NOT used,
   because their handling under strict mode is undocumented. Per-run enums restrict IDs to
   the current case and usable evidence.
2. ``validate_proposals`` re-checks everything with Pydantic plus context rules that the
   wire schema cannot express (2-4 scenarios, positive quantities, unique keys, ID
   whitelists). Nothing that fails here may be stored or displayed (BRD section 7).

The LLM supplies NO cost, lead time, risk score, feasibility or selection: those fields
do not exist in the contract and are computed by Python.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

MIN_SCENARIOS = 2
MAX_SCENARIOS = 4

ALLOWED_SCHEMA_KEYWORDS = frozenset(
    {"type", "properties", "required", "additionalProperties", "items", "enum", "anyOf",
     "$defs", "$ref", "description", "title"}
)
FORBIDDEN_DECISION_FIELDS = frozenset(
    {"cost", "total_cost", "total_cost_cents", "lead_time", "lead_time_days", "risk_score",
     "feasible", "feasibility", "validation_status", "selected", "rank", "passed"}
)


class ProposalValidationError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class ProposalContext:
    """IDs the LLM may use for this run, derived from supplier context and usable evidence."""

    supplier_ids: tuple[str, ...]
    item_id: str
    logistics_option_ids: tuple[str, ...]
    usable_chunk_ids: tuple[str, ...]
    on_hand_allowed: bool  # False when available on-hand H == 0 (plan section 9.2)

    def __post_init__(self):
        for name in ("supplier_ids", "logistics_option_ids", "usable_chunk_ids"):
            values = getattr(self, name)
            if not values:
                raise ValueError(f"{name} must not be empty; generation requires case data and usable evidence")
            if len(set(values)) != len(values):
                raise ValueError(f"{name} contains duplicates")


def _enum_str(values: tuple[str, ...] | list[str]) -> dict:
    return {"type": "string", "enum": sorted(values)}


def _strict_object(properties: dict[str, Any]) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def build_wire_schema(ctx: ProposalContext) -> dict:
    chunk_ref_list = {"type": "array", "items": _enum_str(ctx.usable_chunk_ids)}
    claim = _strict_object({"text": {"type": "string"}, "evidence_refs": {"$ref": "#/$defs/chunk_refs"}})
    action = _strict_object(
        {
            "supplier_id": _enum_str(ctx.supplier_ids),
            "item_id": _enum_str([ctx.item_id]),
            "quantity": {"type": "integer"},
            "logistics_option_id": _enum_str(ctx.logistics_option_ids),
            "evidence_refs": {"$ref": "#/$defs/chunk_refs"},
        }
    )
    on_hand = {"type": "integer"} if ctx.on_hand_allowed else {"type": "integer", "enum": [0]}
    scenario = _strict_object(
        {
            "proposal_key": {"type": "string"},
            "title": {"type": "string"},
            "use_on_hand_units": on_hand,
            "on_hand_evidence_refs": {"$ref": "#/$defs/chunk_refs"},
            "actions": {"type": "array", "items": {"$ref": "#/$defs/action"}},
            "assumptions": {"type": "array", "items": {"$ref": "#/$defs/claim"}},
            "trade_offs": {"type": "array", "items": {"$ref": "#/$defs/claim"}},
            "risk_narrative": {"type": "string"},
        }
    )
    schema = _strict_object({"scenarios": {"type": "array", "items": {"$ref": "#/$defs/scenario"}}})
    schema["title"] = "ScenarioProposalSet"
    schema["$defs"] = {"chunk_refs": chunk_ref_list, "claim": claim, "action": action, "scenario": scenario}
    return schema


def strict_compliance_problems(schema: Any, path: str = "$") -> list[str]:
    """Return every place where ``schema`` breaks the strict-mode rules used by this project."""
    problems: list[str] = []
    if isinstance(schema, dict):
        for key in schema:
            if key not in ALLOWED_SCHEMA_KEYWORDS and not path.endswith(("properties", "$defs")):
                problems.append(f"{path}: keyword {key!r} not allowed")
        if schema.get("type") == "object":
            props = schema.get("properties", {})
            if schema.get("additionalProperties") is not False:
                problems.append(f"{path}: additionalProperties must be false")
            if sorted(schema.get("required", [])) != sorted(props):
                problems.append(f"{path}: every property must be required")
            for name in props:
                if name in FORBIDDEN_DECISION_FIELDS:
                    problems.append(f"{path}.{name}: decision field must not be produced by the LLM")
        for key, value in schema.items():
            if key in ("properties", "$defs"):
                for child_name, child in value.items():
                    problems.extend(strict_compliance_problems(child, f"{path}.{key}.{child_name}"))
            elif isinstance(value, (dict, list)) and key not in ("enum", "required"):
                problems.extend(strict_compliance_problems(value, f"{path}.{key}"))
    elif isinstance(schema, list):
        for i, item in enumerate(schema):
            problems.extend(strict_compliance_problems(item, f"{path}[{i}]"))
    return problems


# ===== Python-side validation models =================================================
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class WireClaim(_Strict):
    text: str = Field(min_length=1, max_length=600)
    evidence_refs: tuple[str, ...]


class WireAction(_Strict):
    supplier_id: str
    item_id: str
    quantity: int = Field(gt=0)
    logistics_option_id: str
    evidence_refs: tuple[str, ...]


class WireScenario(_Strict):
    proposal_key: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=200)
    use_on_hand_units: int = Field(ge=0)
    on_hand_evidence_refs: tuple[str, ...]
    actions: tuple[WireAction, ...]
    assumptions: tuple[WireClaim, ...]
    trade_offs: tuple[WireClaim, ...]
    risk_narrative: str = Field(max_length=1000)


class WireProposalSet(_Strict):
    scenarios: tuple[WireScenario, ...] = Field(min_length=MIN_SCENARIOS, max_length=MAX_SCENARIOS)

    @field_validator("scenarios")
    @classmethod
    def _unique_keys(cls, scenarios):
        keys = [s.proposal_key for s in scenarios]
        if len(set(keys)) != len(keys):
            raise ValueError("proposal_key values must be unique")
        return scenarios


def validate_proposals(raw: Any, ctx: ProposalContext) -> WireProposalSet:
    """Validate parsed LLM output; raise ``ProposalValidationError`` listing every problem."""
    try:
        # LLM output is JSON: validate in JSON mode so strict typing applies JSON semantics
        # (arrays -> tuples allowed; "600" is still not an integer).
        parsed = WireProposalSet.model_validate_json(json.dumps(raw))
    except (TypeError, ValueError) as exc:
        if not isinstance(exc, ValidationError):
            raise ProposalValidationError([f"output is not JSON-serialisable: {exc}"]) from exc
        raise ProposalValidationError(
            [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        ) from exc
    except ValidationError as exc:  # pragma: no cover - ValidationError is a ValueError subclass
        raise ProposalValidationError(
            [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        ) from exc

    errors: list[str] = []
    suppliers, options, chunks = set(ctx.supplier_ids), set(ctx.logistics_option_ids), set(ctx.usable_chunk_ids)
    for s_idx, scenario in enumerate(parsed.scenarios):
        where = f"scenarios.{s_idx}"
        if not scenario.actions and scenario.use_on_hand_units == 0:
            errors.append(f"{where}: needs at least one action or on-hand use")
        if scenario.use_on_hand_units > 0 and not ctx.on_hand_allowed:
            errors.append(f"{where}.use_on_hand_units: on-hand use not available for this case")
        refs = list(scenario.on_hand_evidence_refs)
        for a_idx, action in enumerate(scenario.actions):
            if action.supplier_id not in suppliers:
                errors.append(f"{where}.actions.{a_idx}.supplier_id: unknown supplier {action.supplier_id!r}")
            if action.item_id != ctx.item_id:
                errors.append(f"{where}.actions.{a_idx}.item_id: must be {ctx.item_id!r}")
            if action.logistics_option_id not in options:
                errors.append(f"{where}.actions.{a_idx}.logistics_option_id: unknown option {action.logistics_option_id!r}")
            refs.extend(action.evidence_refs)
        for claim in (*scenario.assumptions, *scenario.trade_offs):
            refs.extend(claim.evidence_refs)
        for ref in refs:
            if ref not in chunks:
                errors.append(f"{where}: evidence ref {ref!r} is not a usable chunk of this run")
    if errors:
        raise ProposalValidationError(errors)
    return parsed
