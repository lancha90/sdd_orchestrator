from __future__ import annotations

import hashlib
import re

import structlog

from sdd_orchestrator.domain.dto.create_job import CreateJobCommand, CreateJobResult
from sdd_orchestrator.domain.messages.errors import (
    HashCollisionError,
    TemplateNotFoundError,
)
from sdd_orchestrator.infra.output.adapter.k8s.k8s_job_adapter import (
    ANNOTATION_BODY_HASH,
    LABEL_BODY_HASH_SHORT,
    LABEL_TEMPLATE,
)
from sdd_orchestrator.infra.output.port.job_repository_port import (
    JobAlreadyExistsError,
    JobRepositoryPort,
)
from sdd_orchestrator.infra.output.port.template_loader_port import TemplateLoaderPort

logger = structlog.get_logger(__name__)

_DNS_1123 = re.compile(r"[^a-z0-9-]")
_INITIAL_HASH_LEN = 16
_FALLBACK_HASH_LEN = 32
_MAX_NAME_LEN = 63


class CreateJobUseCase:
    def __init__(
        self,
        *,
        repository: JobRepositoryPort,
        templates: TemplateLoaderPort,
        namespace: str,
        label_prefix: str,
    ) -> None:
        self._repository = repository
        self._templates = templates
        self._namespace = namespace
        self._label_prefix = label_prefix

    def execute(self, command: CreateJobCommand) -> CreateJobResult:
        if not self._templates.exists(command.template):
            raise TemplateNotFoundError(command.template)

        body_hash = hashlib.sha256(command.canonical_body.encode("utf-8")).hexdigest()
        rendered = self._templates.render(command.template, command.params)

        for hash_len in (_INITIAL_HASH_LEN, _FALLBACK_HASH_LEN):
            short = body_hash[:hash_len]
            name = self._build_name(command.template, short)

            existing = self._repository.get_by_name(name=name, namespace=self._namespace)
            if existing is not None:
                if existing.body_hash == body_hash:
                    logger.info(
                        "[CreateJobUseCase:execute] - Job reused via body hash",
                        name=name,
                        template=command.template,
                    )
                    return CreateJobResult(job=existing, reused=True)
                logger.warning(
                    "[CreateJobUseCase:execute] - Job name collision, retrying with longer hash",
                    name=name,
                    expected_hash=body_hash,
                    actual_hash=existing.body_hash,
                )
                continue

            labels = {
                self._label(LABEL_TEMPLATE): command.template,
                self._label(LABEL_BODY_HASH_SHORT): short,
            }
            annotations = {self._label(ANNOTATION_BODY_HASH): body_hash}
            try:
                created = self._repository.create(
                    name=name,
                    namespace=self._namespace,
                    spec=rendered,
                    labels=labels,
                    annotations=annotations,
                )
            except JobAlreadyExistsError:
                race = self._repository.get_by_name(name=name, namespace=self._namespace)
                if race is not None and race.body_hash == body_hash:
                    logger.info(
                        "[CreateJobUseCase:execute] - Job reused after create race",
                        name=name,
                    )
                    return CreateJobResult(job=race, reused=True)
                logger.warning(
                    "[CreateJobUseCase:execute] - Race produced collision, retrying",
                    name=name,
                )
                continue

            logger.info(
                "[CreateJobUseCase:execute] - Job created",
                name=name,
                template=command.template,
            )
            return CreateJobResult(job=created, reused=False)

        raise HashCollisionError(name)

    def _label(self, key: str) -> str:
        return f"{self._label_prefix}/{key}"

    def _build_name(self, template: str, short_hash: str) -> str:
        sanitized = _DNS_1123.sub("-", template.lower()).strip("-") or "job"
        candidate = f"{sanitized}-{short_hash}"
        if len(candidate) <= _MAX_NAME_LEN:
            return candidate
        keep = _MAX_NAME_LEN - len(short_hash) - 1
        return f"{sanitized[:keep]}-{short_hash}"
