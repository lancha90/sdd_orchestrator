from __future__ import annotations

import json

import structlog
from fastapi import APIRouter, Depends, Request, Response, status

from sdd_orchestrator.domain.dto.create_job import CreateJobCommand
from sdd_orchestrator.domain.entities.job import Job
from sdd_orchestrator.infra.input.adapter.http.dependency.dependencies import (
    get_create_job_use_case,
    get_job_logs_use_case,
    get_job_status_use_case,
)
from sdd_orchestrator.infra.input.adapter.http.request.create_job_request import (
    CreateJobRequest,
)
from sdd_orchestrator.infra.input.adapter.http.response.job_logs_response import (
    JobLogsResponse,
)
from sdd_orchestrator.infra.input.adapter.http.response.job_response import JobResponse
from sdd_orchestrator.usecase.create_job import CreateJobUseCase
from sdd_orchestrator.usecase.get_job_logs import GetJobLogsUseCase
from sdd_orchestrator.usecase.get_job_status import GetJobStatusUseCase

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/v1/jobs", tags=["jobs"])


@router.post(
    "",
    response_model=JobResponse,
    responses={
        200: {"model": JobResponse, "description": "Existing job reused via body hash."},
        201: {"model": JobResponse, "description": "Job created."},
        504: {"description": "Kubernetes API did not respond within the configured timeout."},
    },
)
async def create_job(
    payload: CreateJobRequest,
    request: Request,
    response: Response,
    use_case: CreateJobUseCase = Depends(get_create_job_use_case),
) -> JobResponse:
    canonical_body = json.dumps(payload.model_dump(), sort_keys=True, separators=(",", ":"))
    command = CreateJobCommand(
        template=payload.template,
        params=payload.params,
        canonical_body=canonical_body,
    )
    logger.debug("[jobs_router:create_job] - Received create request", template=payload.template)
    result = use_case.execute(command)
    response.status_code = status.HTTP_200_OK if result.reused else status.HTTP_201_CREATED
    return _job_to_response(result.job)


@router.get(
    "/{job_id}",
    response_model=JobResponse,
    responses={
        504: {"description": "Kubernetes API did not respond within the configured timeout."},
    },
)
async def get_job_status_endpoint(
    job_id: str,
    use_case: GetJobStatusUseCase = Depends(get_job_status_use_case),
) -> JobResponse:
    return _job_to_response(use_case.execute(job_id).job)


@router.get(
    "/{job_id}/logs",
    response_model=JobLogsResponse,
    responses={
        504: {"description": "Kubernetes API did not respond within the configured timeout."},
    },
)
async def get_job_logs_endpoint(
    job_id: str,
    use_case: GetJobLogsUseCase = Depends(get_job_logs_use_case),
) -> JobLogsResponse:
    logs = use_case.execute(job_id)
    return JobLogsResponse(job_id=logs.job_id, pod_name=logs.pod_name, content=logs.content)


def _job_to_response(job: Job) -> JobResponse:
    return JobResponse(
        id=job.id,
        name=job.name,
        namespace=job.namespace,
        template=job.template,
        body_hash=job.body_hash,
        phase=job.phase.value,
        succeeded=job.succeeded,
        failed=job.failed,
        active=job.active,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )
