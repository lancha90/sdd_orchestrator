# sdd-orchestrator

FastAPI service that launches Kubernetes Jobs from predefined YAML templates. Idempotency is derived from the request body, not from a client-supplied header.

## Highlights

- **Hexagonal architecture** — strict `infra → usecase → domain` dependency rule. The domain has no knowledge of Kubernetes, FastAPI or the filesystem.
- **Body-hash idempotency** — the request body is canonicalized (`json.dumps(..., sort_keys=True)`) and a `sha256` of the canonical bytes is used to derive the Job name. Replaying the exact same body returns the existing Job (`200 OK`, `reused=true`) instead of creating a new one.
- **Template-driven Jobs** — Jinja2 templates rendered with `StrictUndefined`, then loaded as YAML. A template's `spec` block is injected verbatim into the Kubernetes Job, while `apiVersion`/`kind` default to `batch/v1` / `Job`.
- **Automatic cleanup** — `ttlSecondsAfterFinished` is injected by the adapter when the template does not specify one (configurable via `SDD_TTL_DAYS`).
- **Strict typing** — `mypy --strict` over the whole `src/` tree; DTOs and entities are frozen `@dataclass(slots=True)`.

## Requirements

- Python 3.12
- [`uv`](https://docs.astral.sh/uv/) for dependency management
- A reachable Kubernetes API (in-cluster service account or local `kubeconfig`)

## Quick start

```bash
# Install dependencies (including dev group)
uv sync

# Run the development server
uv run uvicorn sdd_orchestrator.main:app --reload --port 8000
# equivalent to:
uv run sdd-orchestrator
```

The service exposes its OpenAPI schema at `http://127.0.0.1:8000/docs`.

## Configuration

All settings are read from environment variables with the `SDD_` prefix (a local `.env` file is also supported).

| Variable                        | Default     | Purpose                                                                                       |
| ------------------------------- | ----------- | --------------------------------------------------------------------------------------------- |
| `SDD_NAMESPACE`                 | `default`   | Target Kubernetes namespace for Jobs.                                                         |
| `SDD_TEMPLATES_DIR`             | `templates` | Directory scanned at startup for `*.yaml` / `*.yml` templates (top level only).               |
| `SDD_LOG_LEVEL`                 | `INFO`      | Log level for the structlog pipeline.                                                         |
| `SDD_KUBECONFIG_PATH`           | _(unset)_   | Optional kubeconfig path. If absent, in-cluster config is tried first, then the default file. |
| `SDD_LABEL_PREFIX`              | `sdd.io`    | Prefix for labels/annotations written on every Job.                                           |
| `SDD_REQUEST_TIMEOUT_CONNECT`   | `5.0`       | TCP/TLS connect timeout (seconds) for each call to the Kubernetes API.                        |
| `SDD_REQUEST_TIMEOUT_READ`      | `30.0`      | Read timeout (seconds) for each call to the Kubernetes API. On timeout the API returns `504`. |
| `SDD_TTL_DAYS`                  | `7`         | Default `ttlSecondsAfterFinished` (in days) injected when the template does not set one.      |

## API

| Method | Path                       | Description                                                                                |
| ------ | -------------------------- | ------------------------------------------------------------------------------------------ |
| POST   | `/v1/jobs`                 | Render a template and create a Job. `201` on create, `200` on idempotent reuse.            |
| GET    | `/v1/jobs/{job_id}`        | Return the current phase/status of a Job.                                                  |
| GET    | `/v1/jobs/{job_id}/logs`   | Stream the logs of the most recent pod for a Job (`label-selector: job-name=<job_id>`).    |
| GET    | `/healthz`                 | Liveness probe.                                                                            |

### Example: creating a Job

`templates/example-batch.yaml`:

```yaml
apiVersion: batch/v1
kind: Job
spec:
  backoffLimit: {{ backoff_limit | default(0) }}
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: worker
          image: {{ image }}
          command: {{ command | tojson }}
```

Request:

```bash
curl -X POST http://127.0.0.1:8000/v1/jobs \
  -H 'Content-Type: application/json' \
  -d '{
        "template": "example-batch",
        "parameters": {
          "image": "alpine:3.20",
          "command": ["sh", "-c", "echo hello"]
        }
      }'
```

Replaying the exact same body returns the previously created Job with `reused: true`.

### Error mapping

Domain errors are translated to HTTP responses by `infra/input/adapter/http/error_handlers.py`:

| Domain error              | HTTP | `error` body            |
| ------------------------- | ---- | ----------------------- |
| `TemplateNotFoundError`   | 404  | `template_not_found`    |
| `TemplateRenderError`     | 422  | `template_render_error` |
| `JobNotFoundError`        | 404  | `job_not_found`         |
| `JobNotReadyError`        | 409  | `job_not_ready`         |
| `HashCollisionError`      | 500  | `hash_collision`        |
| `K8sBackendError`         | 502  | `k8s_backend_error`     |
| `K8sTimeoutError`         | 504  | `k8s_timeout`           |

## Architecture

```
src/sdd_orchestrator/
├── main.py                  # create_app() + use case wiring in lifespan
├── config.py                # Settings (pydantic-settings, SDD_ prefix)
├── logging_setup.py         # structlog: "TS LEVEL event [k=v, ...]"
├── domain/
│   ├── entities/job.py      # Job (frozen dataclass) + JobPhase
│   ├── dto/                 # CreateJobCommand/Result, JobStatus, JobLogs
│   └── messages/errors.py   # DomainError + subclasses
├── usecase/                 # CreateJobUseCase, GetJobStatusUseCase, GetJobLogsUseCase
└── infra/
    ├── input/adapter/http/  # FastAPI router + schemas + DI + error handlers
    └── output/
        ├── port/            # JobRepositoryPort, TemplateLoaderPort (ABCs)
        └── adapter/
            ├── filesystem/yaml_template_loader.py
            └── k8s/         # client_factory + K8sJobAdapter
```

### Idempotency in detail

1. The HTTP layer canonicalizes the body: `json.dumps(payload.model_dump(), sort_keys=True, separators=(",", ":"))`.
2. `CreateJobUseCase.execute()` computes `body_hash = sha256(canonical_body)`.
3. The Job name is `<sanitized-template>-<body_hash[:16]>`. If a Job with that name already exists and its stored hash matches, the existing Job is returned. If the hash differs, a second attempt with `body_hash[:32]` mitigates prefix collisions; a remaining mismatch raises `HashCollisionError` (HTTP `500`).
4. Race conditions are handled: if `create()` raises `JobAlreadyExistsError` (Kubernetes `409`), the Job is re-read and reused on hash match.
5. The final name is truncated to 63 characters (DNS-1123) while preserving the hash suffix.

## Development

```bash
# Run the full test suite
uv run pytest

# Single file / single test
uv run pytest tests/integration/test_jobs_router.py
uv run pytest tests/integration/test_jobs_router.py::test_post_creates_job_returns_201

# Lint and format
uv run ruff check .
uv run ruff format .

# Strict type check
uv run mypy
```

Integration tests inject fakes (`FakeJobRepository`, `FakeTemplateLoader`) via `create_app(use_cases=...)`, so no real Kubernetes cluster is required.

## Docker

```bash
docker build -t sdd-orchestrator .
docker run --rm -p 8000:8000 \
  -e SDD_KUBECONFIG_PATH=/root/.kube/config \
  -v ~/.kube/config:/root/.kube/config:ro \
  sdd-orchestrator
```

## Conventions

- **Logs** — structlog emits `TIMESTAMP LEVEL event [k=v, ...]`. Use `"[Class:method] - Message"` as the `event` and pass context as kwargs. Levels: `INFO` for business events, `DEBUG` for technical detail, `WARN` for handled errors, `ERROR` for unhandled errors.
- **Idempotency** — always derived from the SHA-256 of the canonicalized body. Do not introduce client-side `Idempotency-Key` headers.
- **Typing** — `mypy --strict`. New files start with `from __future__ import annotations`. Domain DTOs and entities are `@dataclass(frozen=True, slots=True)`.
- **K8s adapter constants** — `LABEL_TEMPLATE`, `LABEL_BODY_HASH_SHORT` and `ANNOTATION_BODY_HASH` live in `k8s_job_adapter.py` and are the single source of truth.
