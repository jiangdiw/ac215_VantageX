#!/bin/bash
# Deploys automatic retraining of the trend model as a Cloud Run Job + Cloud Scheduler. First run 2026-12-12 (build, iam, job, schedule). Read it, then run it step by step.
#   - trends-retrain          Cloud Run Job -> `python vertex/retrain.py`: submits the Vertex AI pipeline for the newest
#                             frozen data version unless gs://$BUCKET/trends/retrain/<snapshot>.json exists (already submitted)
#   - trends-retrain-trigger  every day 12:17 UTC -> starts the job. The collector's freeze starts Sundays 09:47 UTC and
#                             may take 2 h; on the other six days the job finds no new version and exits.
#   - manual                  gcloud run jobs execute trends-retrain --region us-central1 [--args=vertex/retrain.py,--dry-run]
# The job runs the trends image (src/trends/Dockerfile) as vantagex-trends, the account the pipeline already runs as.
# Usage: deploy/trends/deploy-retrain.sh [build|iam|job|schedule|all]   (TAG=<image tag>, default: current git commit)
set -euo pipefail
PROJECT=${PROJECT:-vantagex-ac-215}; REGION=${REGION:-us-central1}
BUCKET=${BUCKET:-vantagex-ac215-data}
REPO=$REGION-docker.pkg.dev/$PROJECT/vantagex
TAG=${TAG:-$(git rev-parse --short HEAD)}
IMAGE=$REPO/trends:$TAG
JOB=trends-retrain; TRIGGER=trends-retrain-trigger
SA=vantagex-trends@$PROJECT.iam.gserviceaccount.com
SCHED_SA=${SCHED_SA:-vantagex-collect-scheduler@$PROJECT.iam.gserviceaccount.com}   # the account Cloud Scheduler already uses
WANDB_ENTITY=${WANDB_ENTITY:-xiaoruoqi01-harvard-university}
CRON=${CRON:-17 12 * * *}   # UTC
STEP=${1:-all}

build() {
  # Builds trends:$TAG and trends:latest from src/ (the image must contain vertex/retrain.py, i.e. be built from this commit or later).
  sh src/trends/vertex/cloud_build.sh src --config src/trends/cloudbuild.yaml --substitutions=_TAG="$TAG"
}

iam() {
  # What the job needs, all on vantagex-trends. These were granted when the pipeline was set up (docs/infrastructure.md);
  # the two commands below repeat the grants a submission depends on and change nothing if they are in place.
  #   roles/aiplatform.user                 create the pipeline run
  #   roles/iam.serviceAccountUser on itself  the pipeline steps run as vantagex-trends
  #   roles/storage.objectAdmin on gs://$BUCKET with condition trends-prefix   list trends/frozen/, write trends/retrain/
  #   roles/storage.objectAdmin on gs://vantagex-ac215-pipelines                pipeline_root
  #   roles/artifactregistry.reader on repo vantagex, roles/logging.logWriter
  gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$SA" --role roles/aiplatform.user --condition None
  gcloud iam service-accounts add-iam-policy-binding "$SA" --project "$PROJECT" --member "serviceAccount:$SA" \
    --role roles/iam.serviceAccountUser
  # Check the bucket grant by eye (expect roles/storage.objectAdmin with condition trends-prefix):
  gcloud storage buckets get-iam-policy "gs://$BUCKET" --flatten "bindings[].members" \
    --filter "bindings.members:serviceAccount:$SA" --format "table(bindings.role,bindings.condition.title)"
  # The person who runs this script needs roles/iam.serviceAccountUser on vantagex-trends to deploy a job that runs
  # as it (project Owners have it).
}

job() {
  gcloud run jobs deploy "$JOB" --project "$PROJECT" --region "$REGION" --image "$IMAGE" \
    --service-account "$SA" --memory 1Gi --cpu 1 --task-timeout 15m --max-retries 1 \
    --set-env-vars "WANDB_ENTITY=$WANDB_ENTITY,GOOGLE_CLOUD_PROJECT=$PROJECT" \
    --labels app=vantagex,component=trends \
    --command python --args vertex/retrain.py
  # Cloud Scheduler may start this job and nothing else of the trend model.
  gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
    --member "serviceAccount:$SCHED_SA" --role roles/run.invoker
}

schedule() {
  local uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$JOB:run"
  gcloud scheduler jobs create http "$TRIGGER" --project "$PROJECT" --location "$REGION" --schedule "$CRON" --time-zone UTC \
    --uri "$uri" --http-method POST --oauth-service-account-email "$SCHED_SA" || \
  gcloud scheduler jobs update http "$TRIGGER" --project "$PROJECT" --location "$REGION" --schedule "$CRON" --time-zone UTC \
    --uri "$uri" --http-method POST --oauth-service-account-email "$SCHED_SA"
}

case "$STEP" in
  build) build ;; iam) iam ;; job) job ;; schedule) schedule ;;
  all) build; iam; job; schedule ;;
  *) echo "usage: $0 [build|iam|job|schedule|all]"; exit 1 ;;
esac
