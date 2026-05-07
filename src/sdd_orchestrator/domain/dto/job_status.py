from __future__ import annotations

from dataclasses import dataclass

from sdd_orchestrator.domain.entities.job import Job


@dataclass(frozen=True, slots=True)
class JobStatus:
    job: Job
