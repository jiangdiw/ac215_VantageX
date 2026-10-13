#!/bin/bash
# Startup script for the VM vantagex-ml (Debian 12). Runs on every boot; idempotent.
set -euo pipefail
B=/var/lib/vantagex
META=http://metadata.google.internal/computeMetadata/v1/instance/attributes
meta() { curl -sf -H "Metadata-Flavor: Google" "$META/$1"; }

mkdir -p "$B/chroma" "$B/hf_cache" "$B/data" "$B/outputs"
if ! command -v docker-compose >/dev/null; then
  apt-get update -y
  apt-get install -y docker.io docker-compose
  systemctl enable --now docker
fi
gcloud auth configure-docker us-central1-docker.pkg.dev --quiet

meta vantagex-compose > "$B/compose.yaml"
KEY=$(gcloud secrets versions access latest --secret=vantagex-anthropic-api-key 2>/dev/null || true)
umask 077
cat > "$B/.env" <<ENV
API_TAG=$(meta api-tag)
INGEST_TAG=$(meta ingest-tag)
ANTHROPIC_API_KEY=${KEY}
ENV

cd "$B"
docker-compose --env-file .env -f compose.yaml pull chroma api
docker-compose --env-file .env -f compose.yaml up -d chroma api
