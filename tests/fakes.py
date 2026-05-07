from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sdd_orchestrator.domain.entities.job import Job, JobPhase
from sdd_orchestrator.domain.messages.errors import JobNotFoundError, JobNotReadyError
from sdd_orchestrator.infra.output.adapter.k8s.k8s_job_adapter import (
    ANNOTATION_BODY_HASH,
    LABEL_TEMPLATE,
)
from sdd_orchestrator.infra.output.port.job_repository_port import (
    JobAlreadyExistsError,
    JobRepositoryPort,
)
from sdd_orchestrator.infra.output.port.template_loader_port import TemplateLoaderPort


class FakeJobRepository(JobRepositoryPort):
    def __init__(self, label_prefix: str = "sdd.io") -> None:
        self._jobs: dict[tuple[str, str], Job] = {}
        self._logs: dict[tuple[str, str], tuple[str, str]] = {}
        self._label_prefix = label_prefix
        self.create_calls = 0
        self.create_side_effect: BaseException | None = None

    def create(
        self,
        *,
        name: str,
        namespace: str,
        spec: dict[str, Any],
        labels: dict[str, str],
        annotations: dict[str, str],
    ) -> Job:
        self.create_calls += 1
        if self.create_side_effect is not None:
            raise self.create_side_effect
        key = (namespace, name)
        if key in self._jobs:
            raise JobAlreadyExistsError()
        template = labels.get(f"{self._label_prefix}/{LABEL_TEMPLATE}", "")
        body_hash = annotations.get(f"{self._label_prefix}/{ANNOTATION_BODY_HASH}", "")
        job = Job(
            id=name,
            name=name,
            namespace=namespace,
            template=template,
            body_hash=body_hash,
            phase=JobPhase.PENDING,
            params={},
            created_at=datetime.now(tz=UTC),
            started_at=None,
            completed_at=None,
            succeeded=0,
            failed=0,
            active=0,
        )
        self._jobs[key] = job
        return job

    def get_by_name(self, *, name: str, namespace: str) -> Job | None:
        return self._jobs.get((namespace, name))

    def get_logs(self, *, name: str, namespace: str) -> tuple[str, str]:
        if (namespace, name) not in self._jobs:
            raise JobNotFoundError(name)
        result = self._logs.get((namespace, name))
        if result is None:
            raise JobNotReadyError(name)
        return result

    def set_logs(self, *, namespace: str, name: str, pod_name: str, content: str) -> None:
        self._logs[(namespace, name)] = (pod_name, content)

    def insert(self, job: Job) -> None:
        self._jobs[(job.namespace, job.name)] = job


class FakeTemplateLoader(TemplateLoaderPort):
    def __init__(self, templates: dict[str, dict[str, Any]]) -> None:
        self._templates = templates

    def exists(self, name: str) -> bool:
        return name in self._templates

    def render(self, name: str, params: dict[str, Any]) -> dict[str, Any]:
        spec = self._templates[name]
        return {**spec, "_params": params}
