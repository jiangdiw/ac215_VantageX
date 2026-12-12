# Trend model image: features, training, scoring (python -m trends ...). Used by the Vertex AI custom job, the
# Vertex AI pipeline and the Cloud Run Job trends-retrain (python vertex/retrain.py, which submits the pipeline).
# Build context is src/ (the collector's cleaning rules are copied in):
#   gcloud builds submit src --config src/trends/cloudbuild.yaml --substitutions=_TAG=$(git rev-parse --short HEAD)
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app:/app/collect_pkg \
    WANDB_DIR=/tmp

WORKDIR /app

COPY trends/pyproject.toml trends/uv.lock ./
# The pipeline group (kfp, google-cloud-aiplatform) is what vertex/retrain.py needs to compile and submit the pipeline.
RUN uv sync --frozen --no-dev --no-install-project --extra gcs --extra track --group pipeline

COPY collect/collect ./collect_pkg/collect
COPY trends/trends ./trends
COPY trends/vertex/run_all.sh ./run_all.sh
COPY trends/vertex/pipeline.py trends/vertex/submit.py trends/vertex/retrain.py ./vertex/

ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=$GIT_COMMIT

ENTRYPOINT ["python", "-m", "trends"]
