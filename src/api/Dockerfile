FROM python:3.12-slim

# uv (package manager) copied from its official image
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    ANONYMIZED_TELEMETRY=False \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies first so this layer is cached until pyproject.toml / uv.lock change (CPU-only torch)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app

EXPOSE 8080
# The embedding model downloads on first start into /root/.cache/huggingface (mount a volume to keep it).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
