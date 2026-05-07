from __future__ import annotations


class DomainError(Exception):
    """Base class for all domain errors raised by use cases."""


class TemplateNotFoundError(DomainError):
    def __init__(self, template: str) -> None:
        super().__init__(f"template '{template}' not found")
        self.template = template


class TemplateRenderError(DomainError):
    def __init__(self, template: str, reason: str) -> None:
        super().__init__(f"template '{template}' render error: {reason}")
        self.template = template
        self.reason = reason


class JobNotFoundError(DomainError):
    def __init__(self, job_id: str) -> None:
        super().__init__(f"job '{job_id}' not found")
        self.job_id = job_id


class JobNotReadyError(DomainError):
    def __init__(self, job_id: str) -> None:
        super().__init__(f"job '{job_id}' has no pod yet")
        self.job_id = job_id


class HashCollisionError(DomainError):
    def __init__(self, name: str) -> None:
        super().__init__(f"unrecoverable hash collision on job name '{name}'")
        self.name = name


class K8sBackendError(DomainError):
    def __init__(self, reason: str) -> None:
        super().__init__(f"kubernetes backend error: {reason}")
        self.reason = reason


class K8sTimeoutError(DomainError):
    def __init__(self, operation: str) -> None:
        super().__init__(f"kubernetes API timeout on '{operation}'")
        self.operation = operation
