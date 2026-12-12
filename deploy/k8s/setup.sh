#!/usr/bin/env bash
# One-time setup of the GKE cluster that runs the web app and the trend API (MS5).
# Read it, then run it step by step, or all at once: it is safe to run again (each step skips what exists).
# Needs: gcloud (logged in as a project Owner), kubectl, gke-gcloud-auth-plugin.
#
# What stays outside the cluster: Cloud SQL (reached with the Cloud SQL connector + IAM auth, as on Cloud Run),
# the ML API and Chroma on VM vantagex-ml (reached at its internal address), the data bucket.
set -euo pipefail

PROJECT=vantagex-ac-215
REGION=us-central1
CLUSTER=vantagex-gke
NAMESPACE=vantagex
ADDRESS=vantagex-web-ip

step() { printf '\n== %s\n' "$*"; }

step "Enable the Kubernetes Engine API"
gcloud services enable container.googleapis.com --project "$PROJECT"

step "Create the Autopilot cluster $CLUSTER (about 10 minutes; Workload Identity is on by default)"
gcloud container clusters describe "$CLUSTER" --project "$PROJECT" --region "$REGION" >/dev/null 2>&1 ||
  gcloud container clusters create-auto "$CLUSTER" --project "$PROJECT" --region "$REGION" \
    --network default --subnetwork default
gcloud container clusters get-credentials "$CLUSTER" --project "$PROJECT" --region "$REGION"

step "Reserve the public address $ADDRESS"
gcloud compute addresses describe "$ADDRESS" --project "$PROJECT" --region "$REGION" >/dev/null 2>&1 ||
  gcloud compute addresses create "$ADDRESS" --project "$PROJECT" --region "$REGION"
IP=$(gcloud compute addresses describe "$ADDRESS" --project "$PROJECT" --region "$REGION" --format='value(address)')
echo "public address: http://$IP"

step "Let the cluster's service accounts act as the existing Google service accounts (Workload Identity)"
for sa in web trend-api; do
  gcloud iam service-accounts add-iam-policy-binding "vantagex-$sa@$PROJECT.iam.gserviceaccount.com" \
    --project "$PROJECT" --role roles/iam.workloadIdentityUser \
    --member "serviceAccount:$PROJECT.svc.id.goog[$NAMESPACE/$sa]" --condition=None >/dev/null
done

step "Let pods reach the ML API on the VM (port 8080)"
POD_RANGE=$(gcloud container clusters describe "$CLUSTER" --project "$PROJECT" --region "$REGION" --format='value(clusterIpv4Cidr)')
gcloud compute firewall-rules describe vantagex-gke-to-ml --project "$PROJECT" >/dev/null 2>&1 ||
  gcloud compute firewall-rules create vantagex-gke-to-ml --project "$PROJECT" --network default \
    --allow tcp:8080 --source-ranges "$POD_RANGE" --target-service-accounts "vantagex-api@$PROJECT.iam.gserviceaccount.com"

step "Namespace, public address and secrets"
kubectl apply -f "$(dirname "$0")/namespace.yaml"
kubectl -n "$NAMESPACE" create configmap web-address --from-literal=BETTER_AUTH_URL="http://$IP" \
  --dry-run=client -o yaml | kubectl apply -f -
# Secret values go from Secret Manager straight into the cluster; they are never printed or written to disk.
# The Google OAuth pair is left out on purpose: Google only accepts an https callback on a domain name, and this
# address is plain http on an IP, so the cluster offers email sign-in only (the button hides without the pair).
secret() { gcloud secrets versions access latest --project "$PROJECT" --secret "$1"; }
kubectl -n "$NAMESPACE" create secret generic web-secrets \
  --from-literal=BETTER_AUTH_SECRET="$(secret vantagex-better-auth-secret)" \
  --from-literal=DEMO_USER_PASSWORD="$(secret vantagex-demo-user-password)" \
  --from-literal=BSKY_IDENTIFIER="$(secret vantagex-bsky-identifier)" \
  --from-literal=BSKY_APP_PASSWORD="$(secret vantagex-bsky-app-password)" \
  --from-literal=BLUESKY_CREDENTIAL_KEY="$(secret vantagex-bluesky-credential-key)" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "secret web-secrets updated"

step "Done. Deploy with: make k8s-deploy"
