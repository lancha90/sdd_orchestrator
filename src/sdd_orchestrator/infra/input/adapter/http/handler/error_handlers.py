from __future__ import annotations

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from sdd_orchestrator.domain.messages.errors import (
    HashCollisionError,
    JobNotFoundError,
    JobNotReadyError,
    K8sBackendError,
    K8sTimeoutError,
    TemplateNotFoundError,
    TemplateRenderError,
)

logger = structlog.get_logger(__name__)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(TemplateNotFoundError)
    async def _template_not_found(_: Request, exc: TemplateNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"error": "template_not_found", "detail": str(exc)},
        )

    @app.exception_handler(TemplateRenderError)
    async def _template_render(_: Request, exc: TemplateRenderError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": "template_render_error", "detail": str(exc)},
        )

    @app.exception_handler(JobNotFoundError)
    async def _job_not_found(_: Request, exc: JobNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"error": "job_not_found", "detail": str(exc)},
        )

    @app.exception_handler(JobNotReadyError)
    async def _job_not_ready(_: Request, exc: JobNotReadyError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={"error": "job_not_ready", "detail": str(exc)},
        )

    @app.exception_handler(HashCollisionError)
    async def _hash_collision(_: Request, exc: HashCollisionError) -> JSONResponse:
        logger.error("[error_handlers:hash_collision] - Unrecoverable hash collision", name=exc.name)
        return JSONResponse(
            status_code=500,
            content={"error": "hash_collision", "detail": str(exc)},
        )

    @app.exception_handler(K8sBackendError)
    async def _k8s_backend(_: Request, exc: K8sBackendError) -> JSONResponse:
        logger.error("[error_handlers:k8s_backend] - Kubernetes backend error", reason=exc.reason)
        return JSONResponse(
            status_code=502,
            content={"error": "k8s_backend_error", "detail": str(exc)},
        )

    @app.exception_handler(K8sTimeoutError)
    async def _k8s_timeout(_: Request, exc: K8sTimeoutError) -> JSONResponse:
        logger.error(
            "[error_handlers:k8s_timeout] - Kubernetes API timeout",
            operation=exc.operation,
        )
        return JSONResponse(
            status_code=504,
            content={"error": "k8s_timeout", "detail": str(exc)},
        )
