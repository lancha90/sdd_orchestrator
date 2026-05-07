from __future__ import annotations

import hashlib
import json

import pytest

from sdd_orchestrator.domain.dto.create_job import CreateJobCommand
from sdd_orchestrator.domain.messages.errors import HashCollisionError, TemplateNotFoundError
from sdd_orchestrator.usecase.create_job import CreateJobUseCase
from tests.fakes import FakeJobRepository, FakeTemplateLoader

NAMESPACE = "default"
LABEL_PREFIX = "sdd.io"


def _build_command(template: str = "example-batch", params: dict | None = None) -> CreateJobCommand:
    payload = {"template": template, "params": params or {"image": "alpine:3.20"}}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return CreateJobCommand(template=template, params=payload["params"], canonical_body=canonical)


def _build_use_case(repo: FakeJobRepository, templates: FakeTemplateLoader | None = None) -> CreateJobUseCase:
    loader = templates or FakeTemplateLoader({"example-batch": {"apiVersion": "batch/v1"}})
    return CreateJobUseCase(
        repository=repo,
        templates=loader,
        namespace=NAMESPACE,
        label_prefix=LABEL_PREFIX,
    )


def test_creates_new_job_when_none_exists() -> None:
    repo = FakeJobRepository(LABEL_PREFIX)
    use_case = _build_use_case(repo)

    result = use_case.execute(_build_command())

    assert result.reused is False
    assert repo.create_calls == 1
    assert result.job.template == "example-batch"
    expected_hash = hashlib.sha256(_build_command().canonical_body.encode()).hexdigest()
    assert result.job.body_hash == expected_hash
    assert result.job.name.startswith("example-batch-")


def test_reuses_existing_job_with_same_body() -> None:
    repo = FakeJobRepository(LABEL_PREFIX)
    use_case = _build_use_case(repo)

    first = use_case.execute(_build_command())
    second = use_case.execute(_build_command())

    assert first.reused is False
    assert second.reused is True
    assert first.job.name == second.job.name
    assert repo.create_calls == 1


def test_creates_distinct_job_when_params_change() -> None:
    repo = FakeJobRepository(LABEL_PREFIX)
    use_case = _build_use_case(repo)

    a = use_case.execute(_build_command(params={"image": "alpine:3.20"}))
    b = use_case.execute(_build_command(params={"image": "alpine:3.21"}))

    assert a.job.name != b.job.name
    assert repo.create_calls == 2


def test_template_not_found_raises() -> None:
    repo = FakeJobRepository(LABEL_PREFIX)
    use_case = _build_use_case(repo, FakeTemplateLoader({}))

    with pytest.raises(TemplateNotFoundError):
        use_case.execute(_build_command())


def test_recovers_from_create_race() -> None:
    """If two concurrent POSTs arrive, the loser must reuse the winner's job."""
    repo = FakeJobRepository(LABEL_PREFIX)
    use_case = _build_use_case(repo)

    cmd = _build_command()
    body_hash = hashlib.sha256(cmd.canonical_body.encode()).hexdigest()
    short = body_hash[:16]
    name = f"example-batch-{short}"

    original_create = repo.create
    state = {"injected": False}

    def racing_create(**kwargs):  # type: ignore[no-untyped-def]
        if not state["injected"]:
            state["injected"] = True
            original_create(
                name=kwargs["name"],
                namespace=kwargs["namespace"],
                spec=kwargs["spec"],
                labels=kwargs["labels"],
                annotations=kwargs["annotations"],
            )
        return original_create(**kwargs)

    repo.create = racing_create  # type: ignore[method-assign]
    result = use_case.execute(cmd)

    assert result.reused is True
    assert result.job.name == name
    assert result.job.body_hash == body_hash


def test_hash_collision_raises_after_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the existing job at both hash lengths has a different body_hash, raise."""
    from sdd_orchestrator.usecase import create_job as cj_module

    repo = FakeJobRepository(LABEL_PREFIX)
    use_case = _build_use_case(repo)

    cmd = _build_command()
    body_hash = hashlib.sha256(cmd.canonical_body.encode()).hexdigest()

    # Pre-seed both candidate names with the WRONG body hash to simulate a collision.
    for hash_len in (cj_module._INITIAL_HASH_LEN, cj_module._FALLBACK_HASH_LEN):
        short = body_hash[:hash_len]
        name = f"example-batch-{short}"
        from datetime import UTC, datetime

        from sdd_orchestrator.domain.entities.job import Job, JobPhase

        repo.insert(
            Job(
                id=name,
                name=name,
                namespace=NAMESPACE,
                template="example-batch",
                body_hash="different-hash",
                phase=JobPhase.PENDING,
                params={},
                created_at=datetime.now(tz=UTC),
                started_at=None,
                completed_at=None,
                succeeded=0,
                failed=0,
                active=0,
            )
        )

    with pytest.raises(HashCollisionError):
        use_case.execute(cmd)
