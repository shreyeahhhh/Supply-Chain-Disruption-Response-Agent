"""Data-access layer (T3). No business rules, retrieval, LLM or graph logic lives here.

Usage::

    db = Database.open(settings.app_db_path)
    repos = Repositories(db)
    with db.transaction():              # optional: compose several writes atomically
        repos.runs.create_run(run)
        repos.runs.record_disruption(disruption)
"""

from __future__ import annotations

from dataclasses import dataclass

from persistence.database import Database
from persistence.repositories._base import WriteResult
from persistence.repositories.audit import AuditRepository, RunHistory
from persistence.repositories.decisions import DecisionRepository
from persistence.repositories.evidence import EvidenceRepository
from persistence.repositories.generation import GenerationRepository
from persistence.repositories.governance import GovernanceRepository
from persistence.repositories.knowledge import KnowledgeRepository
from persistence.repositories.recovery import RecoveryRepository
from persistence.repositories.reference import ReferenceRepository
from persistence.repositories.reports import ReportRepository
from persistence.repositories.runs import RunRepository
from persistence.repositories.scenarios import ScenarioRepository


@dataclass(frozen=True)
class Repositories:
    reference: ReferenceRepository
    knowledge: KnowledgeRepository
    runs: RunRepository
    audit: AuditRepository
    evidence: EvidenceRepository
    generation: GenerationRepository
    scenarios: ScenarioRepository
    decisions: DecisionRepository
    reports: ReportRepository
    recovery: RecoveryRepository
    governance: GovernanceRepository

    @classmethod
    def create(cls, db: Database) -> "Repositories":
        return cls(
            reference=ReferenceRepository(db), knowledge=KnowledgeRepository(db), runs=RunRepository(db),
            audit=AuditRepository(db), evidence=EvidenceRepository(db), generation=GenerationRepository(db),
            scenarios=ScenarioRepository(db), decisions=DecisionRepository(db), reports=ReportRepository(db),
            recovery=RecoveryRepository(db), governance=GovernanceRepository(db),
        )


__all__ = [
    "AuditRepository", "Database", "DecisionRepository", "EvidenceRepository", "GenerationRepository", "GovernanceRepository",
    "KnowledgeRepository", "RecoveryRepository", "ReferenceRepository", "ReportRepository", "Repositories", "RunHistory",
    "RunRepository", "ScenarioRepository", "WriteResult",
]
