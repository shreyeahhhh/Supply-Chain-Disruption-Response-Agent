"""Schema of the uploaded disruption signal file (Signal Intake, BRD section 5.2).

MVP assumption A8: the signal is a single UTF-8 JSON object of at most 64 KB.
File type and size are checked by the API and node before this schema runs;
this module validates structure and field-level business rules only. Whether the
referenced supplier and item exist is checked against the database by the node.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from models.domain import Disruption
from models.enums import Severity

EntityId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]

SIGNAL_SCHEMA_VERSION = "1.0"


class DisruptionSignal(BaseModel):
    """One synthetic disruption signal. Unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    schema_version: str = Field(pattern=r"^1\.0$")
    case_id: EntityId
    disruption_type: Annotated[str, StringConstraints(min_length=3, max_length=80)]
    affected_supplier_id: EntityId
    affected_item_id: EntityId
    affected_supplier_remaining_capacity: int = Field(default=0, ge=0, strict=True)
    severity: Severity
    signal_date: date
    required_by_date: date
    required_demand_units: int = Field(gt=0, strict=True)
    approved_spend_limit: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    description: Annotated[str, StringConstraints(max_length=1000)] | None = None

    @field_validator("approved_spend_limit", mode="before")
    @classmethod
    def _no_floats(cls, value):
        # Floats cannot represent cents exactly; accept int or a decimal string only.
        if isinstance(value, float):
            raise ValueError("approved_spend_limit must be an integer or a decimal string, not a float")
        if isinstance(value, bool):
            raise ValueError("approved_spend_limit must be numeric")
        return value

    @model_validator(mode="after")
    def _date_order(self):
        if self.required_by_date < self.signal_date:
            raise ValueError("required_by_date must not be earlier than signal_date")
        return self

    @property
    def approved_spend_limit_cents(self) -> int:
        return int(self.approved_spend_limit * 100)

    def to_disruption(
        self, *, run_id: str, source_filename: str, source_sha256: str, received_at: datetime
    ) -> Disruption:
        return Disruption(
            run_id=run_id,
            case_id=self.case_id,
            disruption_type=self.disruption_type,
            affected_supplier_id=self.affected_supplier_id,
            affected_item_id=self.affected_item_id,
            affected_supplier_remaining_capacity=self.affected_supplier_remaining_capacity,
            severity=self.severity,
            signal_date=self.signal_date,
            required_by_date=self.required_by_date,
            required_demand_units=self.required_demand_units,
            approved_spend_limit_cents=self.approved_spend_limit_cents,
            description=self.description,
            source_filename=source_filename,
            source_sha256=source_sha256,
            received_at=received_at,
        )
