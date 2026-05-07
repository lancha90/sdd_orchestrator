from __future__ import annotations

from pathlib import Path

import pytest

from sdd_orchestrator.domain.messages.errors import TemplateNotFoundError, TemplateRenderError
from sdd_orchestrator.infra.output.adapter.filesystem.yaml_template_loader import YamlTemplateLoader


@pytest.fixture()
def templates_dir(tmp_path: Path) -> Path:
    (tmp_path / "echo.yaml").write_text(
        """apiVersion: batch/v1
kind: Job
spec:
  template:
    spec:
      containers:
        - name: worker
          image: {{ image }}
          command: {{ command | tojson }}
""".strip()
    )
    return tmp_path


def test_renders_template(templates_dir: Path) -> None:
    loader = YamlTemplateLoader(templates_dir)
    rendered = loader.render("echo", {"image": "alpine:3.20", "command": ["echo", "hi"]})
    assert rendered["kind"] == "Job"
    assert rendered["spec"]["template"]["spec"]["containers"][0]["image"] == "alpine:3.20"
    assert rendered["spec"]["template"]["spec"]["containers"][0]["command"] == ["echo", "hi"]


def test_exists_reports_only_indexed_files(templates_dir: Path) -> None:
    loader = YamlTemplateLoader(templates_dir)
    assert loader.exists("echo")
    assert not loader.exists("missing")


def test_render_missing_raises(templates_dir: Path) -> None:
    loader = YamlTemplateLoader(templates_dir)
    with pytest.raises(TemplateNotFoundError):
        loader.render("missing", {})


def test_strict_undefined_raises_on_missing_param(templates_dir: Path) -> None:
    loader = YamlTemplateLoader(templates_dir)
    with pytest.raises(TemplateRenderError):
        loader.render("echo", {"command": ["echo"]})  # missing image
