"""Services injected into the graph nodes (one instance per application / test)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from config.settings import Settings
from persistence.repositories import Repositories
from services.retrieval_service import RetrievalService
from services.scenario_generator import ScenarioGenerator
from services.validation_service import ValidationService


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class GraphDeps:
    repos: Repositories
    settings: Settings
    retrieval: RetrievalService          # T5
    generator: ScenarioGenerator         # T7 (wraps the Groq client)
    validation: ValidationService | None = None  # T6; created from repos when omitted
    clock: Callable[[], datetime] = field(default=utc_now)

    def __post_init__(self) -> None:
        if self.validation is None:
            self.validation = ValidationService(self.repos)
