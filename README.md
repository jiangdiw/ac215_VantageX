# VantageX

AC215 (Harvard, Fall 2026) course project. VantageX helps AI researchers write X posts that land with their own community: Claude drafts candidate posts, and a ranker trained on real engagement data from peer accounts in the same niche picks the strongest ones and shows similar past posts as evidence.

The core is our own data and model, not API calls: a versioned dataset of (post, engagement) pairs from the niche, a retrieval index over it, and a Niche Resonance Ranker trained on that dataset.

## Milestones

| Milestone | Scope | Status | Docs |
|---|---|---|---|
| MS1 | Proposal and mock-up | Submitted | — |
| MS2 | Crawl, cleaning, labels, DVC, RAG index, retrieval example, app skeleton | In progress (due 10/20) | [docs/ms2](docs/ms2/README.md) |
| MS3 | Ranker training (Vertex AI + W&B), scoring API, deployment | Planned | — |
| MS4 | Full-stack app, CI, tests | Planned | — |
| MS5 | Cloud deployment and scaling | Planned | — |

## Architecture

```
 Apify X scraper ──> crawl ──> raw posts (private GCS bucket, versioned with DVC)
                                    │
                                    v
                ingest: clean -> engagement label -> chunk -> embed
                                    │
                                    v
                         ChromaDB (peer-post index)
                          │                    │
                          v                    v
            retrieve: similar posts + knn   ranker training (MS3)
                          │                    │
                          v                    v
                 app backend + UI  <── scoring API (MS3)
                          ^
                 Claude drafts candidate posts
```

| Component | Folder | Status |
|---|---|---|
| Crawl (Apify client, `post.v1` schema, source adapters) | `src/crawl/` | Runner, schema and xquik adapter done; container pending |
| Ingest (clean, label, chunk, embed, index) | `src/ingest/` | Runs on sample data locally and on the pilot snapshot on VM `vantagex-ml` |
| Retrieve (top-k + knn feature) | `src/retrieve/` | Runs on sample data |
| Data versioning | `.dvc/`, GCS bucket | Snapshot `20261012-pilot-backfill` (30 accounts, 3,264 posts) pushed and pull-verified |
| Web app (Next.js) | `src/frontend/` | Live on Cloud Run: https://vantagex-web-977384219102.us-central1.run.app (email + demo sign-in; Google once the OAuth client exists), retrieval and drafting |
| App database | Cloud SQL `vantagex-db` (Postgres 17, Drizzle) | Live: users, sessions, profiles, retrieval and draft runs |
| ML API (FastAPI) | `src/api/` | Live on VM `vantagex-ml`: `/retrieve`, `/draft` (Claude, mock without key), `/materials`; `/score` in MS3 |
| Vector DB | ChromaDB on VM `vantagex-ml` (local: `docker-compose.yml`) | Live: peer index (pilot snapshot) + personal index (user material) |
| Ranker, scoring API | — | MS3 |

Deployed resources, IDs and env vars: [docs/infrastructure.md](docs/infrastructure.md). The MS2 pipeline diagram and details are in [docs/ms2](docs/ms2/README.md).

## Repository layout

```
.
├── src/                    # one folder per service; each has its own pyproject.toml (+ Dockerfile, uv.lock)
│   ├── api/                # FastAPI ML service: retrieval, personal index, grounded drafting (Claude)
│   ├── crawl/              # Apify runner, canonical post.v1 schema, source adapters (see src/crawl/README.md)
│   ├── frontend/           # Next.js web app: workspace UI, sign-in, retrieval (see src/frontend/README.md)
│   ├── ingest/             # container: clean -> label -> chunk -> embed -> upsert into Chroma
│   └── retrieve/           # container: embed query -> top-k similar posts + knn(x)
├── data/
│   ├── accounts/           # account lists + account.v1 annotations (in git)
│   ├── raw/, canonical/    # crawl snapshots (DVC -> GCS only, never in git)
│   ├── sample/             # small synthetic sample used by the default run
│   └── DATA_VERSION.md     # snapshots and which data version each container uses
├── docs/
│   ├── infrastructure.md   # every cloud resource, container, secret and env var (start here)
│   ├── gcp_setup.md        # GCP project, bucket, DVC remote, local auth (shared setup)
│   ├── data_workflow.md    # crawl -> DVC -> GCS, and how teammates pull data
│   ├── account_annotations.md  # subfield / role / affiliation labels (account.v1)
│   ├── ui_spec.md          # UI principles, tokens, components
│   └── ms2/                # MS2 write-up and architecture diagram
├── scripts/                # helper scripts (regenerate the synthetic sample)
├── tests/                  # unit tests, no Docker needed
├── outputs/                # run outputs (git-ignored)
├── .dvc/                   # DVC config (remote: gs://vantagex-ac215-data/dvc_store)
├── docker-compose.yml      # chroma + ingest + retrieve
├── deploy/                 # Cloud Run env files; vm/ = compose, boot script, snapshot loader for vantagex-ml
├── Makefile                # run / test / crawl / data / lock targets
├── CLAUDE.md               # rules and commands for coding agents
└── .env.example            # config template; copy to .env
```

## Quick start

Requirements: Docker Desktop (Compose v2) and `make`. Optional: `uv` (lock files), and `gcloud` + `dvc` for real data.

```bash
cp .env.example .env
make run                    # build, start Chroma, ingest sample data, print the retrieval example
```

- Fast smoke test without downloading the embedding model: `EMBED_MODEL=stub make run`.
- Unit tests: `make test`.
- Real data: one-time setup in [docs/data_workflow.md](docs/data_workflow.md), then `make data-pull`.

| Make target | What it does |
|---|---|
| `make run` | Build images and run the full pipeline once |
| `make up` / `make down` | Start / stop all services |
| `make test` | Run unit tests (ingest / retrieve) |
| `make test-crawl` | Run crawl schema and adapter tests (uses uv) |
| `make test-api` | Run ML API tests (in-memory Chroma, mock drafter) |
| `make lock` | Refresh `uv.lock` for each container after changing `pyproject.toml` |
| `make clean` | Stop services and delete the Chroma volume |
| `make crawl SNAPSHOT=... SINCE=... UNTIL=...` | Crawl accounts into a new data snapshot (needs `APIFY_TOKEN`) |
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
| `APIFY_TOKEN` | empty | crawl; only needed for real crawls |

Web app variables (`SESSION_SECRET`, `AUTH_DEV_LOGIN`, `BACKEND_URL`, `PROFILE_STORE_PATH`): see [src/frontend/README.md](src/frontend/README.md).

## Conventions

- **Secrets** live only in `.env` (git-ignored). Never commit tokens or service-account keys.
- **Raw crawled data** never goes into git. It lives in the private GCS bucket and is versioned with DVC.
- **Services**: each folder under `src/` is one service with its own `pyproject.toml`; containerized services also have a `Dockerfile` and `uv.lock`. Run `make lock` after dependency changes and commit the lock files.
- **Docs**: shared setup goes in `docs/`; milestone write-ups go in `docs/msN/`.
- **Agents**: coding agents follow [CLAUDE.md](CLAUDE.md).
