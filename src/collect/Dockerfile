FROM python:3.12-slim

# uv (package manager) copied from its official image
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies first so this layer is cached until pyproject.toml / uv.lock change.
# The collector itself uses only the standard library; the `gcs` extra is for gs:// stores.
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --extra gcs --no-install-project

# Application code last. Tests are not copied.
COPY collect ./collect

# Where data goes: a folder (mount ./data here) or gs://bucket/prefix. No secrets are baked in:
# GITHUB_TOKEN, BSKY_IDENTIFIER, BSKY_APP_PASSWORD, COLLECT_CONTACT arrive as environment variables.
ENV COLLECT_STORE=/data/trends_store

ENTRYPOINT ["python", "-m", "collect"]
CMD ["--help"]
