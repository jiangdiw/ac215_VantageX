#!/bin/bash
# Load a DVC data snapshot into the VM's Chroma index: copies posts_flat.jsonl from the DVC remote in GCS
# to the VM and runs the ingest container, then restarts the API so it reports the new data version.
# Afterwards it computes the overview's format stats for the same snapshot (src/ingest/format_stats.py, aggregates
# only) and uploads them to $FORMAT_STATS_URI, which the web app reads at runtime: no commit or redeploy needed.
# Usage (repo root, after `make data-pull`):  deploy/vm/load-snapshot.sh 20261128-bluesky-api
# Set RESET=1 to replace the index (drop the old vectors first) instead of adding to it.
set -euo pipefail
SNAPSHOT=${1:?usage: load-snapshot.sh <snapshot>}
VM=${VM:-vantagex-ml}; ZONE=${ZONE:-us-central1-a}
RESET=${RESET:-0}
FORMAT_STATS_URI=${FORMAT_STATS_URI:-gs://vantagex-ac215-data/stats/formats/latest.json}
# Each snapshot has its own pointer: data/canonical-<snapshot>.dvc
DIR_MD5=$(sed -n 's/^- md5: \(.*\)\.dir$/\1/p' "data/canonical-$SNAPSHOT.dvc")
FILE_MD5=$(python3 - "$DIR_MD5" "$SNAPSHOT" <<'PY'
import json, sys
dir_md5, snapshot = sys.argv[1], sys.argv[2]
entries = json.load(open(f".dvc/cache/files/md5/{dir_md5[:2]}/{dir_md5[2:]}.dir"))
print(next(e["md5"] for e in entries if e["relpath"] == "posts_flat.jsonl"))  # per-snapshot pointer: paths are relative to the snapshot folder
PY
)
SRC="gs://vantagex-ac215-data/dvc_store/files/md5/${FILE_MD5:0:2}/${FILE_MD5:2}"
echo "[load] $SNAPSHOT: $SRC -> $VM"
gcloud compute ssh "$VM" --zone "$ZONE" --command "set -e
  sudo mkdir -p /var/lib/vantagex/data/$SNAPSHOT
  sudo gcloud storage cp '$SRC' /var/lib/vantagex/data/$SNAPSHOT/posts_flat.jsonl
  cd /var/lib/vantagex
  sudo SNAPSHOT=$SNAPSHOT docker-compose --env-file .env -f compose.yaml pull ingest
  sudo RESET_COLLECTION=$RESET SNAPSHOT=$SNAPSHOT docker-compose --env-file .env -f compose.yaml run --rm ingest
  sudo docker-compose --env-file .env -f compose.yaml restart api"

# Format card: stream the same posts_flat.jsonl from GCS, compute aggregates locally, keep a per-snapshot copy
# next to latest.json. Needs only python3 (format_stats.py is stdlib) and the operator's gcloud credentials.
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
gcloud storage cp "$SRC" "$TMP/posts_flat.jsonl"
python3 src/ingest/format_stats.py "$TMP/posts_flat.jsonl" --data-version "$SNAPSHOT" -o "$TMP/format_stats.json"
gcloud storage cp "$TMP/format_stats.json" "${FORMAT_STATS_URI%/*}/$SNAPSHOT.json"
gcloud storage cp "$TMP/format_stats.json" "$FORMAT_STATS_URI"
echo "[load] format stats -> $FORMAT_STATS_URI (the web app picks them up within an hour)"
