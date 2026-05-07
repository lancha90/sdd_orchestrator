from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from sdd_orchestrator.config import Settings
from sdd_orchestrator.domain.messages.errors import K8sTimeoutError
from sdd_orchestrator.main import UseCases, create_app
from sdd_orchestrator.usecase.create_job import CreateJobUseCase
from sdd_orchestrator.usecase.get_job_logs import GetJobLogsUseCase
from sdd_orchestrator.usecase.get_job_status import GetJobStatusUseCase
from tests.fakes import FakeJobRepository, FakeTemplateLoader

NAMESPACE = "default"
LABEL_PREFIX = "sdd.io"


@pytest.fixture()
def repo() -> FakeJobRepository:
    return FakeJobRepository(LABEL_PREFIX)


@pytest.fixture()
def client(repo: FakeJobRepository) -> Iterator[TestClient]:
    templates = FakeTemplateLoader({"example-batch": {"apiVersion": "batch/v1", "kind": "Job", "spec": {}}})
    use_cases = UseCases(
        create_job=CreateJobUseCase(
            repository=repo,
            templates=templates,
            namespace=NAMESPACE,
            label_prefix=LABEL_PREFIX,
        ),
        get_job_status=GetJobStatusUseCase(repository=repo, namespace=NAMESPACE),
        get_job_logs=GetJobLogsUseCase(repository=repo, namespace=NAMESPACE),
    )
    settings = Settings(namespace=NAMESPACE, label_prefix=LABEL_PREFIX, log_level="WARNING")
    app = create_app(settings=settings, use_cases=use_cases)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_post_returns_504_when_repository_times_out(client: TestClient, repo: FakeJobRepository) -> None:
    repo.create_side_effect = K8sTimeoutError("create_namespaced_job")

    response = client.post(
        "/v1/jobs",
        json={"template": "example-batch", "params": {"image": "alpine:3.20"}},
    )

    assert response.status_code == 504
    body = response.json()
    assert body["error"] == "k8s_timeout"
    assert body["detail"] == "kubernetes API timeout on 'create_namespaced_job'"
