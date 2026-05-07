from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CreateJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template: str = Field(
        min_length=1,
        description="Name of the registered job template (without extension).",
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description="Parameters passed to the template.",
    )
