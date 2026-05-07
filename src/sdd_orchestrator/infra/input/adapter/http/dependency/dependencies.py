from __future__ import annotations

from fastapi import Request

from sdd_orchestrator.usecase.create_job import CreateJobUseCase
from sdd_orchestrator.usecase.get_job_logs import GetJobLogsUseCase
from sdd_orchestrator.usecase.get_job_status import GetJobStatusUseCase


def get_create_job_use_case(request: Request) -> CreateJobUseCase:
    return request.app.state.create_job_use_case  # type: ignore[no-any-return]


def get_job_status_use_case(request: Request) -> GetJobStatusUseCase:
    return request.app.state.get_job_status_use_case  # type: ignore[no-any-return]


def get_job_logs_use_case(request: Request) -> GetJobLogsUseCase:
    return request.app.state.get_job_logs_use_case  # type: ignore[no-any-return]
