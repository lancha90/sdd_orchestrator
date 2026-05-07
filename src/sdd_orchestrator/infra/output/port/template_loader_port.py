from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class TemplateLoaderPort(ABC):
    @abstractmethod
    def exists(self, name: str) -> bool:
        """Return True if a template with the given name is registered."""

    @abstractmethod
    def render(self, name: str, params: dict[str, Any]) -> dict[str, Any]:
        """Render the named template with the given params and return the resulting dict."""
