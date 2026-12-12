# MS5: CI/CD

Part of [VantageX](../../README.md). The test side (what runs on every push and pull request) is described in
[ci.md](../ci.md) and [testing.md](../testing.md); this page covers what MS5 added: the 70 % coverage rule, integration
tests on every pull request, and deployment to the GKE cluster after a merge to `main`.

## What MS5 asks for and where it is

| Requirement | Where |
|---|---|
| Unit tests for every container | Each of the 8 images has a workflow that tests it before it is built: `api.yml`, `trend-api.yml`, `trends.yml`, `collect.yml`, `crawl.yml`, `pipeline.yml` (ingest + retrieve), `frontend.yml`. Table in [ci.md](../ci.md#workflows) |
| Integration tests on every pull request | `cross-component.yml` has no `paths` filter on `pull_request`: trend model -> trend API -> web client and ingest -> Chroma -> ML API -> web client run on every PR. `e2e.yml` (real browser, whole app) runs when the app, an API or the sample data changes |
| Line coverage >= 70 %, untested functions documented | `fail-under` default 70 in `python-component.yml`, `thresholds.lines` 70 in `src/frontend/vitest.config.ts`. Untested functions: [below](#untested-code) |
| Deploy to Kubernetes on merge to `main` | `deploy.yml`, [below](#deployment-to-gke) |

## Deployment to GKE

`.github/workflows/deploy.yml` runs on a push to `main` that changes `src/frontend/**`, `src/trend_api/**` or `deploy/k8s/**`,
and from the **Run workflow** button on the Actions tab.

1. Log in to GCP as `vantagex-ci-deploy` with GitHub's OIDC token (no key stored anywhere).
2. Build `web` and `trend-api` from the commit and push them as `us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/<name>:<short sha>`.
3. Rewrite the two pinned tags in `deploy/k8s/kustomization.yaml` in the runner's copy (not committed) and run `kubectl apply -k deploy/k8s`.
4. `kubectl rollout status` for `trend-api` and `web` (300 s each). Updates roll one pod at a time with `maxUnavailable: 0`, and a pod gets
   traffic only after `/api/health` answers, so an image that does not start leaves the old pods serving and the workflow fails.
5. `curl` the cluster's public address `/api/health`; the run summary lists the deployments.

Pull requests only test; nothing is deployed from them. To make sure only green code reaches `main`, protect the branch
(GitHub -> Settings -> Branches -> `main`): require a pull request, one review, and the status checks of the workflows above.

### One-time setup of the login (Workload Identity Federation)

Done once by a project Owner. Nothing here is a secret, and no key file is created.

```bash
PROJECT=vantagex-ac-215
PROJECT_NUMBER=977384219102
REPO=jiangdiw/ac215_VantageX
SA=vantagex-ci-deploy@$PROJECT.iam.gserviceaccount.com

gcloud services enable iamcredentials.googleapis.com sts.googleapis.com --project $PROJECT

# The identity the workflow acts as: may push images and deploy to the cluster, nothing else.
gcloud iam service-accounts create vantagex-ci-deploy --project $PROJECT --display-name "GitHub Actions deploy"
gcloud projects add-iam-policy-binding $PROJECT --member "serviceAccount:$SA" --role roles/container.developer --condition=None
gcloud artifacts repositories add-iam-policy-binding vantagex --project $PROJECT --location us-central1 \
  --member "serviceAccount:$SA" --role roles/artifactregistry.writer

# GitHub proves who it is; only workflows of this repository are accepted.
gcloud iam workload-identity-pools create github --project $PROJECT --location global --display-name "GitHub Actions"
gcloud iam workload-identity-pools providers create-oidc github-actions --project $PROJECT --location global \
  --workload-identity-pool github --issuer-uri https://token.actions.githubusercontent.com \
  --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
  --attribute-condition "assertion.repository=='$REPO'"
gcloud iam service-accounts add-iam-policy-binding $SA --project $PROJECT --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$REPO"
```

The provider path in `deploy.yml` (`projects/977384219102/locations/global/workloadIdentityPools/github/providers/github-actions`)
and the service account name match these commands. These resources are also listed in [infrastructure.md](../infrastructure.md).

## Untested code

Coverage is measured per component with `coverage.py` (Python) and v8 (frontend), tests excluded. Every run lists, on its
summary page and in the downloadable `coverage-<component>` artifact (`untested_functions.md`), each function that has lines
the tests did not run, with the line numbers: `scripts/untested_functions.py` (Python) and `scripts/untested_functions.mjs`
(frontend, functions that no test called). To run every component the way CI does and get one table (needs `uv`, Node 22 and `npm ci` in `src/frontend`): `bash scripts/coverage_all.sh`.
To produce the list for one component locally:

```bash
cd src/api    # any Python component, with the same uv arguments as its workflow
uv run --group dev --with coverage coverage run --source=app -m unittest discover -s tests -t .
uv run --group dev --with coverage coverage json -o coverage.json
python3 ../../scripts/untested_functions.py coverage.json

cd src/frontend
npm run test:coverage && node ../../scripts/untested_functions.mjs coverage/coverage-final.json
```

Snapshot of the functions the tests do not fully run, and why: **to be filled from the first green run after the threshold change.**
