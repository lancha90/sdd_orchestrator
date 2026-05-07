from __future__ import annotations

import structlog

from sdd_orchestrator.domain.dto.job_logs import JobLogs
from sdd_orchestrator.infra.output.port.job_repository_port import JobRepositoryPort

logger = structlog.get_logger(__name__)


class GetJobLogsUseCase:
    def __init__(self, *, repository: JobRepositoryPort, namespace: str) -> None:
        self._repository = repository
        self._namespace = namespace

    def execute(self, job_id: str) -> JobLogs:
        pod_name, content = self._repository.get_logs(name=job_id, namespace=self._namespace)
        logger.debug(
            "[GetJobLogsUseCase:execute] - Logs fetched",
            job_id=job_id,
            pod_name=pod_name,
            bytes=len(content),
        )
        return JobLogs(job_id=job_id, pod_name=pod_name, content=content)
