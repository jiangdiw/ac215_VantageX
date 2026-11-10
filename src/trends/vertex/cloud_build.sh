#!/bin/sh
# Submits a Cloud Build without streaming its logs and waits for the result.
# Streaming build logs to the terminal fails for this project (default logs bucket) even when the build succeeds.
# Usage: cloud_build.sh <gcloud builds submit arguments...>   (logs: Console -> Cloud Build -> History)
set -eu
id=$(gcloud builds submit "$@" --async --format="value(id)")
echo "Cloud Build $id started"
while :; do
  status=$(gcloud builds describe "$id" --format="value(status)")
  case "$status" in
    QUEUED|WORKING|PENDING) sleep 10 ;;
    *) break ;;
  esac
done
echo "Cloud Build $id: $status"
[ "$status" = SUCCESS ]
