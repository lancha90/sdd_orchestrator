from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SDD_",
        env_file=".env",
        extra="ignore",
    )

    namespace: str = Field(default="sdd")
    templates_dir: Path = Field(default=Path("templates"))
    log_level: str = Field(default="INFO")
    kubeconfig_path: str | None = Field(default=None)
    label_prefix: str = Field(default="sdd.io")
    request_timeout_connect: float = Field(default=5.0, ge=0.1)
    request_timeout_read: float = Field(default=30.0, ge=0.1)
    ttl_days: int = Field(default=7, ge=1)


def load_settings() -> Settings:
    return Settings()
