#!/bin/bash
# Deploys the trend-data collector as Cloud Run Jobs + Cloud Scheduler. NOT YET RUN: read it, then run it step by step.
#   - collect-daily    every day      -> `daily` (all five sources)
#   - collect-freeze   every Monday   -> `freeze` (new immutable data version, through the Sunday just ended)
#   - collect-check    every day      -> `check` (exits 1 if a source is stale => job shows as failed => alert on it)
#   - collect-backfill manual         -> gcloud run jobs execute collect-backfill --args=backfill,--source,arxiv
# Data goes to gs://$BUCKET/trends/ ; secrets come from Secret Manager. Usage: deploy/collect/deploy.sh [build|infra|jobs|schedule]
set -euo pipefail
PROJECT=${PROJECT:-vantagex-ac-215}; REGION=${REGION:-us-central1}
BUCKET=${BUCKET:-vantagex-ac215-data}; PREFIX=${PREFIX:-trends}
REPO=$REGION-docker.pkg.dev/$PROJECT/vantagex
IMAGE=$REPO/collect:latest
SA_NAME=vantagex-collect; SA=$SA_NAME@$PROJECT.iam.gserviceaccount.com
SCHED_SA_NAME=vantagex-collect-scheduler; SCHED_SA=$SCHED_SA_NAME@$PROJECT.iam.gserviceaccount.com
CONTACT=${COLLECT_CONTACT:?set COLLECT_CONTACT to an email address (put in the User-Agent so API owners can reach us)}
STEP=${1:-all}

build() {
  gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
  docker build --platform linux/amd64 -t "$IMAGE" src/collect
  docker push "$IMAGE"
}

infra() {
  # Least privilege: a service account that can only touch objects under gs://$BUCKET/$PREFIX/ and read its own secrets.
  gcloud iam service-accounts create "$SA_NAME" --project "$PROJECT" --display-name "VantageX data collector" || true
  # The condition contains commas, which `--condition=key=value,...` cannot carry, so it goes in a file.
  cond=$(mktemp)
  cat > "$cond" <<COND
title: trends-prefix-only
description: collector may only touch objects under $PREFIX/
expression: 'resource.name.startsWith("projects/_/buckets/$BUCKET/objects/$PREFIX/") || api.getAttribute("storage.googleapis.com/objectListPrefix", "").startsWith("$PREFIX")'
COND
  gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member "serviceAccount:$SA" \
    --role roles/storage.objectAdmin --condition-from-file "$cond"
  rm -f "$cond"
  # Secrets (create once; add the value with: printf %s "$VALUE" | gcloud secrets versions add NAME --data-file=-)
  for s in vantagex-github-token vantagex-bsky-identifier vantagex-bsky-app-password; do
    gcloud secrets describe "$s" --project "$PROJECT" >/dev/null 2>&1 || gcloud secrets create "$s" --project "$PROJECT" --replication-policy user-managed --locations "$REGION"
    gcloud secrets add-iam-policy-binding "$s" --project "$PROJECT" --member "serviceAccount:$SA" --role roles/secretmanager.secretAccessor
  done
  gcloud iam service-accounts create "$SCHED_SA_NAME" --project "$PROJECT" --display-name "Triggers collector jobs" || true
}

job() {  # job NAME MEMORY TIMEOUT ARGS...
  local name=$1 mem=$2 timeout=$3; shift 3
  local args; args=$(IFS=,; echo "$*")
  gcloud run jobs deploy "$name" --project "$PROJECT" --region "$REGION" --image "$IMAGE" \
    --service-account "$SA" --memory "$mem" --cpu 1 --task-timeout "$timeout" --max-retries 1 \
    --set-env-vars "COLLECT_STORE=gs://$BUCKET/$PREFIX,COLLECT_CONTACT=$CONTACT" \
    --set-secrets "GITHUB_TOKEN=vantagex-github-token:latest,BSKY_IDENTIFIER=vantagex-bsky-identifier:latest,BSKY_APP_PASSWORD=vantagex-bsky-app-password:latest" \
    --args "$args"
  gcloud run jobs add-iam-policy-binding "$name" --project "$PROJECT" --region "$REGION" \
    --member "serviceAccount:$SCHED_SA" --role roles/run.invoker
}

jobs() {
  job collect-daily 1Gi 6h daily
  job collect-freeze 4Gi 2h freeze          # freeze holds a source's items in memory; raise this if it is killed
  job collect-check 512Mi 15m check
  job collect-backfill 2Gi 24h backfill      # run on demand, e.g. --args=backfill,--source,huggingface
}

schedule() {  # schedule NAME CRON JOB   (cron is UTC)
  local name=$1 cron=$2 jobname=$3
  gcloud scheduler jobs create http "$name" --project "$PROJECT" --location "$REGION" --schedule "$cron" --time-zone UTC \
    --uri "https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$jobname:run" --http-method POST \
    --oauth-service-account-email "$SCHED_SA" || \
  gcloud scheduler jobs update http "$name" --project "$PROJECT" --location "$REGION" --schedule "$cron" --time-zone UTC \
    --uri "https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$jobname:run" --http-method POST \
    --oauth-service-account-email "$SCHED_SA"
}

schedules() {
  schedule collect-daily-trigger  "17 5 * * *"  collect-daily     # 05:17 UTC
  # Mondays 09:47 UTC, after that day's daily run (05:17) has fetched Sunday's items. The trend model uses only
  # complete Monday-to-Sunday weeks before the cutoff's week, so a Monday cutoff makes the week that just ended the
  # newest week of the version. A Sunday freeze dropped that week (it was not over yet) and ran a week behind.
  schedule collect-freeze-trigger "47 9 * * 1"  collect-freeze
  schedule collect-check-trigger  "23 11 * * *" collect-check
}

case "$STEP" in
  build) build ;; infra) infra ;; jobs) jobs ;; schedule) schedules ;;
  all) build; infra; jobs; schedules ;;
  *) echo "usage: $0 [build|infra|jobs|schedule|all]"; exit 1 ;;
esac
