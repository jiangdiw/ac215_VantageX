FROM python:3.12-slim

# uv (package manager) copied from its official image
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/repo/src/crawl/.venv/bin:$PATH"

# crawl.py looks for <repo>/data via Path(__file__).parents[2], so keep the repo-like
# depth (/repo/src/crawl) or that line raises IndexError. DATA_DIR below overrides it.
WORKDIR /repo/src/crawl

# Dependencies first so this layer is cached until pyproject.toml / uv.lock change
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

# Application code last (changes most often). Tests are not copied.
COPY *.py ./
COPY adapters ./adapters
COPY schemas ./schemas

# crawl.py writes snapshots under DATA_DIR (mount the repo's ./data here).
# The Bluesky crawl needs no credentials (public AppView). Nothing secret is baked into the image.
ENV DATA_DIR=/data

ENTRYPOINT ["python", "bluesky_crawl.py"]
CMD ["--help"]
