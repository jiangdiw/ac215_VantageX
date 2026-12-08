#!/bin/bash
# Publish the peer snapshot's format stats (the overview's format card) to the bucket, versioned by snapshot:
#   gs://vantagex-ac215-data/peers/<snapshot>/format_stats.json
# Reads posts_flat.jsonl straight from the DVC remote (the bucket is the source of truth), computes aggregates only
# (src/ingest/format_stats.py, no post text) and uploads them. The ML API serves the file of the snapshot it has
# loaded (GET /stats/formats), so the card always matches the peer index.
# Usage (repo root):  deploy/vm/peer-stats.sh 20261128-bluesky-api
# Called by deploy/vm/load-snapshot.sh; run it alone to recompute an existing snapshot. Needs python3 and gcloud.
set -euo pipefail
SNAPSHOT=${1:?usage: peer-stats.sh <snapshot>}
BUCKET=${BUCKET:-gs://vantagex-ac215-data}
DEST="$BUCKET/peers/$SNAPSHOT/format_stats.json"

# The snapshot's pointer (in git) names the DVC directory manifest; the manifest names posts_flat.jsonl's object.
DIR_MD5=$(sed -n 's/^- md5: \(.*\)\.dir$/\1/p' "data/canonical-$SNAPSHOT.dvc")
FILE_MD5=$(gcloud storage cat "$BUCKET/dvc_store/files/md5/${DIR_MD5:0:2}/${DIR_MD5:2}.dir" | python3 -c '
import json, sys
print(next(e["md5"] for e in json.load(sys.stdin) if e["relpath"] == "posts_flat.jsonl"))')

TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
gcloud storage cp "$BUCKET/dvc_store/files/md5/${FILE_MD5:0:2}/${FILE_MD5:2}" "$TMP/posts_flat.jsonl"
python3 src/ingest/format_stats.py "$TMP/posts_flat.jsonl" --data-version "$SNAPSHOT" -o "$TMP/format_stats.json"
gcloud storage cp "$TMP/format_stats.json" "$DEST"
echo "[peer-stats] $SNAPSHOT -> $DEST"
