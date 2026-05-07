# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan
<!-- SPECKIT END -->

## Comandos

Gestión de dependencias y ejecución vía `uv` (Python 3.12, layout `src/`).

- Instalar deps (incluye dev): `uv sync`
- Servidor de desarrollo: `uv run uvicorn sdd_orchestrator.main:app --reload --port 8000`
  - Equivalente al script empaquetado: `uv run sdd-orchestrator`
- Tests:
  - Toda la suite: `uv run pytest`
  - Un solo archivo: `uv run pytest tests/integration/test_jobs_router.py`
  - Un solo test: `uv run pytest tests/integration/test_jobs_router.py::test_post_creates_job_returns_201`
  - Sólo unit / integración: `uv run pytest tests/unit` / `uv run pytest tests/integration`
- Lint y format: `uv run ruff check .` / `uv run ruff format .`
- Type check estricto: `uv run mypy` (configurado a `files = ["src"]`, `strict = true`)
- Docker: `docker build -t sdd-orchestrator .` (la imagen base es privada en ECR `public.ecr.aws/n1h4q5h3/monato-sdd`)

## Configuración runtime

`Settings` (Pydantic Settings) lee variables con prefijo `SDD_` y opcionalmente `.env`:

- `SDD_NAMESPACE` (default `default`) — namespace destino de los Jobs.
- `SDD_TEMPLATES_DIR` (default `templates`) — carpeta indexada al arranque para `YamlTemplateLoader`.
- `SDD_LOG_LEVEL` (default `INFO`).
- `SDD_KUBECONFIG_PATH` — opcional; si falta, primero se intenta `load_incluster_config()` y luego `load_kube_config()` por defecto.
- `SDD_LABEL_PREFIX` (default `sdd.io`) — prefijo de labels/annotations escritos en los Jobs (`<prefix>/template`, `<prefix>/body-hash-short`, `<prefix>/body-hash`).
- `SDD_REQUEST_TIMEOUT_CONNECT` (default `5.0`) — segundos para establecer conexión TCP/TLS con el API server de K8s en cada llamada.
- `SDD_REQUEST_TIMEOUT_READ` (default `30.0`) — segundos para esperar respuesta de cada llamada al API de K8s antes de devolver `504`.
- `SDD_TTL_DAYS` (default `7`, mínimo `1`) — TTL en días aplicado a `ttlSecondsAfterFinished` cuando el template no lo especifica. Inyectado en `K8sJobAdapter._build_body` para garantizar limpieza automática de Jobs terminados; los templates pueden seguir sobrescribiendo el valor per-job.

## Arquitectura

Arquitectura hexagonal estricta. La regla de dependencias es: `infra → usecase → domain`. El dominio nunca importa de `infra`.

```
src/sdd_orchestrator/
├── main.py                 # create_app() + ensamblaje de UseCases en lifespan
├── config.py               # Settings (pydantic-settings, prefijo SDD_)
├── logging_setup.py        # structlog con formato custom "TS LEVEL event [k=v, ...]"
├── domain/
│   ├── entities/job.py     # Job (dataclass frozen) + JobPhase
│   ├── dto/                # CreateJobCommand/Result, JobStatus, JobLogs
│   └── messages/errors.py  # DomainError + subclases (mapeadas a HTTP en error_handlers)
├── usecase/                # CreateJobUseCase, GetJobStatusUseCase, GetJobLogsUseCase
└── infra/
    ├── input/adapter/http/ # FastAPI router + schemas + DI + handlers de DomainError
    └── output/
        ├── port/           # JobRepositoryPort, TemplateLoaderPort (ABCs)
        └── adapter/
            ├── filesystem/yaml_template_loader.py
            └── k8s/        # client_factory (in-cluster→kubeconfig) + K8sJobAdapter
```

### Inyección de dependencias

`main.create_app()` construye los use cases en el `lifespan` y los guarda en `app.state.<name>_use_case`. `infra/input/adapter/http/dependencies.py` los expone vía `Depends(...)`. Para tests, `create_app(settings=..., use_cases=UseCases(...))` permite inyectar los fakes de `tests/fakes.py` (`FakeJobRepository`, `FakeTemplateLoader`) y saltarse la fábrica de clientes K8s.

### Idempotencia por body-hash (núcleo de `CreateJobUseCase`)

Esta es la pieza no obvia del proyecto:

1. El router serializa el body con `json.dumps(payload.model_dump(), sort_keys=True, separators=(",",":"))` para producir un `canonical_body` insensible al orden de claves.
2. `CreateJobUseCase.execute()` calcula `body_hash = sha256(canonical_body)`. **No se usa header `Idempotency-Key`** — la clave se deriva siempre del cuerpo canonicalizado.
3. El nombre del Job en K8s es `<template-sanitizado>-<body_hash[:16]>`. Si ya existe un Job con ese nombre y `body_hash` igual → respuesta `200 OK` con `reused=true`. Si existe pero el hash difiere → reintento con `body_hash[:32]` (mitigación de colisión de prefijo). Si tras el segundo intento sigue colisionando con un hash distinto → `HashCollisionError` (HTTP 500).
4. Hay manejo de carrera: si `create()` lanza `JobAlreadyExistsError` (409 de K8s), se relee y, si el hash coincide, se devuelve como reutilizado.
5. El nombre se trunca a 63 caracteres (DNS-1123) preservando el sufijo del hash.

### Templates

`YamlTemplateLoader` indexa al arranque todos los `.yaml`/`.yml` de `templates/` (sólo nivel raíz, no recursivo). El stem del archivo es el nombre lógico (p. ej. `templates/example-batch.yaml` → `template: "example-batch"`). Render con Jinja2 `StrictUndefined` (parámetros faltantes = error), luego `yaml.safe_load`. El YAML resultante debe ser un mapping; lo que está bajo `spec:` se inyecta tal cual en el Job de K8s, mientras `apiVersion`/`kind` tienen defaults `batch/v1` / `Job`.

### Mapeo de errores → HTTP

Definido en `infra/input/adapter/http/error_handlers.py`:

| `DomainError`            | HTTP | `error` body                |
| ------------------------ | ---- | --------------------------- |
| `TemplateNotFoundError`  | 404  | `template_not_found`        |
| `TemplateRenderError`    | 422  | `template_render_error`     |
| `JobNotFoundError`       | 404  | `job_not_found`             |
| `JobNotReadyError`       | 409  | `job_not_ready`             |
| `HashCollisionError`     | 500  | `hash_collision`            |
| `K8sBackendError`        | 502  | `k8s_backend_error`         |
| `K8sTimeoutError`        | 504  | `k8s_timeout`               |

### API

- `POST /v1/jobs` — `201` si crea, `200` si reutiliza por hash.
- `GET /v1/jobs/{job_id}` — estado.
- `GET /v1/jobs/{job_id}/logs` — logs del pod más reciente del Job (`label-selector: job-name=<id>`).
- `GET /healthz`.

## Convenciones del proyecto

- **Logs**: structlog configurado para emitir `TIMESTAMP LEVEL event [k=v, ...]`. Usar siempre el patrón `"[Clase:metodo] - Mensaje"` como `event` y pasar contexto como kwargs (no concatenar). Mensajes en inglés. Niveles: `INFO` negocio, `DEBUG` técnico, `WARN` errores controlados, `ERROR` errores no controlados.
- **Idempotencia**: la clave es siempre `sha256` del body canonicalizado. No introducir headers tipo `Idempotency-Key`.
- **Tipado**: mypy `strict`. Los DTOs y entidades del dominio son `@dataclass(frozen=True, slots=True)`. Mantener `from __future__ import annotations` en archivos nuevos.
- **Tests**: `asyncio_mode = "auto"`. Para integración HTTP se inyectan fakes vía `create_app(use_cases=...)` — no se levanta cluster K8s real. Los unit tests del use case prueban directamente `CreateJobUseCase` con `FakeJobRepository`/`FakeTemplateLoader`.
- **Adapter K8s**: las constantes `LABEL_TEMPLATE`, `LABEL_BODY_HASH_SHORT`, `ANNOTATION_BODY_HASH` viven en `k8s_job_adapter.py` y son la fuente de verdad — el use case y los fakes las importan desde ahí.