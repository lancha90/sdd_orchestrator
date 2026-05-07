from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sdd_orchestrator.domain.entities.job import Job


@dataclass(frozen=True, slots=True)
class CreateJobCommand:
    template: str
    params: dict[str, Any]
    canonical_body: str


@dataclass(frozen=True, slots=True)
class CreateJobResult:
    job: Job
    reused: bool
