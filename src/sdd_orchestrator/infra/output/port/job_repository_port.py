from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from sdd_orchestrator.domain.entities.job import Job


class JobRepositoryPort(ABC):
    @abstractmethod
    def create(
        self,
        *,
        name: str,
        namespace: str,
        spec: dict[str, Any],
        labels: dict[str, str],
        annotations: dict[str, str],
    ) -> Job:
        """Create a Job. Raises JobAlreadyExistsError if a job with that name already exists."""

    @abstractmethod
    def get_by_name(self, *, name: str, namespace: str) -> Job | None:
        """Return the Job if it exists, else None."""

    @abstractmethod
    def get_logs(self, *, name: str, namespace: str) -> tuple[str, str]:
        """Return (pod_name, logs). Raises JobNotReadyError if no pod exists yet."""


class JobAlreadyExistsError(Exception):
    """Raised by adapters when create() races with another writer."""
