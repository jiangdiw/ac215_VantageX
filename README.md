# VantageX

AC215 (Harvard, Fall 2026) course project. VantageX helps AI researchers write social media research posts that land with their own community. It watches what is trending across arXiv, Hacker News, GitHub, Hugging Face and Bluesky, shows similar past posts from peer accounts as evidence, and Claude drafts posts grounded in both.

The core is our own data and model, not API calls: a weekly versioned trend dataset collected from five platforms, a versioned snapshot of peer posts with a retrieval index over it, and a trend model trained on the frozen trend data (Vertex AI + W&B), served by a public trend API.

**What "trend" means here.** The radar flags topics that are hot right now across the platforms, and topics that are rising on GitHub or Hugging Face but are not yet visible on Bluesky. It does not try to predict the next hot topic before it appears: our exploration ([experiments/trend_exploration](experiments/trend_exploration/README.md)) found that prediction unreliable. Bluesky also serves as the place to look up a word and see related posts to imitate when drafting.

## Milestones

| Milestone | Scope | Status | Docs |
|---|---|---|---|
| MS1 | Proposal and mock-up | Submitted | — |
| MS2 | Crawl, cleaning, labels, DVC, RAG index, retrieval example, app skeleton | Submitted (due 10/20) | [docs/ms2](docs/ms2/README.md) |
| MS3 | Trend data collection, trend model (Vertex AI + W&B), Vertex AI pipeline, trend API on Cloud Run, monitoring | Done (due 11/12) | [docs/ms3](docs/ms3/README.md) |
| MS4 | Full-stack app (trending row, live search, Source library, grounded drafts), CI, tests | Due 12/1 | [docs/ms4](docs/ms4/README.md) |
| MS5 | Cloud deployment and scaling | Planned | — |

## Architecture

Two data pipelines feed the app. The left one (peer posts) powers retrieval; the right one (trend data) feeds the trend model. They share only the GCP project, the bucket and the DVC remote.

```
 Bluesky public API (50 accounts)                  arXiv · Hacker News · GitHub · Hugging Face · Bluesky
 │                                                 │
 v                                                 v
 crawl (post.v2 schema)                            collect (Cloud Run Jobs: daily; 12-month backfill)
 │ DVC snapshot                                    │ raw files in gs://…/trends/raw
 v                                                 v
 ingest (clean, label, chunk, embed)               freeze (weekly: deduplicated, immutable data version)
 │                                                 │ gs://…/trends/frozen/<date> + DVC pointer
 v                                                 v
 ChromaDB (peer-post index)                        trend model (Vertex AI pipeline + W&B, per data version)
 │                                                 │
 v                                                 v
 retrieve (similar posts + knn)                    trend API (Cloud Run)
 │                                                 │
 └────────────────────────┬────────────────────────┘
                          v
    ML API (FastAPI) + app backend + UI (Next.js)
                          ^
 Claude drafts, grounded in a trend and similar peer posts
```

| Component | Folder | Status |
|---|---|---|
| Crawl (Bluesky public API, `post.v2` schema, source adapters) | `src/crawl/` | Bluesky crawler and snapshot CLI done |
| Ingest (clean, label, chunk, embed, index) | `src/ingest/` | Runs on sample data locally and on the Bluesky snapshot on VM `vantagex-ml` |
| Retrieve (top-k + knn feature) | `src/retrieve/` | Runs on sample data |
| Trend data collection (arXiv, Hacker News, GitHub, Hugging Face, Bluesky; 12-month backfill, daily refresh, weekly versions) | `src/collect/` | Live: Cloud Run Jobs + Scheduler; first data version `20261102` (see [src/collect/README.md](src/collect/README.md)) |
| Data versioning | `.dvc/`, GCS bucket | Peer-post snapshot `20261029-bluesky-api` (50 accounts, 1,839 posts) and trend data version `20261102` pushed; X pilot removed |
| Trend model | `src/trends/` | Live: 'lasting vs spike' model for names that just surfaced; trained on the frozen data versions by a Vertex AI custom job / pipeline, tracked in W&B, gated by a null test (ROC-AUC 0.656 on `20261102`; see [docs/ms3](docs/ms3/README.md)) |
| Trend API (FastAPI) | `src/trend_api/` | Live on Cloud Run: https://vantagex-trend-api-977384219102.us-central1.run.app (`/health`, `/meta`, `/trends`, `/trends/{name}`, `/docs`) |
| Web app (Next.js) | `src/frontend/` | Live on Cloud Run: https://vantagex-web-977384219102.us-central1.run.app (email + demo sign-in; Google once the OAuth client exists), retrieval and drafting |
| App database | Cloud SQL `vantagex-db` (Postgres 17, Drizzle) | Live: users, sessions, profiles, retrieval and draft runs |
| ML API (FastAPI) | `src/api/` | Live on VM `vantagex-ml`: `/retrieve`, `/draft` (Claude, mock without key; receives the user's sources as text) |
| Vector DB | ChromaDB on VM `vantagex-ml` (local: `docker-compose.yml`) | Live: peer index (Bluesky snapshot). User sources are stored as text in Cloud SQL, not in the vector DB |

Trend data does not go through Chroma: `src/collect` writes to `gs://vantagex-ac215-data/trends/` every day and freezes a new data version every week; the trend model reads a frozen version (`data/trends-<snapshot>.dvc` or `gs://…/trends/frozen/`) and records which one it used.

Deployed resources, IDs and env vars: [docs/infrastructure.md](docs/infrastructure.md). The MS2 pipeline diagram and details are in [docs/ms2](docs/ms2/README.md).

## Repository layout

```
.
├── src/                    # one folder per service; each has its own pyproject.toml (+ Dockerfile, uv.lock)
│   ├── api/                # FastAPI ML service: retrieval, grounded drafting (Claude)
│   ├── collect/            # trend data: 5 platforms, backfill + daily + weekly frozen versions (see src/collect/README.md)
│   ├── crawl/              # Bluesky crawler, canonical post.v2 schema, source adapters (see src/crawl/README.md)
│   ├── frontend/           # Next.js web app: workspace UI, sign-in, retrieval (see src/frontend/README.md)
│   ├── ingest/             # container: clean -> label -> chunk -> embed -> upsert into Chroma
│   ├── retrieve/           # container: embed query -> top-k similar posts + knn(x)
│   ├── trends/             # trend model: features, label, training (W&B), scoring; vertex/ = custom job + pipeline
│   └── trend_api/          # FastAPI service on Cloud Run serving the trend model's scores
├── data/
│   ├── accounts/           # account lists + account.v1 annotations (in git)
│   ├── raw/, canonical/    # crawl snapshots (DVC -> GCS only, never in git)
│   ├── trends/             # frozen trend data versions (DVC -> GCS only; pointers data/trends-<snapshot>.dvc)
│   ├── sample/             # small synthetic sample used by the default run
│   └── DATA_VERSION.md     # snapshots and which data version each container uses
├── docs/
│   ├── infrastructure.md   # every cloud resource, container, secret and env var (start here)
│   ├── gcp_setup.md        # GCP project, bucket, DVC remote, local auth (shared setup)
│   ├── data_workflow.md    # crawl -> DVC -> GCS, and how teammates pull data
│   ├── account_annotations.md  # subfield / role / affiliation labels (account.v1)
│   ├── ui_spec.md          # UI principles, tokens, components
│   ├── testing.md          # test strategy, tools, how to run tests, coverage
│   ├── ci.md               # GitHub Actions workflows
│   ├── test_catalog.md     # every test (generated by make test-catalog)
│   ├── ms2/                # MS2 write-up and architecture diagram
│   ├── ms3/                # MS3 write-up: training, pipeline, deployment, monitoring, evidence screenshots
│   └── ms4/                # MS4 write-up and the application design document
├── scripts/                # helper scripts (regenerate the synthetic sample)
├── tests/                  # unit tests, no Docker needed
├── outputs/                # run outputs (git-ignored)
├── .dvc/                   # DVC config (remote: gs://vantagex-ac215-data/dvc_store)
├── docker-compose.yml      # the whole app locally: web, ML API, trend API, Postgres, Chroma (+ ingest, retrieve)
├── deploy/                 # Cloud Run env files; vm/ = compose, boot script, snapshot loader for vantagex-ml; collect/ = deploy script for the collector jobs
├── Makefile                # run / test / crawl / data / lock targets
├── CLAUDE.md               # rules and commands for coding agents
└── .env.example            # config template; copy to .env
```

## Quick start

Requirements: Docker Desktop (Compose v2) and `make`. Optional: `uv` (lock files), and `gcloud` + `dvc` for real data.

### Run the whole application locally (one command)

```bash
make up                     # = docker compose up --build; no .env or cloud credentials needed
```

| Service | Local URL | What it is |
|---|---|---|
| Web app | http://localhost:3000 | Sign up with any email + password, or "Open the demo workspace" |
| ML API | http://localhost:8080 (`/docs`, `/health`) | Retrieval over the sample posts; drafts from the mock drafter |
| Trend API | http://localhost:8081 (`/docs`, `/trends`) | Synthetic trend scores (`tests/e2e/fixtures/trends.json`) |
| Chroma | http://localhost:8000 | Vector index, filled by the `ingest` job from `data/sample/` |

Compose starts Postgres, applies the database migrations and creates the demo account (`migrate` job), loads the
sample posts into Chroma (`ingest` job), then starts the ML API, the trend API and the web app. The first run builds
the images and downloads the embedding model (~1.2 GB); `EMBED_MODEL=stub make up` skips the download (retrieval
then returns arbitrary neighbours). `make down` stops everything; `make clean` also deletes the data volumes.

Optional settings in `.env` (copy `.env.example`): `ANTHROPIC_API_KEY` for real Claude drafts,
`BSKY_IDENTIFIER` / `BSKY_APP_PASSWORD` for "Search live on Bluesky", `TRENDS_FILE` to serve real trend scores.

### Only the retrieval pipeline

```bash
make run                    # build, start Chroma, ingest sample data, print the retrieval example
```

- Fast smoke test without downloading the embedding model: `EMBED_MODEL=stub make run`.
- Tests: `make test` (every Python component); see [docs/testing.md](docs/testing.md).
- Real data: one-time setup in [docs/data_workflow.md](docs/data_workflow.md), then `make data-pull`.

| Make target | What it does |
|---|---|
| `make run` | Build images and run the full pipeline once |
| `make up` / `make down` | Start / stop the whole application (web app, ML API, trend API, Postgres, Chroma) |
| `make test` | Run every Python component's tests |
| `make test-ingest-retrieve` | Run the ingest / retrieve container tests |
| `make lint` | flake8 on all Python code (same rules as CI; see [docs/ci.md](docs/ci.md)) |
| `make test-catalog` | Regenerate [docs/test_catalog.md](docs/test_catalog.md), the list of every test (file, type, what it does) |
| — | Test levels, tools and coverage: [docs/testing.md](docs/testing.md) |
| `make test-crawl` | Run crawl schema and adapter tests (uses uv) |
| `make test-api` | Run ML API tests (in-memory Chroma, mock drafter) |
| `make lock` | Refresh `uv.lock` for each container after changing `pyproject.toml` |
| `make clean` | Stop services and delete the Chroma volume |
| `make crawl SNAPSHOT=... SINCE=... UNTIL=...` | Crawl Bluesky accounts into a new data snapshot (no credentials needed) |
| `make collect-daily` / `collect-backfill` / `collect-freeze` / `collect-check` | Trend data collection (local Docker; the cloud jobs do the same on a schedule) |
| `make trends-push SNAPSHOT=... [FROM=cloud]` | Pin a frozen trend data version in git with DVC |
| `make test-collect` | Run the collector's offline tests (standard library only) |
| `make test-trends` / `make test-trend-api` | Trend model tests / trend API tests (synthetic data) |
| `make trends-features` / `trends-train` / `trends-score SNAPSHOT=...` | Trend model on a laptop: features (+ null versions), training with W&B, scores (`trends.json`) |
| `make trends-image` / `trends-vertex-job` / `trends-pipeline SNAPSHOT=...` | Trend model on Vertex AI: build the image, run one custom job, run the pipeline |
| `make trend-api-dev SNAPSHOT=...` / `trend-api-image` / `trend-api-deploy` | Trend API locally on :8081 / build / deploy to Cloud Run |
| `make data-push` / `make data-pull` | Upload a snapshot to GCS with DVC / download the current data version |
| `make frontend-install` / `frontend-dev` / `frontend-test` / `frontend-build` | Web app: install, dev server (port 3000), tests + lint, production build |

## Configuration

Set in `.env` (see `.env.example`):

| Variable | Default | Used by |
|---|---|---|
| `CHROMA_VERSION` | `1.0.0` | Chroma server image; must match `chromadb` in `src/*/pyproject.toml` |
| `EMBED_MODEL` | `Qwen/Qwen3-Embedding-0.6B` | ingest, retrieve (`stub` for smoke tests) |
| `DATA_VERSION` | `sample-v0` | ingest (written into vector metadata) |
| `QUERY` | `LLM-as-judge reliability` | retrieve example |

Web app variables (`SESSION_SECRET`, `AUTH_DEV_LOGIN`, `BACKEND_URL`, `PROFILE_STORE_PATH`): see [src/frontend/README.md](src/frontend/README.md).

## Conventions

- **Secrets** live only in `.env` (git-ignored). Never commit tokens or service-account keys.
- **Raw crawled data** never goes into git. It lives in the private GCS bucket and is versioned with DVC.
- **Services**: each folder under `src/` is one service with its own `pyproject.toml`; containerized services also have a `Dockerfile` and `uv.lock`. Run `make lock` after dependency changes and commit the lock files.
- **Docs**: shared setup goes in `docs/`; milestone write-ups go in `docs/msN/`.
- **Agents**: coding agents follow [CLAUDE.md](CLAUDE.md).
