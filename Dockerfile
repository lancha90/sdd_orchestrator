FROM public.ecr.aws/n1h4q5h3/monato-sdd

WORKDIR /app

COPY pyproject.toml uv.lock* ./
COPY src ./src
COPY templates ./templates

RUN uv sync --frozen --no-dev || uv sync --no-dev

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SDD_TEMPLATES_DIR=/app/templates

EXPOSE 8000

CMD ["uv", "run", "uvicorn", "sdd_orchestrator.main:app", "--host", "0.0.0.0", "--port", "8000"]
