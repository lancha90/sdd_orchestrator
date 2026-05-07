from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from sdd_orchestrator.config import Settings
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
    with TestClient(app) as test_client:
        yield test_client


def test_post_creates_job_returns_201(client: TestClient) -> None:
    payload = {"template": "example-batch", "params": {"image": "alpine:3.20"}}
    response = client.post("/v1/jobs", json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["template"] == "example-batch"
    assert body["phase"] == "Pending"
    assert body["body_hash"]


def test_repeated_post_with_same_body_returns_200_same_id(client: TestClient) -> None:
    payload = {"template": "example-batch", "params": {"image": "alpine:3.20"}}

    first = client.post("/v1/jobs", json=payload)
    second = client.post("/v1/jobs", json=payload)

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]


def test_post_is_insensitive_to_key_order(client: TestClient) -> None:
    a = client.post("/v1/jobs", json={"template": "example-batch", "params": {"a": 1, "b": 2}})
    b = client.post("/v1/jobs", json={"template": "example-batch", "params": {"b": 2, "a": 1}})
    assert a.json()["id"] == b.json()["id"]


def test_post_template_not_found_returns_404(client: TestClient) -> None:
    response = client.post("/v1/jobs", json={"template": "missing", "params": {}})
    assert response.status_code == 404
    assert response.json()["error"] == "template_not_found"


def test_get_status_returns_job(client: TestClient) -> None:
    created = client.post("/v1/jobs", json={"template": "example-batch", "params": {}}).json()
    response = client.get(f"/v1/jobs/{created['id']}")
    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_get_status_unknown_returns_404(client: TestClient) -> None:
    response = client.get("/v1/jobs/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"] == "job_not_found"


def test_get_logs_returns_409_when_no_pod(client: TestClient, repo: FakeJobRepository) -> None:
    created = client.post("/v1/jobs", json={"template": "example-batch", "params": {}}).json()
    response = client.get(f"/v1/jobs/{created['id']}/logs")
    assert response.status_code == 409
    assert response.json()["error"] == "job_not_ready"


def test_get_logs_returns_content(client: TestClient, repo: FakeJobRepository) -> None:
    created = client.post("/v1/jobs", json={"template": "example-batch", "params": {}}).json()
    repo.set_logs(namespace=NAMESPACE, name=created["id"], pod_name="pod-1", content="hello")
    response = client.get(f"/v1/jobs/{created['id']}/logs")
    assert response.status_code == 200
    body = response.json()
    assert body["pod_name"] == "pod-1"
    assert body["content"] == "hello"


def test_healthz(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
