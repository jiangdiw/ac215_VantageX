# VantageX

AC215 (Harvard, Fall 2026) course project. VantageX helps AI researchers write social media posts that land with their own community. It watches what is trending across arXiv, Hacker News, GitHub, Hugging Face and Bluesky, shows similar past posts from tracked researchers as evidence, keeps the user's own papers and notes as sources, and has Claude draft posts grounded in all three. A draft can then be published to the user's own Bluesky account.

The core is our own data and model, not API calls: a weekly versioned trend dataset collected from five platforms, a trend model trained on each frozen version (Vertex AI + W&B) and retrained automatically behind a validation gate, a versioned snapshot of researcher posts with a retrieval index over it, and a public trend API.

**What "trend" means here.** The radar flags topics that are hot right now across the platforms, and topics that are rising on GitHub or Hugging Face but are not yet visible on Bluesky. It does not try to predict the next hot topic before it appears: our exploration ([experiments/trend_exploration](experiments/trend_exploration/README.md)) found that prediction unreliable.

**Team:** Zipu (Cas) Wan, Chloe Yu, Diwen Jiang, Ruoqi Xiao, Yixuan Li.

| Live | Link |
|---|---|
| Web app on Cloud Run (Google, email or demo sign-in) | https://vantagex-web-977384219102.us-central1.run.app |
| Web app on Kubernetes (GKE; email or demo sign-in) | http://136.111.68.51 |
| Trend API (public, read-only) | https://vantagex-trend-api-977384219102.us-central1.run.app · [/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs) |
| CI/CD | [GitHub Actions](https://github.com/jiangdiw/ac215_VantageX/actions) |

The ML API and the researcher index run on a VM that is stopped when nobody needs it. With the VM off, researcher search and drafting show an error; every other page works.

## What it looks like

**Overview with the Trend radar,** served by the Kubernetes cluster (demo account): the trend model's top names per platform and their weekly mentions.

<img src="docs/ms5/images/k8s_overview.jpg" width="760" alt="Overview with the Trend radar, served from the Kubernetes cluster">

**Drafts.** Three candidates, each with "Facts from" the source it used and the researcher post that shaped its format. More screens: [application_design.md](application_design.md#screenshots).

<img src="docs/ms4/images/ideas_drafts.png" width="420" alt="Three draft candidates with their sources">

## Milestones

| Milestone | Scope | Status | Docs |
|---|---|---|---|
| MS1 | Proposal and mock-up | Submitted | — |
| MS2 | Crawl, cleaning, labels, DVC, RAG index, retrieval example, app skeleton | Submitted | [docs/ms2](docs/ms2/README.md) |
| MS3 | Trend data collection, trend model (Vertex AI + W&B), Vertex AI pipeline, trend API on Cloud Run, monitoring | Submitted | [docs/ms3](docs/ms3/README.md) |
| MS4 | Full-stack app (trending row, live search, Source library, grounded drafts), CI, tests | Submitted | [docs/ms4](docs/ms4/README.md) |
| MS5 | Kubernetes deployment and scaling, CI/CD, automatic retraining, publishing to Bluesky | Done | [docs/ms5](docs/ms5/README.md) |

## Architecture in one picture

Two data pipelines feed the app: researcher posts (for evidence) and trend data (for the trend radar). The web app is the
only service the browser talks to and the only writer of user data. The architecture document explains the flows,
sequence diagrams, API contracts and design decisions in detail: **[application_design.md](application_design.md)**.

```mermaid
flowchart LR
  U[Browser] --> W["Web app<br/>Next.js: UI, auth, sources, publishing"]
  W --> SQL[("Cloud SQL Postgres<br/>users, sources, drafts, runs")]
  W --> API["ML API on a VM<br/>retrieve, draft (Claude)"]
  API --> CH[("ChromaDB<br/>researcher posts")]
  W --> TA["Trend API<br/>read-only"]
  W -->|publish| BSKY["Bluesky"]

  subgraph BATCH["Batch pipelines"]
    COL["collect<br/>5 platforms, daily"] --> FR["freeze<br/>weekly data version"]
    FR --> VX["Vertex AI pipeline<br/>train, gate, score"]
    VX -->|"only if the gate passes"| TJ[("trends.json in GCS")]
    SCH["Scheduler + retrain job<br/>newest version, once"] --> VX
  end
  TJ --> TA

  subgraph RUN["Where the web app and trend API run"]
    CR["Cloud Run"]
    GKE["GKE cluster<br/>2 web + 1 trend-api pods"]
  end
  GH["GitHub Actions<br/>test every PR · deploy on merge to main"] --> GKE
```

| Component | Folder | What it does |
|---|---|---|
| Web app | `src/frontend/` | Next.js 16 UI and backend for the browser: sign-in, trend radar, search, Source library, drafting, Bluesky publishing |
| ML API | `src/api/` | FastAPI on VM `vantagex-ml`: `/retrieve` (similar researcher posts + engagement baseline), `/draft` (Claude, grounded in the user's sources) |
| Vector DB | ChromaDB on the VM | Index of tracked researchers' posts (Qwen3-Embedding-0.6B). User sources are stored as text in Postgres, not embedded |
| Trend API | `src/trend_api/` | FastAPI serving the trend model's scores from a file; reloads new scores within 5 minutes |
| Trend model | `src/trends/` | Features, "lasting vs spike" model, validation gate, scoring; runs as a Vertex AI pipeline, tracked in W&B |
| Trend data | `src/collect/` | Daily collection from arXiv, Hacker News, GitHub, Hugging Face and Bluesky; weekly immutable versions |
| Researcher posts | `src/crawl/`, `src/ingest/`, `src/retrieve/` | Crawl Bluesky researchers into a DVC snapshot; clean, label, embed into Chroma; retrieval example |
| Database | Cloud SQL `vantagex-db` | Postgres 17, Drizzle migrations in `src/frontend/drizzle/` |
| Kubernetes | `deploy/k8s/` | GKE Autopilot cluster `vantagex-gke`: Deployments `web` and `trend-api` |
| CI/CD | `.github/workflows/` | 10 workflows (plus one shared Python workflow): tests per component, cross-component, end-to-end, deploy |

## Quick start (run everything locally)

Requirements: Docker Desktop (Compose v2) and `make`. Optional: `uv` (lock files, running tests), Node 22 (frontend tests), `gcloud` + `dvc` for real data.

```bash
make up                     # = docker compose up --build; no .env and no cloud credentials needed
```

| Service | Local URL | What it is |
|---|---|---|
| Web app | http://localhost:3000 | Sign up with any email + password, or "Open the demo workspace" |
| ML API | http://localhost:8080 (`/docs`, `/health`) | Retrieval over the sample posts; drafts from the mock drafter |
| Trend API | http://localhost:8081 (`/docs`, `/trends`) | Synthetic trend scores (`tests/e2e/fixtures/trends.json`) |
| Chroma | http://localhost:8000 | Vector index, filled by the `ingest` job from `data/sample/` |

Compose starts Postgres, applies the database migrations and creates the demo account (`migrate` job), loads the sample posts into Chroma (`ingest` job), then starts the ML API, the trend API and the web app. The first run builds the images and downloads the embedding model (about 1.2 GB); `EMBED_MODEL=stub make up` skips the download (retrieval then returns arbitrary neighbours). `make down` stops everything; `make clean` also deletes the data volumes.

Optional settings in `.env` (copy `.env.example`): `ANTHROPIC_API_KEY` for real Claude drafts, `BSKY_IDENTIFIER` / `BSKY_APP_PASSWORD` for "Search live on Bluesky", `TRENDS_FILE` to serve real trend scores. Publishing a draft to Bluesky needs `BLUESKY_CREDENTIAL_KEY` (`openssl rand -base64 32`), which `make up` does not pass on: use `make frontend-dev` with `src/frontend/.env.local` (see `src/frontend/.env.example`), or the deployed app.

Run the tests (details: [docs/testing.md](docs/testing.md)):

```bash
make test              # every Python component
make frontend-test     # vitest + ESLint
make lint              # flake8, test labels, test catalog (same as CI)
make test-cross        # components connected through their real interfaces
make test-e2e          # whole app in a real browser (needs Docker, uv, Node 22)
bash scripts/coverage_all.sh   # coverage of every component, as CI computes it (needs 70 %)
```

## Deployment

| What | Where it runs | How it is deployed |
|---|---|---|
| Web app (`web`) and trend API (`trend-api`) on **GKE** | Cluster `vantagex-gke`, namespace `vantagex` | **Automatically**: a merge to `main` that changes `src/frontend/`, `src/trend_api/` or `deploy/k8s/` runs [`deploy.yml`](.github/workflows/deploy.yml) (build, push, `kubectl apply -k deploy/k8s`, wait for the rollout, health check) |
| Web app and trend API on **Cloud Run** | `vantagex-web`, `vantagex-trend-api` | By hand with `gcloud run deploy` ([infrastructure.md](docs/infrastructure.md#deploying)); not part of CI/CD |
| ML API + Chroma | VM `vantagex-ml` | By hand: images by Cloud Build, then the VM's boot script ([infrastructure.md](docs/infrastructure.md#ml-vm-vantagex-ml)) |
| Collector, trend model, retraining | Cloud Run Jobs, Cloud Scheduler, Vertex AI | `deploy/collect/`, `deploy/trends/` scripts ([infrastructure.md](docs/infrastructure.md#trend-model-vertex-ai-and-trend-api-cloud-run)) |

Resources, IDs and environment variables: [docs/infrastructure.md](docs/infrastructure.md). The cluster, its scaling demonstration and how to rebuild it: [docs/ms5/kubernetes.md](docs/ms5/kubernetes.md).

> **Do not deploy from your laptop without an explicit image tag.** `deploy/k8s/kustomization.yaml` pins image tags that are
> older than what CI deploys. A bare `make k8s-deploy` or `kubectl apply -k deploy/k8s` rolls the **live cluster back** to
> those tags, and the site that people are using changes under them. Deploy by merging to `main`. If you must deploy by
> hand, pass the tags: `make k8s-deploy WEB_TAG=<git sha> TREND_API_TAG=<git sha>`. The same care applies to
> `gcloud run deploy ... --set-secrets`, which **replaces** the whole list of secrets of the service, and to
> `make trend-api-deploy`, which replaces the live trend API revision. Scaling (`make k8s-scale`) is also live.

### CI/CD

- **Every push and pull request** runs the workflows of the components it touches: flake8 or ESLint, a check that every test is labelled and listed in the test catalog, the tests under coverage, and a Docker build. A component fails below **70 % line coverage**; every run's summary page lists the functions the tests do not fully run.
- **Every pull request** also runs the cross-component integration tests (trend model -> trend API -> web client; ingest -> Chroma -> ML API -> web client). The browser end-to-end tests run when the app or an API changes.
- **A merge to `main`** deploys to GKE ([`deploy.yml`](.github/workflows/deploy.yml)). The workflow logs in with a short-lived token (Workload Identity Federation); no key is stored in GitHub. Watch it in the **Actions** tab; a red step shows exactly where it stopped, and an image that does not start never replaces the running pods.
- Details: [docs/ci.md](docs/ci.md) (workflows), [docs/ms5/ci_cd.md](docs/ms5/ci_cd.md) (deploy, coverage rule, one-time GCP setup), [docs/testing.md](docs/testing.md).

### Trend data and automatic retraining

`collect` writes raw data every day and freezes a new immutable data version every Monday (through the Sunday just ended) (`gs://vantagex-ac215-data/trends/frozen/<date>/`, pinned in git with DVC). A Cloud Scheduler trigger starts the `trends-retrain` job every day; it finds the newest frozen version, submits the Vertex AI pipeline once for it (features, training, scoring), and the model is published to `trends/serving/latest/` **only if it passes the validation gate** (ROC-AUC >= 0.55, permutation p < 0.025, at least 2 standard deviations above date-shuffled null runs). The trend API picks up the new file without a redeploy. A failed gate leaves the previous scores in place, so the Trend radar can show an older week: check `data_version` and `as_of_week` at the trend API's `/health`. Details: [docs/ms5/auto_retraining.md](docs/ms5/auto_retraining.md), model and evidence: [docs/ms3](docs/ms3/README.md).

## Repository layout

```
.
├── README.md, application_design.md   # start here: the project, and its architecture
├── src/                    # one folder per service; each has its own dependencies, Dockerfile and tests
│   ├── frontend/           # Next.js web app: UI, route handlers, sign-in, sources, Bluesky publishing
│   ├── api/                # FastAPI ML service: retrieval, grounded drafting (Claude)
│   ├── trend_api/          # FastAPI service serving the trend model's scores
│   ├── trends/             # trend model: features, training (W&B), gate, scoring; vertex/ = pipeline, retraining job
│   ├── collect/            # trend data: 5 platforms, backfill + daily + weekly frozen versions
│   ├── crawl/              # Bluesky crawler, canonical post.v2 schema, source adapters
│   ├── ingest/             # clean -> label -> chunk -> embed -> upsert into Chroma
│   └── retrieve/           # embed query -> top-k similar posts + knn(x)
├── deploy/                 # k8s/ (GKE manifests, cluster setup), vm/ (ML VM), collect/, trends/ (jobs, scheduler), web.env.yaml
├── .github/workflows/      # CI per component, cross-component, end-to-end, deploy to GKE
├── tests/                  # tests that span components: ingest/retrieve, cross_component/, e2e/
├── data/                   # accounts/ (in git), raw/ + canonical/ + trends/ (DVC only), sample/ (synthetic), DATA_VERSION.md
├── docs/                   # documentation: start at docs/README.md
├── experiments/            # trend exploration before MS3
├── scripts/                # test-label and catalog checks, coverage helpers, sample data
├── docker-compose.yml      # the whole app locally (make up)
├── Makefile                # run / test / deploy / data targets
├── CLAUDE.md               # rules for coding agents (read automatically by Claude Code)
└── .env.example            # config template; copy to .env
```

## Documentation

Index with one line per document: **[docs/README.md](docs/README.md)**. The ones you will want first:

| If you want to... | Read |
|---|---|
| Understand the system: flows, sequence diagrams, API contracts, design decisions | [application_design.md](application_design.md) |
| Find a cloud resource, secret, environment variable or deploy command | [docs/infrastructure.md](docs/infrastructure.md) |
| See how it is deployed and scaled on Kubernetes | [docs/ms5/kubernetes.md](docs/ms5/kubernetes.md) |
| See how code gets tested and deployed | [docs/ci.md](docs/ci.md), [docs/ms5/ci_cd.md](docs/ms5/ci_cd.md) |
| See how the trend model is trained, gated and retrained | [docs/ms3/README.md](docs/ms3/README.md), [docs/ms5/auto_retraining.md](docs/ms5/auto_retraining.md) |
| Get the data or crawl a new snapshot | [docs/data_workflow.md](docs/data_workflow.md) |

## Make targets

| Group | Targets |
|---|---|
| Run | `make up` / `make down` (whole app), `make run` (retrieval pipeline once), `make clean` |
| Test | `make test`, `test-api`, `test-trend-api`, `test-trends`, `test-collect`, `test-crawl`, `test-ingest-retrieve`, `test-cross`, `test-e2e`, `frontend-test`, `lint`, `test-catalog` |
| Web app | `frontend-install`, `frontend-dev` (port 3000), `frontend-build`, `web-image` |
| Kubernetes | `k8s-setup` (one time), `k8s-status`, `k8s-scale REPLICAS=N`, `k8s-deploy WEB_TAG=<sha>` (see the warning above) |
| Trend data | `collect-daily` / `collect-backfill` / `collect-freeze` / `collect-check`, `trends-push SNAPSHOT=...` |
| Trend model | `trends-features` / `trends-train` / `trends-score` (laptop); `trends-image`, `trends-vertex-job`, `trends-pipeline SNAPSHOT=...`, `trends-retrain` (Vertex AI); `trend-api-dev`, `trend-api-image`, `trend-api-deploy` |
| Data | `crawl SNAPSHOT=... SINCE=... UNTIL=...`, `data-push`, `data-pull` |
| Maintenance | `lock` (refresh `uv.lock` after changing `pyproject.toml`) |

## Configuration

Set in `.env` (see `.env.example`):

| Variable | Default | Used by |
|---|---|---|
| `CHROMA_VERSION` | `1.0.0` | Chroma server image; must match `chromadb` in `src/*/pyproject.toml` |
| `EMBED_MODEL` | `Qwen/Qwen3-Embedding-0.6B` | ingest, retrieve (`stub` for smoke tests) |
| `DATA_VERSION` | `sample-v0` | ingest (written into vector metadata) |
| `QUERY` | `LLM-as-judge reliability` | retrieve example |

Web app variables: [src/frontend/README.md](src/frontend/README.md). Cloud variables and secrets: [docs/infrastructure.md](docs/infrastructure.md#environment-variables).

## Known issues and limitations

| Issue | Detail |
|---|---|
| ML API and Chroma are on one VM | Not on Kubernetes, not autoscaled, stopped when idle: researcher search and drafting fail while it is off |
| GKE address is http on an IP | Google sign-in needs an https callback on a domain, so the cluster offers email and demo sign-in only; Cloud Run has Google sign-in |
| Scaling is manual | `make k8s-scale REPLICAS=N`; no autoscaler is configured |
| Trend data can lag | The newest weekly data version may fail the validation gate; then the previous version stays live (see above) |
| Bluesky publishing | Text and image posts work; video upload is untested and may fail. A changed Bluesky handle is only picked up after reconnecting |
| Long sources | Every draft carries the full text of the selected sources (up to 100,000 characters in total); scanned PDFs without a text layer are refused |
| Cloud Run is not part of CI/CD | Only the GKE deployment is automatic; Cloud Run is updated by hand |

Resources cost money while they run (cluster about US$0.10 to 0.17 per hour, VM about US$0.07 per hour): see [docs/infrastructure.md](docs/infrastructure.md#cost-approximate-list-prices) and delete or stop them when you are done.

## Conventions

- **Secrets** live only in `.env` (git-ignored) locally and in Secret Manager in the cloud. Never commit tokens, passwords or service-account keys.
- **Raw crawled data** never goes into git. It lives in the private GCS bucket and is versioned with DVC.
- **Services**: each folder under `src/` is one service with its own dependencies; containerized services also have a `Dockerfile` and a lock file. Run `make lock` after dependency changes and commit the lock files.
- **Tests**: every test starts with `<Type> test: <one sentence>` and is listed in `docs/test_catalog.md` (`make test-catalog`); CI checks both.
- **Docs**: shared guides go in `docs/`, milestone write-ups in `docs/msN/`, and `docs/infrastructure.md` is updated whenever a cloud resource changes.
- **Agents**: coding agents follow [CLAUDE.md](CLAUDE.md).
