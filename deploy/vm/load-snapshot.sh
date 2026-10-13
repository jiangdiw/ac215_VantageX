#!/bin/bash
# Load a DVC data snapshot into the VM's Chroma index: copies posts_flat.jsonl from the DVC remote in GCS
# to the VM and runs the ingest container, then restarts the API so it reports the new data version.
# Usage (repo root, after `make data-pull`):  deploy/vm/load-snapshot.sh 20261012-pilot-backfill
set -euo pipefail
SNAPSHOT=${1:?usage: load-snapshot.sh <snapshot>}
VM=${VM:-vantagex-ml}; ZONE=${ZONE:-us-central1-a}
DIR_MD5=$(sed -n 's/^- md5: \(.*\)\.dir$/\1/p' data/canonical.dvc)
FILE_MD5=$(python3 -c "import json,sys; d=json.load(open('.dvc/cache/files/md5/$DIR_MD5'[:0]+'.dvc/cache/files/md5/${DIR_MD5:0:2}/${DIR_MD5:2}.dir')); print(next(e['md5'] for e in d if e['relpath']=='$SNAPSHOT/posts_flat.jsonl'))")
SRC="gs://vantagex-ac215-data/dvc_store/files/md5/${FILE_MD5:0:2}/${FILE_MD5:2}"
echo "[load] $SNAPSHOT: $SRC -> $VM"
gcloud compute ssh "$VM" --zone "$ZONE" --command "set -e
  sudo mkdir -p /var/lib/vantagex/data/$SNAPSHOT
  sudo gcloud storage cp '$SRC' /var/lib/vantagex/data/$SNAPSHOT/posts_flat.jsonl
  cd /var/lib/vantagex
  sudo SNAPSHOT=$SNAPSHOT docker-compose --env-file .env -f compose.yaml pull ingest
  sudo SNAPSHOT=$SNAPSHOT docker-compose --env-file .env -f compose.yaml run --rm ingest
  sudo docker-compose --env-file .env -f compose.yaml restart api"
