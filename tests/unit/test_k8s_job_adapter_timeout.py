from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from kubernetes import client
from urllib3.exceptions import (
    ConnectTimeoutError,
    MaxRetryError,
    ReadTimeoutError,
    SSLError,
)

from sdd_orchestrator.domain.messages.errors import K8sTimeoutError
from sdd_orchestrator.infra.output.adapter.k8s.client_factory import K8sClients
from sdd_orchestrator.infra.output.adapter.k8s.k8s_job_adapter import K8sJobAdapter

NAMESPACE = "default"
LABEL_PREFIX = "sdd.io"
TIMEOUT: tuple[float, float] = (5.0, 30.0)
DEFAULT_TTL_SECONDS = 604800


def _make_adapter(
    batch: MagicMock | None = None,
    core: MagicMock | None = None,
    default_ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> K8sJobAdapter:
    clients = K8sClients(batch=batch or MagicMock(), core=core or MagicMock())
    return K8sJobAdapter(
        clients=clients,
        label_prefix=LABEL_PREFIX,
        request_timeout=TIMEOUT,
        default_ttl_seconds=default_ttl_seconds,
    )


def _v1_job(name: str = "job-1") -> client.V1Job:
    return client.V1Job(
        metadata=client.V1ObjectMeta(
            name=name,
            namespace=NAMESPACE,
            labels={f"{LABEL_PREFIX}/template": "example"},
            annotations={f"{LABEL_PREFIX}/body-hash": "abc"},
            creation_timestamp=datetime.now(tz=UTC),
        ),
        status=client.V1JobStatus(),
    )


def _create_kwargs() -> dict[str, Any]:
    return {
        "name": "job-1",
        "namespace": NAMESPACE,
        "spec": {"apiVersion": "batch/v1", "kind": "Job", "spec": {}},
        "labels": {f"{LABEL_PREFIX}/template": "example"},
        "annotations": {f"{LABEL_PREFIX}/body-hash": "abc"},
    }


def test_create_translates_read_timeout_to_k8s_timeout_error() -> None:
    batch = MagicMock()
    batch.create_namespaced_job.side_effect = ReadTimeoutError(None, "url", "read timed out")
    adapter = _make_adapter(batch=batch)

    with pytest.raises(K8sTimeoutError) as exc_info:
        adapter.create(**_create_kwargs())

    assert exc_info.value.operation == "create_namespaced_job"


def test_create_translates_connect_timeout_wrapped_in_max_retry() -> None:
    batch = MagicMock()
    batch.create_namespaced_job.side_effect = MaxRetryError(
        None,
        "url",
        reason=ConnectTimeoutError("connect timed out"),
    )
    adapter = _make_adapter(batch=batch)

    with pytest.raises(K8sTimeoutError) as exc_info:
        adapter.create(**_create_kwargs())

    assert exc_info.value.operation == "create_namespaced_job"


def test_create_propagates_max_retry_when_not_timeout() -> None:
    batch = MagicMock()
    batch.create_namespaced_job.side_effect = MaxRetryError(
        None,
        "url",
        reason=SSLError("bad certificate"),
    )
    adapter = _make_adapter(batch=batch)

    with pytest.raises(MaxRetryError):
        adapter.create(**_create_kwargs())


def test_create_passes_request_timeout_kwarg() -> None:
    batch = MagicMock()
    batch.create_namespaced_job.return_value = _v1_job()
    adapter = _make_adapter(batch=batch)

    adapter.create(**_create_kwargs())

    _, kwargs = batch.create_namespaced_job.call_args
    assert kwargs["_request_timeout"] == TIMEOUT


def test_get_by_name_translates_timeout() -> None:
    batch = MagicMock()
    batch.read_namespaced_job.side_effect = ReadTimeoutError(None, "url", "read timed out")
    adapter = _make_adapter(batch=batch)

    with pytest.raises(K8sTimeoutError) as exc_info:
        adapter.get_by_name(name="job-1", namespace=NAMESPACE)

    assert exc_info.value.operation == "read_namespaced_job"


def test_get_logs_translates_timeout_on_list_pods() -> None:
    batch = MagicMock()
    batch.read_namespaced_job.return_value = _v1_job()
    core = MagicMock()
    core.list_namespaced_pod.side_effect = ReadTimeoutError(None, "url", "read timed out")
    adapter = _make_adapter(batch=batch, core=core)

    with pytest.raises(K8sTimeoutError) as exc_info:
        adapter.get_logs(name="job-1", namespace=NAMESPACE)

    assert exc_info.value.operation == "list_namespaced_pod"


def test_get_logs_translates_timeout_on_read_pod_log() -> None:
    batch = MagicMock()
    batch.read_namespaced_job.return_value = _v1_job()

    pod = client.V1Pod(
        metadata=client.V1ObjectMeta(
            name="pod-1",
            namespace=NAMESPACE,
            creation_timestamp=datetime.now(tz=UTC),
        ),
    )
    core = MagicMock()
    core.list_namespaced_pod.return_value = client.V1PodList(items=[pod])
    core.read_namespaced_pod_log.side_effect = ReadTimeoutError(None, "url", "read timed out")
    adapter = _make_adapter(batch=batch, core=core)

    with pytest.raises(K8sTimeoutError) as exc_info:
        adapter.get_logs(name="job-1", namespace=NAMESPACE)

    assert exc_info.value.operation == "read_namespaced_pod_log"
