from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from kubernetes import client

from sdd_orchestrator.infra.output.adapter.k8s.client_factory import K8sClients
from sdd_orchestrator.infra.output.adapter.k8s.k8s_job_adapter import K8sJobAdapter

NAMESPACE = "default"
LABEL_PREFIX = "sdd.io"
TIMEOUT: tuple[float, float] = (5.0, 30.0)
DEFAULT_TTL_SECONDS = 604800


def _make_adapter(
    batch: MagicMock,
    default_ttl_seconds: int = DEFAULT_TTL_SECONDS,
) -> K8sJobAdapter:
    clients = K8sClients(batch=batch, core=MagicMock())
    return K8sJobAdapter(
        clients=clients,
        label_prefix=LABEL_PREFIX,
        request_timeout=TIMEOUT,
        default_ttl_seconds=default_ttl_seconds,
    )


def _empty_v1_job() -> client.V1Job:
    return client.V1Job(
        metadata=client.V1ObjectMeta(name="job-1", namespace=NAMESPACE),
        status=client.V1JobStatus(),
    )


def _create_kwargs(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": "job-1",
        "namespace": NAMESPACE,
        "spec": spec,
        "labels": {f"{LABEL_PREFIX}/template": "example"},
        "annotations": {f"{LABEL_PREFIX}/body-hash": "abc"},
    }


def test_create_injects_default_ttl_when_absent() -> None:
    batch = MagicMock()
    batch.create_namespaced_job.return_value = _empty_v1_job()
    adapter = _make_adapter(batch=batch)

    adapter.create(**_create_kwargs(spec={"apiVersion": "batch/v1", "kind": "Job", "spec": {}}))

    body = batch.create_namespaced_job.call_args.kwargs["body"]
    assert body["spec"]["ttlSecondsAfterFinished"] == DEFAULT_TTL_SECONDS


def test_create_preserves_explicit_ttl_from_template() -> None:
    batch = MagicMock()
    batch.create_namespaced_job.return_value = _empty_v1_job()
    adapter = _make_adapter(batch=batch)

    template_spec = {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "spec": {"ttlSecondsAfterFinished": 60},
    }
    adapter.create(**_create_kwargs(spec=template_spec))

    body = batch.create_namespaced_job.call_args.kwargs["body"]
    assert body["spec"]["ttlSecondsAfterFinished"] == 60


def test_create_does_not_mutate_input_spec() -> None:
    batch = MagicMock()
    batch.create_namespaced_job.return_value = _empty_v1_job()
    adapter = _make_adapter(batch=batch)

    inner_spec: dict[str, Any] = {}
    template_spec = {"apiVersion": "batch/v1", "kind": "Job", "spec": inner_spec}
    adapter.create(**_create_kwargs(spec=template_spec))

    assert "ttlSecondsAfterFinished" not in inner_spec
