FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /uvx /bin/

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml README.md ./
COPY backend/ ./backend/
COPY synthetic_gen/ ./synthetic_gen/
COPY evals/ ./evals/
COPY data/sanctions/ ./data/sanctions/
COPY data/policies/ ./data/policies/

RUN uv sync --no-dev --no-install-project \
    && uv run --no-sync python -m synthetic_gen.generate_dataset --count 36 --seed 42 --output-dir /app/data/synthetic

EXPOSE 8000

CMD ["uv", "run", "--no-sync", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
