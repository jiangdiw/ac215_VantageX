FROM python:3.12-slim

# uv (package manager) copied from its official image
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies first so this layer is cached until pyproject.toml / uv.lock change
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

# Application code last (changes most often)
COPY *.py ./

CMD ["python", "retrieve.py"]
