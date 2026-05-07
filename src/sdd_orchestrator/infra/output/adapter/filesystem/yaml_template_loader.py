from __future__ import annotations

from pathlib import Path
from typing import Any

import structlog
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError, TemplateNotFound

from sdd_orchestrator.domain.messages.errors import TemplateNotFoundError, TemplateRenderError
from sdd_orchestrator.infra.output.port.template_loader_port import TemplateLoaderPort

logger = structlog.get_logger(__name__)

_YAML_SUFFIXES = (".yaml", ".yml")


class YamlTemplateLoader(TemplateLoaderPort):
    def __init__(self, templates_dir: Path) -> None:
        self._templates_dir = templates_dir
        self._env = Environment(
            loader=FileSystemLoader(str(templates_dir)),
            undefined=StrictUndefined,
            autoescape=False,
            keep_trailing_newline=True,
        )
        self._index = self._build_index()
        logger.info(
            "[YamlTemplateLoader:__init__] - Templates indexed",
            templates_dir=str(templates_dir),
            count=len(self._index),
            names=sorted(self._index.keys()),
        )

    def _build_index(self) -> dict[str, str]:
        index: dict[str, str] = {}
        if not self._templates_dir.exists():
            return index
        for path in self._templates_dir.iterdir():
            if path.is_file() and path.suffix in _YAML_SUFFIXES:
                index[path.stem] = path.name
        return index

    def exists(self, name: str) -> bool:
        return name in self._index

    def render(self, name: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.exists(name):
            logger.warning("[YamlTemplateLoader:render] - Template not found", template=name)
            raise TemplateNotFoundError(name)
        filename = self._index[name]
        try:
            template = self._env.get_template(filename)
            rendered = template.render(**params)
        except TemplateNotFound as exc:
            raise TemplateNotFoundError(name) from exc
        except TemplateError as exc:
            logger.warning(
                "[YamlTemplateLoader:render] - Template render failure",
                template=name,
                reason=str(exc),
            )
            raise TemplateRenderError(name, str(exc)) from exc

        try:
            data = yaml.safe_load(rendered)
        except yaml.YAMLError as exc:
            raise TemplateRenderError(name, f"invalid YAML after render: {exc}") from exc

        if not isinstance(data, dict):
            raise TemplateRenderError(name, "rendered YAML must be a mapping")
        logger.debug("[YamlTemplateLoader:render] - Template rendered", template=name)
        return data
