from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class JobLogs:
    job_id: str
    pod_name: str
    content: str
