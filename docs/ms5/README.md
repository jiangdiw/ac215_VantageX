# MS5 — Cloud deployment and scaling

Part of [VantageX](../../README.md). MS5 takes the application from MS4 and makes it deployable and repeatable: it
runs on a Kubernetes cluster that scales, every merge to `main` is tested and deployed by GitHub Actions, and the trend
model retrains itself when a new weekly data version appears. Users can now also publish a draft to their own Bluesky
account.

| Live | Link |
|---|---|
| Web app on Cloud Run (Google, email or demo sign-in) | https://vantagex-web-977384219102.us-central1.run.app |
| Web app on GKE (email or demo sign-in only: plain http on an IP) | http://136.111.68.51 |
| Trend API | https://vantagex-trend-api-977384219102.us-central1.run.app |
| CI/CD runs | [GitHub Actions](https://github.com/jiangdiw/ac215_VantageX/actions) |

## Deliverables

| MS5 objective | Where |
|---|---|
| Kubernetes deployment with a scaling demonstration | [kubernetes.md](kubernetes.md): cluster `vantagex-gke` (GKE Autopilot), manifests in [`deploy/k8s/`](../../deploy/k8s), `web` scaled 2 -> 4 -> 1 -> 2 with all requests answered |
| CI: unit tests for every container | One workflow per container image, [ci.md](../ci.md#workflows) |
| CI: integration tests on every pull request | `cross-component.yml` runs on every PR, `e2e.yml` (real browser) when the app or an API changes: [ci_cd.md](ci_cd.md) |
| CI: line coverage >= 70 %, untested functions documented | Threshold in `python-component.yml` and `src/frontend/vitest.config.ts`; the list of functions the tests do not run is on every run's summary page: [ci_cd.md](ci_cd.md#untested-code) |
| CD: deploy to Kubernetes when code is merged to `main` | `.github/workflows/deploy.yml`, keyless login with Workload Identity Federation: [ci_cd.md](ci_cd.md#deployment-to-gke) |
| ML workflow: automatic retraining with a validation gate | A weekly data version is trained by the existing Vertex AI pipeline; a model is published only if it passes the gate: [auto_retraining.md](auto_retraining.md) |

## What is new since MS4

| Area | MS4 | MS5 |
|---|---|---|
| Runtime | Cloud Run (web, trend API) and one VM (ML API, Chroma) | Same, plus a second deployment of the web app and trend API on GKE Autopilot; the ML API and Chroma stay on the VM |
| Deploy | By hand (`gcloud run deploy`, Cloud Build) | A merge to `main` builds, pushes and rolls out to GKE automatically |
| Quality gates | Coverage >= 50 %; integration tests when their folders change | Coverage >= 70 %; the cross-component tests run on every PR |
| Trend model | Trained by hand per data version | Retrained automatically on the newest weekly data version; published only when it passes the gate |
| App | Overview and Published were placeholders | Trend radar on the Overview, a Trends page, saved drafts, **publish a draft to your own Bluesky account**, a Published history |

## Kubernetes in one picture

![The web app served from the GKE cluster's public address, signed in with the demo account](images/k8s_overview.jpg)

The Overview page served by the cluster at http://136.111.68.51: the data comes from Cloud SQL and the trend radar from
the `trend-api` pods inside the cluster. Scaling and rollout commands with their output: [kubernetes.md](kubernetes.md).

## Operating notes

- **Deploy through CI.** Merge to `main` and watch **Deploy to GKE** in GitHub Actions. Do not run `make k8s-deploy`
  from a laptop without `WEB_TAG` / `TREND_API_TAG`: `deploy/k8s/kustomization.yaml` pins older image tags, so a bare
  `make k8s-deploy` or `kubectl apply -k deploy/k8s` rolls the live cluster **back** to them.
- **Cost.** The cluster costs about US$0.10 to 0.17 per hour and the ML VM about US$0.07 per hour while they run
  ([infrastructure.md](../infrastructure.md#cost-approximate-list-prices)). Delete the cluster and stop the VM when the
  project is done. With the VM stopped, researcher search and drafting fail; the other pages still work.
- **Trend data date.** The Trend radar shows the week of the newest data version that passed the gate. A newer weekly
  version that fails the gate is not published (by design), so the radar can be a week or more behind.

## Known limitations

| Limitation | Detail |
|---|---|
| Google sign-in on GKE | Google only accepts an https callback on a domain name, so the cluster address (http on an IP) offers email and demo sign-in only. Cloud Run has Google sign-in |
| Scaling is manual | `make k8s-scale REPLICAS=N`; no autoscaler is configured |
| Bluesky video upload | Text and image posts are supported. Video upload is untested and may fail |
| Retraining alerts | A failed gate shows only as a failed pipeline run in the Vertex AI console; no alert is sent |
| ML API and Chroma | Single VM, not on Kubernetes, not autoscaled |
