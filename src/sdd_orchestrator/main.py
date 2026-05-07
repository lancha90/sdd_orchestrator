from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import structlog
from fastapi import FastAPI

from sdd_orchestrator.config import Settings, load_settings
from sdd_orchestrator.infra.input.adapter.http.handler.error_handlers import (
    register_error_handlers,
)
from sdd_orchestrator.infra.input.adapter.http.router.jobs_router import (
    router as jobs_router,
)
from sdd_orchestrator.infra.output.adapter.filesystem.yaml_template_loader import YamlTemplateLoader
from sdd_orchestrator.infra.output.adapter.k8s.client_factory import K8sClientFactory
from sdd_orchestrator.infra.output.adapter.k8s.k8s_job_adapter import (
    SECONDS_PER_DAY,
    K8sJobAdapter,
)
from sdd_orchestrator.logging_setup import configure_logging
from sdd_orchestrator.usecase.create_job import CreateJobUseCase
from sdd_orchestrator.usecase.get_job_logs import GetJobLogsUseCase
from sdd_orchestrator.usecase.get_job_status import GetJobStatusUseCase

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class UseCases:
    create_job: CreateJobUseCase
    get_job_status: GetJobStatusUseCase
    get_job_logs: GetJobLogsUseCase


def build_use_cases(settings: Settings) -> UseCases:
    clients = K8sClientFactory.build(settings.kubeconfig_path)
    repository = K8sJobAdapter(
        clients=clients,
        label_prefix=settings.label_prefix,
        request_timeout=(settings.request_timeout_connect, settings.request_timeout_read),
        default_ttl_seconds=settings.ttl_days * SECONDS_PER_DAY,
    )
    templates = YamlTemplateLoader(settings.templates_dir)
    return UseCases(
        create_job=CreateJobUseCase(
            repository=repository,
            templates=templates,
            namespace=settings.namespace,
            label_prefix=settings.label_prefix,
        ),
        get_job_status=GetJobStatusUseCase(repository=repository, namespace=settings.namespace),
        get_job_logs=GetJobLogsUseCase(repository=repository, namespace=settings.namespace),
    )


def create_app(
    settings: Settings | None = None,
    use_cases: UseCases | None = None,
) -> FastAPI:
    effective_settings = settings or load_settings()
    configure_logging(effective_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "[main:lifespan] - Starting application",
            namespace=effective_settings.namespace,
            templates_dir=str(effective_settings.templates_dir),
        )
        if not hasattr(app.state, "create_job_use_case"):
            built = build_use_cases(effective_settings)
            app.state.create_job_use_case = built.create_job
            app.state.get_job_status_use_case = built.get_job_status
            app.state.get_job_logs_use_case = built.get_job_logs
        try:
            yield
        finally:
            logger.info("[main:lifespan] - Shutting down application")

    app = FastAPI(
        title="SDD Orchestrator",
        description="Launches Kubernetes Jobs from predefined templates with body-hash idempotency.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.include_router(jobs_router)
    register_error_handlers(app)

    if use_cases is not None:
        app.state.create_job_use_case = use_cases.create_job
        app.state.get_job_status_use_case = use_cases.get_job_status
        app.state.get_job_logs_use_case = use_cases.get_job_logs

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


def run() -> None:
    import uvicorn

    print("[main:run] - Starting SDD Orchestrator")
    uvicorn.run("sdd_orchestrator.main:app", host="0.0.0.0", port=8000)


app = create_app()
