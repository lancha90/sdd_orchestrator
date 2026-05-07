from __future__ import annotations

from pydantic import BaseModel


class JobLogsResponse(BaseModel):
    job_id: str
    pod_name: str
    content: str
