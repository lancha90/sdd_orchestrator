from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class JobResponse(BaseModel):
    id: str
    name: str
    namespace: str
    template: str
    body_hash: str
    phase: str
    succeeded: int
    failed: int
    active: int
    created_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
