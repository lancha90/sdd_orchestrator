from __future__ import annotations

from datetime import datetime
from typing import Any

import structlog
from kubernetes import client
from kubernetes.client.rest import ApiException
from urllib3.exceptions import MaxRetryError
from urllib3.exceptions import TimeoutError as Urllib3TimeoutError

from sdd_orchestrator.domain.entities.job import Job, JobPhase
from sdd_orchestrator.domain.messages.errors import (
    JobNotFoundError,
    JobNotReadyError,
    K8sBackendError,
    K8sTimeoutError,
)
from sdd_orchestrator.infra.output.adapter.k8s.client_factory import K8sClients
from sdd_orchestrator.infra.output.port.job_repository_port import (
    JobAlreadyExistsError,
    JobRepositoryPort,
)

logger = structlog.get_logger(__name__)

LABEL_TEMPLATE = "template"
LABEL_BODY_HASH_SHORT = "body-hash-short"
ANNOTATION_BODY_HASH = "body-hash"

SECONDS_PER_DAY = 86400
TTL_FIELD = "ttlSecondsAfterFinished"


def _is_timeout(exc: BaseException) -> bool:
    if isinstance(exc, Urllib3TimeoutError):
        return True
    return isinstance(exc, MaxRetryError) and isinstance(exc.reason, Urllib3TimeoutError)


class K8sJobAdapter(JobRepositoryPort):
    def __init__(
        self,
        clients: K8sClients,
        label_prefix: str,
        request_timeout: tuple[float, float],
        default_ttl_seconds: int,
    ) -> None:
        self._batch = clients.batch
        self._core = clients.core
        self._label_prefix = label_prefix
        self._request_timeout = request_timeout
        self._default_ttl_seconds = default_ttl_seconds

    def create(
        self,
        *,
        name: str,
        namespace: str,
        spec: dict[str, Any],
        labels: dict[str, str],
        annotations: dict[str, str],
    ) -> Job:
        body = self._build_body(name=name, spec=spec, labels=labels, annotations=annotations)
        try:
            created = self._batch.create_namespaced_job(
                namespace=namespace,
                body=body,
                _request_timeout=self._request_timeout,
            )
        except (Urllib3TimeoutError, MaxRetryError) as exc:
            if not _is_timeout(exc):
                raise
            logger.warning(
                "[K8sJobAdapter:create] - Kubernetes API timeout",
                name=name,
                namespace=namespace,
            )
            raise K8sTimeoutError("create_namespaced_job") from exc
        except ApiException as exc:
            if exc.status == 409:
                logger.debug(
                    "[K8sJobAdapter:create] - Job already exists, surfacing conflict",
                    name=name,
                    namespace=namespace,
                )
                raise JobAlreadyExistsError() from exc
            logger.error(
                "[K8sJobAdapter:create] - Kubernetes API error on create",
                name=name,
                namespace=namespace,
                status=exc.status,
                reason=exc.reason,
            )
            raise K8sBackendError(f"create_namespaced_job failed: {exc.reason}") from exc

        logger.info(
            "[K8sJobAdapter:create] - Job created",
            name=name,
            namespace=namespace,
            template=labels.get(self._label(LABEL_TEMPLATE)),
        )
        return self._to_domain(created)

    def get_by_name(self, *, name: str, namespace: str) -> Job | None:
        try:
            obj = self._batch.read_namespaced_job(
                name=name,
                namespace=namespace,
                _request_timeout=self._request_timeout,
            )
        except (Urllib3TimeoutError, MaxRetryError) as exc:
            if not _is_timeout(exc):
                raise
            logger.warning(
                "[K8sJobAdapter:get_by_name] - Kubernetes API timeout",
                name=name,
                namespace=namespace,
            )
            raise K8sTimeoutError("read_namespaced_job") from exc
        except ApiException as exc:
            if exc.status == 404:
                return None
            logger.error(
                "[K8sJobAdapter:get_by_name] - Kubernetes API error on read",
                name=name,
                namespace=namespace,
                status=exc.status,
                reason=exc.reason,
            )
            raise K8sBackendError(f"read_namespaced_job failed: {exc.reason}") from exc
        return self._to_domain(obj)

    def get_logs(self, *, name: str, namespace: str) -> tuple[str, str]:
        job = self.get_by_name(name=name, namespace=namespace)
        if job is None:
            raise JobNotFoundError(name)
        try:
            pods = self._core.list_namespaced_pod(
                namespace=namespace,
                label_selector=f"job-name={name}",
                _request_timeout=self._request_timeout,
            )
        except (Urllib3TimeoutError, MaxRetryError) as exc:
            if not _is_timeout(exc):
                raise
            logger.warning(
                "[K8sJobAdapter:get_logs] - Kubernetes API timeout listing pods",
                name=name,
                namespace=namespace,
            )
            raise K8sTimeoutError("list_namespaced_pod") from exc
        except ApiException as exc:
            raise K8sBackendError(f"list_namespaced_pod failed: {exc.reason}") from exc

        if not pods.items:
            raise JobNotReadyError(name)

        latest = max(pods.items, key=lambda p: p.metadata.creation_timestamp)
        try:
            content = self._core.read_namespaced_pod_log(
                name=latest.metadata.name,
                namespace=namespace,
                _request_timeout=self._request_timeout,
            )
        except (Urllib3TimeoutError, MaxRetryError) as exc:
            if not _is_timeout(exc):
                raise
            logger.warning(
                "[K8sJobAdapter:get_logs] - Kubernetes API timeout reading pod log",
                name=name,
                namespace=namespace,
                pod=latest.metadata.name,
            )
            raise K8sTimeoutError("read_namespaced_pod_log") from exc
        except ApiException as exc:
            if exc.status in (400, 404):
                raise JobNotReadyError(name) from exc
            raise K8sBackendError(f"read_namespaced_pod_log failed: {exc.reason}") from exc
        return latest.metadata.name, content

    def _label(self, key: str) -> str:
        return f"{self._label_prefix}/{key}"

    def _build_body(
        self,
        *,
        name: str,
        spec: dict[str, Any],
        labels: dict[str, str],
        annotations: dict[str, str],
    ) -> dict[str, Any]:
        job_spec = dict(spec.get("spec", {}))
        if TTL_FIELD not in job_spec:
            job_spec[TTL_FIELD] = self._default_ttl_seconds
            logger.debug(
                "[K8sJobAdapter:_build_body] - Default TTL injected",
                name=name,
                ttl_seconds=self._default_ttl_seconds,
            )
        body: dict[str, Any] = {
            "apiVersion": spec.get("apiVersion", "batch/v1"),
            "kind": spec.get("kind", "Job"),
            "metadata": {
                "name": name,
                "labels": labels,
                "annotations": annotations,
            },
            "spec": job_spec,
        }
        return body

    def _to_domain(self, obj: client.V1Job) -> Job:
        meta = obj.metadata
        status = obj.status or client.V1JobStatus()
        labels = meta.labels or {}
        annotations = meta.annotations or {}
        template = labels.get(self._label(LABEL_TEMPLATE), "")
        body_hash = annotations.get(self._label(ANNOTATION_BODY_HASH), "")
        return Job(
            id=meta.name,
            name=meta.name,
            namespace=meta.namespace,
            template=template,
            body_hash=body_hash,
            phase=_derive_phase(status),
            params={},
            created_at=_to_datetime(meta.creation_timestamp),
            started_at=_to_datetime(status.start_time),
            completed_at=_to_datetime(status.completion_time),
            succeeded=status.succeeded or 0,
            failed=status.failed or 0,
            active=status.active or 0,
        )


def _derive_phase(status: client.V1JobStatus) -> JobPhase:
    if status.succeeded and status.succeeded > 0:
        return JobPhase.SUCCEEDED
    if status.failed and status.failed > 0:
        return JobPhase.FAILED
    if status.active and status.active > 0:
        return JobPhase.RUNNING
    return JobPhase.PENDING


def _to_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return None
