from __future__ import annotations

import structlog

from sdd_orchestrator.domain.dto.job_status import JobStatus
from sdd_orchestrator.domain.messages.errors import JobNotFoundError
from sdd_orchestrator.infra.output.port.job_repository_port import JobRepositoryPort

logger = structlog.get_logger(__name__)


class GetJobStatusUseCase:
    def __init__(self, *, repository: JobRepositoryPort, namespace: str) -> None:
        self._repository = repository
        self._namespace = namespace

    def execute(self, job_id: str) -> JobStatus:
        job = self._repository.get_by_name(name=job_id, namespace=self._namespace)
        if job is None:
            logger.warning("[GetJobStatusUseCase:execute] - Job not found", job_id=job_id)
            raise JobNotFoundError(job_id)
        return JobStatus(job=job)
