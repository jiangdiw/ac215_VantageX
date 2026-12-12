# Infrastructure

Single source of truth for every cloud resource, container and environment variable.
Update this page whenever a resource is created, renamed or removed. Data procedures and the GCP project / bucket: [data_workflow.md](data_workflow.md).

## Architecture

```mermaid
flowchart LR
  B[Browser]
  subgraph GCP["GCP project vantagex-ac-215 · us-central1"]
    W["Cloud Run: vantagex-web<br/>Next.js: UI, auth, user data"]
    SQL[("Cloud SQL: vantagex-db<br/>Postgres 17: users, profiles, sources, runs")]
    API["VM vantagex-ml: api container<br/>FastAPI: retrieve, draft"]
    VM["VM vantagex-ml: chroma container<br/>ChromaDB: peer index"]
    GCS[("GCS: vantagex-ac215-data<br/>DVC remote dvc_store")]
    CRAWL["Crawl job<br/>make crawl"]
    INGEST["Ingest job<br/>clean, label, chunk, embed"]
  end
  BSKY["Bluesky public API<br/>public.api.bsky.app"]
  CLAUDE["Anthropic API<br/>Claude"]

  B -->|HTTPS| W
  W -->|Drizzle over Cloud SQL connector, IAM auth| SQL
  W -->|server-side HTTPS| API
  API --> VM
  API --> CLAUDE
  CRAWL --> BSKY
  CRAWL -->|dvc push| GCS
  GCS -->|dvc pull| INGEST
  INGEST --> VM
```

- The browser talks only to the web app. The web app is the only writer of user data (Postgres) and calls the ML API server-side.
- The ML API never touches user tables; it returns results, the web app stores them (`retrieval_run`, `draft_run`).
- Raw and canonical post data live only in the private bucket (DVC); Chroma is a derived index that can be rebuilt from it.
- Since MS5 the web app and the trend API also run on a GKE cluster (second deployment of the same images, same database),
  and a merge to `main` deploys to it automatically. The diagrams and the reasoning are in
  [application_design.md](../application_design.md#3-solution-architecture).

## RAG design

What MS2 asks of LLM teams (course + TA): data collection, chunking, vector DB integration, and a documented
retrieval example. What we committed to the TA (email of 2026-10-07): frozen self-hosted embeddings, two indexes
(peer + personal), grounded drafting, and the knn(x) feature for the ranker. **The personal index was replaced in MS4**
by storing the user's sources as text in Postgres (see "User sources" below); the peer index is unchanged.

| | Peer index |
|---|---|
| Content | Posts from the tracked researcher accounts (`data/canonical/<snapshot>/posts_flat.jsonl`) |
| Built by | `src/ingest` job (clean → label → chunk → embed → upsert), run by `deploy/vm/load-snapshot.sh` |
| Unit | One vector per post (very long posts split on word boundaries) |
| Metadata | `post_id, author, author_followers, created_at, created_ts, likes, reposts, replies, quotes, engagement, has_media, is_quote, y, has_label, data_version` |
| Collection | `peer_posts__qwen_qwen3_embedding_0_6b` |

**User sources (replaces the personal index).** A source is a pasted note or the text of a PDF (arXiv / OpenReview links
are downloaded and extracted by the web app). It is stored whole in Postgres table `material` (owner, title, kind,
`permission` = `publishable` / `internal`, text up to 100,000 characters, 50 per user). Nothing is embedded or chunked:
a paper is context for Claude to read, not something to search, and embedding it on the CPU VM was slow enough to block
the ML API (a 3-minute request that timed out; the API's single event loop was busy and every other request queued).
Chroma data from the old personal index was dropped. Drafting sends the selected publishable sources' text with the
request (below). Trade-off: every draft request carries the sources' full text (up to about 25k tokens), so
cost and latency grow with the amount of source text; retrieval over sources would be the next step if that became too much.

- **Embedding:** Qwen3-Embedding-0.6B (frozen, CPU), L2-normalised, cosine distance; queries use the model's query instruction.
  One collection per embedding model, so vectors of different models never mix.
- **Retrieval (`POST /retrieve`):** embed the query → top-k peer posts (chunks deduplicated per post), each with its
  engagement relative to the author's usual (`y`). Plus **knn(x)** = similarity-weighted mean `y` of the 20 most similar
  labeled posts from the last 30 days (`KNN_WINDOW_DAYS`), the knn-only baseline and later a ranker feature.
- **Grounded drafting (`POST /draft`):**
  1. the web app reads the user's **publishable** sources (full text, table `material`; all of them or the ones picked)
     and sends them in the request as `sources: [{material_id, title, text}]`, at most 100,000 characters in total (long
     sources are shortened evenly and the page says so; the API answers 422 above the cap). `internal` sources never
     leave the database. The ML API stores nothing per user;
  2. retrieve similar peer posts;
  3. Claude (`claude-opus-5-5`, effort `medium`, JSON-schema output, server-side refusal fallback) writes N candidates.
     Facts may come only from the idea or the user's sources; peer posts inform format and angle only. Source text
     is wrapped in `<author_sources>` tags, the system prompt tells the model it is material and not instructions, and a
     source cannot close its own tag. Each draft cites the source ids and post ids it used; unknown ids are dropped.
  4. Without `ANTHROPIC_API_KEY` a deterministic mock generator runs the same flow (`model: null` in the response).
- **Access:** the ML API is reachable only inside the VPC; only the web app calls it, server-side, and sends
  the selected sources' text itself (no user id reaches it). Retrieved post text is shown to signed-in users only.
- **Versioning:** the peer collection stores the DVC snapshot name as `data_version`; every response carries it, and the
  web app stores it with each run (`retrieval_run`, `draft_run`).
- **Later:** ranker scores on drafts (MS3), Source library upload UI (MS3), OCR for scanned PDFs, daily topic clustering.

## Resource inventory

| Resource | ID / address | Location | Purpose | Status |
|---|---|---|---|---|
| GCP project | `vantagex-ac-215` (number 977384219102, "VantageX - AC 215") | org harvard.edu | Billed to the course education credits | Live |
| GCS bucket | `gs://vantagex-ac215-data` | US multi-region, private | DVC remote `gs://vantagex-ac215-data/dvc_store` | Live |
| GCS bucket | `gs://vantagex-ac215-pipelines` | us-central1, private (public access prevention, uniform access), objects deleted after 30 days | Vertex AI's own files for the trend model: `staging/`, `pipeline_root/` (run metadata). Separate because the pipeline service requires bucket-wide read/write on `pipeline_root` for its service account | Live |
| Cloud SQL instance | `vantagex-db` · connection `vantagex-ac-215:us-central1:vantagex-db` | us-central1-a | Postgres 17, `db-f1-micro`, 10 GB SSD, daily backups 08:00 UTC, deletion protection, IAM DB auth on | Live |
| Cloud SQL database | `vantagex` (on `vantagex-db`) | | App data (Drizzle migrations in `src/frontend/drizzle/`) | Live |
| Artifact Registry | `us-central1-docker.pkg.dev/vantagex-ac-215/vantagex` | us-central1 | Container images `web`, `api`, `ingest`, `collect`, `trends`, `trend-api` (tag = git short sha), built with Cloud Build | Live |
| Service account | `vantagex-web@vantagex-ac-215.iam.gserviceaccount.com` | | Runtime identity of the web app | Live |
| Service account | `vantagex-api@vantagex-ac-215.iam.gserviceaccount.com` | | Runtime identity of the ML API | Live |
| Cloud Run service | `vantagex-web` · **https://vantagex-web-977384219102.us-central1.run.app** | us-central1 | Next.js app; image `web:<tag>`; 1 vCPU / 1 GiB, 0–3 instances; Direct VPC egress (network `default`, private ranges only) to reach the ML API | Live |
| ML API | container `api` on VM `vantagex-ml`, `http://10.128.0.2:8080` (VPC only) | us-central1-a | FastAPI: `/retrieve`, `/draft`, `/stats/formats` | Live |
| Compute Engine VM | `vantagex-ml` · internal `10.128.0.2` (kept across restarts) · external ephemeral, SSH only | us-central1-a | e2-standard-2 (2 vCPU, 8 GB) for serving, resized to n2-highcpu-16 for ingest jobs; Debian 12, 40 GB pd-balanced, deletion protection; runs Chroma + ML API (+ ingest job) with docker compose | Live |
| Service account | `vantagex-collect@vantagex-ac-215.iam.gserviceaccount.com` | | Runtime identity of the trend-data collector jobs; object admin on `gs://vantagex-ac215-data` limited to the `trends/` prefix (IAM condition), reads its three secrets | Live |
| Service account | `vantagex-collect-scheduler@vantagex-ac-215.iam.gserviceaccount.com` | | Used by Cloud Scheduler; may only start the collector jobs and, once deployed, the job `trends-retrain` (`roles/run.invoker` on each job) | Live |
| Cloud Run jobs | `collect-daily`, `collect-freeze`, `collect-check`, `collect-backfill` | us-central1 | Trend data collection from arXiv, Hacker News, GitHub, Hugging Face, Bluesky; image `collect:latest` (`src/collect`) | Live |
| Cloud Scheduler | `collect-daily-trigger` (05:17 UTC), `collect-freeze-trigger` (Sun 09:47 UTC), `collect-check-trigger` (11:23 UTC) | us-central1 | Starts the jobs above | Live |
| GCS prefix | `gs://vantagex-ac215-data/peers/` | | Peer-snapshot aggregates, no post text: `<snapshot>/format_stats.json` (one per snapshot, written by `deploy/vm/peer-stats.sh`); the ML API serves the one of the snapshot its index holds at `GET /stats/formats` | Pending (first run) |
| GCS prefix | `gs://vantagex-ac215-data/trends/` | | `raw/`, `runs/`, `frozen/<snapshot>/`, `frozen/LATEST.json` (see `src/collect/README.md`); trend model: `runs/vertex/<snapshot>-<time>/` (custom job), `runs/pipeline/<snapshot>-<time>/` (pipeline), `serving/latest/trends.json` (served by the trend API), `retrain/<snapshot>.json` (marker: the retrain job submitted the pipeline for this data version; holds the pipeline job name, image tag and time. Delete it to let the job submit that version again) | Live (`retrain/` appears with the first run of `trends-retrain`) |
| Service account | `vantagex-trends@vantagex-ac-215.iam.gserviceaccount.com` | | Runtime identity of the trend model's Vertex AI custom job and pipeline (`src/trends/vertex`) and of the Cloud Run Job `trends-retrain` | Live |
| Service account | `vantagex-trend-api@vantagex-ac-215.iam.gserviceaccount.com` | | Runtime identity of Cloud Run `vantagex-trend-api` | Live |
| Vertex AI custom jobs | `trends-train-<snapshot>-<time>` | us-central1 | One-off training run: features (+5 null versions) → train (gate, W&B) → score; image `trends:<git sha>`, e2-standard-8, no GPU | Created per run |
| Vertex AI pipeline | `vantagex-trends` runs `trends-<snapshot>-<time>` | us-central1 | features ×6 → train (gate) → score → publish `trends/serving/latest/trends.json`; definition `src/trends/vertex/pipeline.py` | Created per run |
| Cloud Run job | `trends-retrain` | us-central1 | Automatic retraining: `python vertex/retrain.py` submits the pipeline above for the newest frozen data version unless its marker `trends/retrain/<snapshot>.json` exists; image `trends:<git sha>`, runs as `vantagex-trends`, 1 vCPU / 1 GiB, 15 min limit, 1 retry; env `WANDB_ENTITY`, `GOOGLE_CLOUD_PROJECT`. Flow: [ms5/auto_retraining.md](ms5/auto_retraining.md) | Live |
| Cloud Scheduler | `trends-retrain-trigger` (every day 12:17 UTC) | us-central1 | Starts `trends-retrain` after the Sunday freeze window (09:47 UTC + 2 h limit); as `vantagex-collect-scheduler` | Live |
| Cloud Run service | `vantagex-trend-api` · **https://vantagex-trend-api-977384219102.us-central1.run.app** | us-central1 | Trend API (`src/trend_api`): `/health`, `/meta`, `/trends`, `/trends/{name}`, `/docs`; image `trend-api:<git sha>`; public (`allUsers` invoker), read-only, 0–2 instances, 1 vCPU / 512 MiB; reads `trends/serving/latest/trends.json` | Live |
| GKE cluster | `vantagex-gke` (Autopilot, Workload Identity) · namespace `vantagex` | us-central1 | Runs the web app (Deployment `web`, 2 replicas) and the trend API (Deployment `trend-api`, 1 replica, in-cluster only); manifests in `deploy/k8s/`, set up by `deploy/k8s/setup.sh` | Live |
| Static IP | `vantagex-web-ip` · **http://136.111.68.51** | us-central1 | Public address of the web app on the cluster (Service `web`, external load balancer, plain http). Email sign-in only: Google OAuth needs an https callback on a domain name | Live |
| Service account + Workload Identity pool | `vantagex-ci-deploy@vantagex-ac-215.iam.gserviceaccount.com` · pool `github`, provider `github-actions` | global | Lets GitHub Actions of `jiangdiw/ac215_VantageX` deploy (`deploy.yml`): `roles/container.developer` on the project, `roles/artifactregistry.writer` on repo `vantagex`; no key file. Setup commands: [ms5/ci_cd.md](ms5/ci_cd.md#one-time-setup-of-the-login-workload-identity-federation) | Live (created 2026-12-12) |
| Firewall rule | `vantagex-gke-to-ml` | network `default` | Lets the cluster's pod range reach the ML API on VM `vantagex-ml` (tcp:8080 only) | Live |

### Secret Manager (all replicated in us-central1 only, per the harvard.edu location policy)

| Secret | Value | Read by |
|---|---|---|
| `vantagex-db-postgres-password` | `postgres` superuser password (admin only; apps use IAM auth) | project Owners |
| `vantagex-better-auth-secret` | Session signing secret (generated) | `vantagex-web` |
| `vantagex-demo-user-password` | Password of the shared demo account (generated) | `vantagex-web` |
| `vantagex-google-client-id` | Google OAuth client id | `vantagex-web` |
| `vantagex-google-client-secret` | Google OAuth client secret | `vantagex-web` |
| `vantagex-anthropic-api-key` | Claude API key for drafting | `vantagex-api` (VM `.env`, read at boot) |
| `vantagex-github-token` | GitHub fine-grained token (public repositories, read-only); has an expiry date | `vantagex-collect` |
| `vantagex-bluesky-credential-key` | AES-256 key (32 random bytes, base64; `openssl rand -base64 32`) that encrypts each user's Bluesky app password. Changing it makes saved connections unreadable, so users would have to reconnect | `vantagex-web` |
| `vantagex-bsky-identifier` | Bluesky handle used for search | `vantagex-collect`, `vantagex-web` (live search) |
| `vantagex-bsky-app-password` | Bluesky app password (revocable) | `vantagex-collect`, `vantagex-web` (live search) |
| `vantagex-wandb-api-key` | Weights & Biases API key (entity `xiaoruoqi01-harvard-university`, project `vantagex-trends`) | `vantagex-trends` (read by `trends/cloud.py` at train time) |

Read a value (Owners only): `gcloud secrets versions access latest --secret=<name>`.
Add a value: `printf %s "<value>" | gcloud secrets versions add <name> --data-file=-`.

### IAM roles granted

| Principal | Roles |
|---|---|
| 5 team members | Project Owner |
| `vantagex-web` | `roles/cloudsql.client`, `roles/cloudsql.instanceUser`, `roles/logging.logWriter`, secret accessor on its 7 secrets |
| `vantagex-api` (runtime identity of VM `vantagex-ml`) | `roles/logging.logWriter`, `roles/storage.objectViewer` on the bucket, `roles/artifactregistry.reader` on repo `vantagex`, secret accessor on `vantagex-anthropic-api-key` |
| `vantagex-trends` | `roles/storage.objectAdmin` on bucket `vantagex-ac215-pipelines`, `roles/aiplatform.user`, `roles/logging.logWriter`, `roles/storage.objectAdmin` on the bucket with condition `trends-prefix` (objects under `trends/` and listing them, same rule as `vantagex-collect`), `roles/artifactregistry.reader` on repo `vantagex`, secret accessor on `vantagex-wandb-api-key`, `roles/iam.serviceAccountUser` on itself (pipeline steps run as it) |
| `vantagex-trend-api` | `roles/storage.objectViewer` on the bucket with condition `trends-serving-prefix` (objects under `trends/serving/` only) |
| Kubernetes service accounts `vantagex/web`, `vantagex/trend-api` (cluster `vantagex-gke`) | `roles/iam.workloadIdentityUser` on `vantagex-web` and `vantagex-trend-api` respectively: pods act as those service accounts, with no keys |


## Containers

| Container | Source | Image | Runs on (now → target) | Status |
|---|---|---|---|---|
| web | `src/frontend/Dockerfile` | `…/vantagex/web:<git sha>` | Cloud Run `vantagex-web` and GKE `vantagex-gke` (Deployment `web`) | Live |
| api | `src/api/Dockerfile` | `…/vantagex/api:<git sha>` | VM `vantagex-ml` (compose service `api`, port 8080, VPC only) | Live |
| crawl | `src/crawl/` (Dockerfile to add) | `…/vantagex/crawl` | laptop (`make crawl`) → Cloud Run Job (scheduled) | CLI live; container pending |
| ingest | `src/ingest/Dockerfile` | `…/vantagex/ingest:<git sha>` | VM `vantagex-ml` (compose profile `jobs`, run by `deploy/vm/load-snapshot.sh`) | Live (one-off job) |
| retrieve | `src/retrieve/Dockerfile` | `…/vantagex/retrieve` | docker compose (one-off example) → merged into api | Runs on sample data |
| chroma | upstream `chromadb/chroma:1.0.0` | — | VM `vantagex-ml` (compose service `chroma`, data in `/var/lib/vantagex/chroma`, port 8000 bound to localhost) → GKE + PVC (MS5) | Live |
| postgres | managed, **no container in the cloud** | — | Cloud SQL `vantagex-db` (local alternative: `postgres:16` via `DATABASE_URL`) | Live |
| trends | `src/trends/Dockerfile` (context `src/`, `src/trends/cloudbuild.yaml`) | `…/vantagex/trends:<git sha>` and `:latest` | Vertex AI custom job / pipeline steps (`python -m trends …`) | Live |
| trend-api | `src/trend_api/Dockerfile` | `…/vantagex/trend-api:<git sha>` | Cloud Run `vantagex-trend-api` and GKE `vantagex-gke` (Deployment `trend-api`) | Live |


## Database (Cloud SQL)

- **Auth:** IAM database authentication; no app passwords. Each person connects as their Google email, the web app as
  `vantagex-web@vantagex-ac-215.iam`. The `postgres` superuser password sits in Secret Manager for admin tasks only.
- **Role model:** every login is a member of the group role `vantagex_app`; connections run `SET ROLE vantagex_app`
  (`DB_ROLE`), so tables are owned by the group, not by whoever ran the migration.
- **Connecting:** the app and scripts use the Cloud SQL Node connector (`src/frontend/src/db/index.ts`): set
  `CLOUD_SQL_INSTANCE`, `DB_NAME`, `DB_IAM_USER` and have ADC (`gcloud auth application-default login`). No IP allowlist.
- **Schema / migrations:** `src/frontend/src/db/schema.ts` → `npm run db:generate` → commit `src/frontend/drizzle/*.sql`
  → `npm run db:migrate`. Never edit an applied migration.
- **Tables:** `user`, `session`, `account`, `verification` (Better Auth), `profile`, `retrieval_run`, `draft_run`, `material`, `bluesky_account` (encrypted app password per user), `published_post` (history of posts published to Bluesky), `saved_draft` (drafts saved from Ideas, to publish later).
- **Browse data:** `npm run db:studio` (Drizzle Studio) with the same env, or Cloud Console → SQL → vantagex-db → Cloud SQL Studio.
- **Add a teammate as a DB user:** `gcloud sql users create <email> --instance=vantagex-db --type=cloud_iam_user`, then as
  `postgres`: `GRANT vantagex_app TO "<email>";` (see `src/frontend/scripts/db-bootstrap.sql`).

## Environment variables

### Web app (`vantagex-web`)

| Variable | Source | Value |
|---|---|---|
| `BETTER_AUTH_URL` | env (`deploy/web.env.yaml`) | `https://vantagex-web-977384219102.us-central1.run.app` |
| `BETTER_AUTH_SECRET` | secret `vantagex-better-auth-secret` | — |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | secrets `vantagex-google-client-id` / `-secret` | — |
| `DEMO_USER_EMAIL` / `DEMO_USER_PASSWORD` | env / secret `vantagex-demo-user-password` | `demo@vantagex.app` |
| `CLOUD_SQL_INSTANCE`, `DB_NAME`, `DB_IAM_USER`, `DB_ROLE` | env | `vantagex-ac-215:us-central1:vantagex-db`, `vantagex`, `vantagex-web@vantagex-ac-215.iam`, `vantagex_app` |
| `BACKEND_URL` | env | `http://10.128.0.2:8080` (ML API on the VM; empty = demo retrieval and demo drafts) |
| `BLUESKY_CREDENTIAL_KEY` | secret `vantagex-bluesky-credential-key` | — (encrypts users' Bluesky app passwords; unset = connecting and publishing return an error) |
| `TREND_API_URL` | env (`deploy/web.env.yaml`) | `https://vantagex-trend-api-977384219102.us-central1.run.app` (trend API on Cloud Run; empty = demo trend suggestions). Public API, no secret |

Local development: copy `src/frontend/.env.example` to `src/frontend/.env.local` (git-ignored).

### ML API (container `api` on VM `vantagex-ml`)

Set in `deploy/vm/compose.yaml`; `deploy/api.env.yaml` keeps the same values for a future Cloud Run deployment.

| Variable | Source | Value |
|---|---|---|
| `ANTHROPIC_API_KEY` | secret `vantagex-anthropic-api-key`, read by `deploy/vm/startup.sh` into `/var/lib/vantagex/.env` | unset → mock drafter |
| `CLAUDE_MODEL`, `CLAUDE_EFFORT` | compose | `claude-opus-5-5`, `medium` |
| `CHROMA_HOST`, `CHROMA_PORT` | compose | `chroma`, `8000` (compose network) |
| `EMBED_MODEL` | compose | `Qwen/Qwen3-Embedding-0.6B` |
| `PEER_STATS_PREFIX` | default in code | `gs://vantagex-ac215-data/peers` (format stats per snapshot, read with the VM's service account, which already has `roles/storage.objectViewer` on the bucket) |
| `API_TAG`, `INGEST_TAG` | instance metadata `api-tag`, `ingest-tag` → `.env` | git short sha of the image |

## API surface (web app)

| Route | Auth | Purpose |
|---|---|---|
| `GET/POST /api/auth/*` | — | Better Auth: email sign-up/in, Google OAuth + callback `/api/auth/callback/google`, link Google, sessions |
| `POST /api/retrieve` | session | `{query, k}` → similar peer posts + knn; proxies to `BACKEND_URL/retrieve` or demo data; stored in `retrieval_run` |
| `GET/PUT/DELETE /api/bluesky` | session (writes: not the demo account) | Connection to the user's own Bluesky account. PUT `{identifier, appPassword}` logs in first and stores the app password encrypted (table `bluesky_account`); GET returns only the handle; DELETE removes the connection |
| `GET/POST /api/saved-drafts`, `DELETE /api/saved-drafts/[id]` | session (writes: not the demo account) | Drafts saved from the Ideas page (table `saved_draft`); each can be published or deleted |
| `POST /api/bluesky/publish` | session (not the demo account) | Multipart `text`, `confirm=yes` (required), `media` (up to 4 JPEG/PNG/WebP images of 1 MB, or one MP4 of 30 MB). Posts to the user's own account with their app password, stores the post in `published_post`, returns its address. Media is sent on, not stored. Requests above 32 MB are refused |
| `POST /api/search/live` | session | `{query, k}` → live Bluesky posts from `app.bsky.feed.searchPosts` (sort `top`, no similarity or baseline); uses `BSKY_IDENTIFIER` / `BSKY_APP_PASSWORD`; not stored |
| `POST /api/drafts` | session | `{idea, n, context_k, material_ids}` → candidate posts; loads the user's publishable sources from the database and proxies to `BACKEND_URL/draft` with their text, or returns demo drafts; stored in `draft_run` |
| `GET /api/trends` | session | The trend model's top 3 names for the "Trending in AI" row on the Ideas page: calls `TREND_API_URL/trends?view=lasting`, skips generic names (macOS, NumPy …), cached 5 minutes per instance; 502 when the trend API is down (the row then hides) |
| `GET/POST /api/materials`, `PATCH/DELETE /api/materials/:id` | session (writes: not the demo account) | Source library in table `material` (no ML API): add a `note`, a PDF `file` or a `url` (https link to a PDF; arXiv/OpenReview pages become their PDF). A PDF's text is extracted in the web app (`unpdf`); the file is not kept. 100,000 characters per source, 50 sources per user. Links are downloaded by the web app (public addresses only, 20 MB, 3 redirects, 30 s) |
| `GET /api/health` | — | Liveness probe |

Contracts: `src/frontend/src/lib/retrieval-contract.ts`, `src/frontend/src/lib/drafts-contract.ts` (the Python API must match).

## Deploying

### Images (Cloud Build)

```bash
TAG=$(git rev-parse --short HEAD)
gcloud builds submit src/frontend --tag us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/web:$TAG
gcloud builds submit src/api      --tag us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/api:$TAG
gcloud builds submit src/ingest   --tag us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/ingest:$TAG
make trends-image                 # gcloud builds submit src --config src/trends/cloudbuild.yaml (needs src/collect too)
make trend-api-image              # gcloud builds submit src/trend_api --tag …/trend-api:$TAG
```
Each service has a `.gcloudignore` so only source is uploaded. Streaming build logs to the terminal fails for this project (default logs bucket) even when the build succeeds, so `make trends-image` / `make trend-api-image` submit with `--async` and wait for the status (`src/trends/vertex/cloud_build.sh`); build logs are in Console → Cloud Build → History. Use the default (global) build pool; the regional pool
queued indefinitely for this project.

### Web app (Cloud Run)

```bash
gcloud run deploy vantagex-web --region us-central1 \
  --image us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/web:$TAG \
  --service-account vantagex-web@vantagex-ac-215.iam.gserviceaccount.com \
  --env-vars-file deploy/web.env.yaml \
  --set-secrets BETTER_AUTH_SECRET=vantagex-better-auth-secret:latest,DEMO_USER_PASSWORD=vantagex-demo-user-password:latest,GOOGLE_CLIENT_ID=vantagex-google-client-id:latest,GOOGLE_CLIENT_SECRET=vantagex-google-client-secret:latest,BSKY_IDENTIFIER=vantagex-bsky-identifier:latest,BSKY_APP_PASSWORD=vantagex-bsky-app-password:latest,BLUESKY_CREDENTIAL_KEY=vantagex-bluesky-credential-key:latest \
  --network default --subnet default --vpc-egress private-ranges-only \
  --allow-unauthenticated --port 3000 --memory 1Gi --cpu 1 --min-instances 0 --max-instances 3
```
`--set-secrets` **replaces** the whole list, so always pass all seven (leaving out the Google pair removes "Sign in with
Google" from the live site; `--update-secrets` only adds). Database changes go first: from `src/frontend`,
`npm run db:migrate` (needs a Google login that is a member of `vantagex_app`; the `material` table came with migration
`0001`, the Bluesky tables with `0002`, the `saved_draft` table with `0003`). Deploy the ML API before the web app, so the new web app's `sources` field is understood.
Use the canonical URL above (it is `BETTER_AUTH_URL`); the alias `*.a.run.app` URL fails the auth origin check.

### Kubernetes (`vantagex-gke`)
```bash
make k8s-setup                      # one-time: cluster, address, Workload Identity, firewall rule, secret web-secrets
make web-image                      # build web:<git sha> (trend-api: make trend-api-image)
make k8s-deploy WEB_TAG=<git sha>   # kubectl apply -k deploy/k8s, set the image, wait for the rollout
make k8s-status                     # deployments, pods, services
make k8s-scale REPLICAS=4           # manual scaling of the web app (DEPLOYMENT=trend-api for the API)
```
Cluster `vantagex-gke` (us-central1), namespace `vantagex`, manifests `deploy/k8s/`, images
`us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/<component>:<git short sha>`. Connect with
`gcloud container clusters get-credentials vantagex-gke --region us-central1` (needs `kubectl` and
`gke-gcloud-auth-plugin`: `gcloud components install kubectl gke-gcloud-auth-plugin`).
The web pods read the same database and secrets as Cloud Run: Cloud SQL through the connector with IAM auth
(Workload Identity → `vantagex-web`), secrets copied from Secret Manager into Secret `web-secrets` by `setup.sh`
(run it again after a secret changes, then `kubectl -n vantagex rollout restart deployment/web`). The ML API and Chroma
stay on the VM; the pods call `http://10.128.0.2:8080`. Database migrations still go first (`npm run db:migrate`).
Details and the scaling demonstration: [ms5/kubernetes.md](ms5/kubernetes.md).

**Normally nobody runs these commands: a merge to `main` deploys.** `.github/workflows/deploy.yml` builds `web` and
`trend-api` for the merged commit, pushes them, applies `deploy/k8s` with those tags and waits for the rollout
([ms5/ci_cd.md](ms5/ci_cd.md#deployment-to-gke)). **Do not run `make k8s-deploy` or `kubectl apply -k deploy/k8s`
without `WEB_TAG` / `TREND_API_TAG`:** `deploy/k8s/kustomization.yaml` pins older tags, so a bare apply rolls the live
cluster back to them.

### ML VM (`vantagex-ml`)

| What | How |
|---|---|
| Services | `deploy/vm/compose.yaml` (chroma, api; ingest as a job), stored as instance metadata `vantagex-compose` |
| Boot | `deploy/vm/startup.sh` (metadata `startup-script`): installs Docker, logs in to Artifact Registry, reads the Claude key from Secret Manager into `/var/lib/vantagex/.env`, starts chroma + api |
| New API / ingest image | `gcloud compute instances add-metadata vantagex-ml --zone us-central1-a --metadata api-tag=$TAG,ingest-tag=$TAG` then `gcloud compute ssh vantagex-ml --zone us-central1-a --command "sudo google_metadata_script_runner startup"` |
| Load a data snapshot | `deploy/vm/load-snapshot.sh <snapshot>` (copies `posts_flat.jsonl` from the DVC remote, runs ingest, restarts the API, after first publishing the snapshot's format stats with `deploy/vm/peer-stats.sh`) |
| Publish format stats only | `deploy/vm/peer-stats.sh <snapshot>`: reads `posts_flat.jsonl` from the DVC remote, writes `gs://vantagex-ac215-data/peers/<snapshot>/format_stats.json` (aggregates only). The ML API serves it at `GET /stats/formats` once its index holds that snapshot; the web app caches it for an hour |
| Resize for ingest | Embedding is CPU-bound (torch uses one thread per physical core; e2-standard-2 has one). Before a full ingest: `gcloud compute instances stop vantagex-ml --zone us-central1-a && gcloud compute instances set-machine-type vantagex-ml --zone us-central1-a --machine-type n2-highcpu-16 && gcloud compute instances start vantagex-ml --zone us-central1-a`; afterwards the same with `e2-standard-2`. Services come back on boot. |
| Retrieval example | `deploy/vm/retrieval-example.sh "<query>" [source_text] > docs/ms2/retrieval_example.md` |
| Call the API locally | `gcloud compute ssh vantagex-ml --zone us-central1-a -- -L 8080:localhost:8080`, then `BACKEND_URL=http://localhost:8080` in `src/frontend/.env.local` |
| Logs | `gcloud compute ssh vantagex-ml --zone us-central1-a --command "sudo docker logs --tail 100 vantagex_api_1"` |
| Data on disk | `/var/lib/vantagex/{chroma,hf_cache,data,outputs}` on the boot disk |
| Stop billing when idle | `gcloud compute instances stop vantagex-ml --zone us-central1-a` (Cloud Run then gets errors from `/api/retrieve` and `/api/drafts`) |

### Trend model (Vertex AI) and trend API (Cloud Run)

Details: [src/trends/README.md](../src/trends/README.md), [src/trend_api/README.md](../src/trend_api/README.md).

| What | How |
|---|---|
| One training run (custom job) | `make trends-vertex-job SNAPSHOT=20261102` (`ARGS=--dry-run` prints the job spec). Reads `trends/frozen/<snapshot>` and writes `trends/runs/vertex/<snapshot>-<time>/`, logs the run to W&B |
| Pipeline | `make trends-pipeline SNAPSHOT=20261102` (`ARGS=--no-publish` keeps the served file). Steps run image `trends:<TAG>` (default: the current git commit, so build it first with `make trends-image`). Fails at `train` when the model misses its gate; otherwise publishes `trends/serving/latest/trends.json` |
| Automatic retraining | Deployed 2026-12-12 with image `trends:054ca7a`. To redeploy: `make trends-image`, then `make trends-retrain-deploy STEP=iam`, `STEP=job`, `STEP=schedule` (`deploy/trends/deploy-retrain.sh`; read it first). The job needs no new role on `vantagex-trends`: it lists `trends/frozen/`, writes `trends/retrain/<snapshot>.json` and submits the pipeline as itself, all covered by its roles in "IAM roles granted" above. By hand: `gcloud run jobs execute trends-retrain --region us-central1`, or locally `make trends-retrain ARGS=--dry-run`. Run a version again: add `--args=vertex/retrain.py,--snapshot,<snapshot>,--force`. Flow and gate: [ms5/auto_retraining.md](ms5/auto_retraining.md) |
| Storage access | Steps read and write `gs://` paths through the Cloud Storage API (`src/trends/trends/cloud.py`), not the `/gcs/` FUSE mount: the mount needs bucket-level permissions and failed with an I/O error for `vantagex-trends`, which may only touch objects under `trends/` |
| Watch | Console → Vertex AI → Training → Custom jobs / Pipelines (each step's logs); W&B project `xiaoruoqi01-harvard-university/vantagex-trends` |
| Deploy the API | `make trend-api-image && make trend-api-deploy` (Cloud Run `vantagex-trend-api`, env `TRENDS_JSON=gs://vantagex-ac215-data/trends/serving/latest/trends.json`). New scores need no redeploy: the API reloads the file within 5 minutes |
| API logs | Console → Cloud Run → `vantagex-trend-api` → Logs, or `gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="vantagex-trend-api" AND jsonPayload.event="request"' --limit 20`. One JSON line per request (`httpRequest`, `latency_ms`, `endpoint`, `items_returned`); errors with tracebacks also appear in Error Reporting |

## Manual setup (needs a person in the Console)

1. **Google OAuth (sign-in with Google).** Console → Google Auth Platform (APIs & Services → OAuth consent screen):
   - Audience: **External**. While "Testing", only listed test users (≤100) can sign in; after **Publish app**
     (In production) anyone with a Google account can. We only request `openid email profile`, which needs no Google review.
     ("Internal" would limit sign-in to harvard.edu accounts; that excludes the course staff's other accounts.)
   - Clients → Create client → Web application. Authorized JavaScript origins: `http://localhost:3000` and
     `https://vantagex-web-977384219102.us-central1.run.app`. Authorized redirect URIs: the same two origins +
     `/api/auth/callback/google`.
   - Store the values: `printf %s "<client id>" | gcloud secrets versions add vantagex-google-client-id --data-file=-`
     and the same for `vantagex-google-client-secret`; for local dev also put them in `src/frontend/.env.local`.
   - Redeploy `vantagex-web` with the two extra `--set-secrets` entries (see Deploying → Web app).
2. **Anthropic API key** (drafting, ML API): `printf %s "<key>" | gcloud secrets versions add vantagex-anthropic-api-key --data-file=-`,
   then re-run the VM startup script (see Deploying → ML VM); `/health` then reports `"drafter": "claude"`.
3. **Each teammate, once:** `gcloud auth application-default login`, copy `src/frontend/.env.example` to `.env.local`,
   set `DB_IAM_USER` to their Google email (their IAM DB user already exists), `npm run db:migrate` is not needed (shared DB).

## Cost (approximate, list prices)

| Item | Cost |
|---|---|
| Cloud SQL `db-f1-micro` + 10 GB SSD + backups | ~$10–12 / month |
| GCS (~50 MB) | < $0.01 / month |
| Secret Manager (11 secrets) | < $0.80 / month |
| Cloud Run | pay per request; free tier covers development |
| GKE Autopilot `vantagex-gke` | cluster fee ~$0.10 / hour (the first cluster of a billing account is free) + pods (3 × 0.25 vCPU / 0.5 GiB ≈ $0.04 / hour) + load balancer and static IP ≈ $0.03 / hour; delete the cluster after the course |
| Vertex AI trend model | custom job ~$0.10 per run (e2-standard-8, ~20 min); pipeline ~$0.20–0.30 per run; nothing when idle |
| VM `vantagex-ml` e2-standard-2 + 40 GB disk | ~$0.07 / hour running (~$50 / month if always on); ~$4 / month stopped (disk) |
