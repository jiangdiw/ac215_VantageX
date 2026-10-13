# Infrastructure

Single source of truth for every cloud resource, container and environment variable.
Update this page whenever a resource is created, renamed or removed. Data procedures: [data_workflow.md](data_workflow.md);
project-level GCP setup: [gcp_setup.md](gcp_setup.md).

## Architecture

```mermaid
flowchart LR
  B[Browser]
  subgraph GCP["GCP project vantagex-ac-215 · us-central1"]
    W["Cloud Run: vantagex-web<br/>Next.js: UI, auth, user data"]
    SQL[("Cloud SQL: vantagex-db<br/>Postgres 17: users, profiles, runs")]
    API["Cloud Run: vantagex-api<br/>FastAPI: retrieve, score, draft<br/>(planned)"]
    VM["Compute Engine: vantagex-chroma<br/>ChromaDB: peer post vectors<br/>(planned)"]
    GCS[("GCS: vantagex-ac215-data<br/>DVC remote dvc_store")]
    CRAWL["Crawl job<br/>make crawl"]
    INGEST["Ingest job<br/>clean, label, chunk, embed"]
  end
  APIFY["Apify actor<br/>xquik/x-tweet-scraper"]
  CLAUDE["Anthropic API<br/>Claude"]

  B -->|HTTPS| W
  W -->|Drizzle over Cloud SQL connector, IAM auth| SQL
  W -->|server-side HTTPS| API
  API --> VM
  API --> CLAUDE
  CRAWL --> APIFY
  CRAWL -->|dvc push| GCS
  GCS -->|dvc pull| INGEST
  INGEST --> VM
```

- The browser talks only to the web app. The web app is the only writer of user data (Postgres) and calls the ML API server-side.
- The ML API never touches user tables; it returns results, the web app stores them (`retrieval_run`, `draft_run`).
- Raw and canonical post data live only in the private bucket (DVC); Chroma is a derived index that can be rebuilt from it.

## Resource inventory

| Resource | ID / address | Location | Purpose | Status |
|---|---|---|---|---|
| GCP project | `vantagex-ac-215` (number 977384219102, "VantageX - AC 215") | org harvard.edu | Billed to the course education credits | Live |
| GCS bucket | `gs://vantagex-ac215-data` | US multi-region, private | DVC remote `gs://vantagex-ac215-data/dvc_store` | Live |
| Cloud SQL instance | `vantagex-db` · connection `vantagex-ac-215:us-central1:vantagex-db` | us-central1-a | Postgres 17, `db-f1-micro`, 10 GB SSD, daily backups 08:00 UTC, deletion protection, IAM DB auth on | Live |
| Cloud SQL database | `vantagex` (on `vantagex-db`) | | App data (Drizzle migrations in `src/frontend/drizzle/`) | Live |
| Artifact Registry | `us-central1-docker.pkg.dev/vantagex-ac-215/vantagex` | us-central1 | Container images | Live (empty) |
| Service account | `vantagex-web@vantagex-ac-215.iam.gserviceaccount.com` | | Runtime identity of the web app | Live |
| Service account | `vantagex-api@vantagex-ac-215.iam.gserviceaccount.com` | | Runtime identity of the ML API | Live |
| Cloud Run service | `vantagex-web` | us-central1 | Next.js app | Planned |
| Cloud Run service | `vantagex-api` | us-central1 | FastAPI ML API | Planned |
| Compute Engine VM | `vantagex-chroma` | us-central1 | ChromaDB container + persistent disk | Planned (needs approval: ~$0.07/h) |
| Apify | actor `xquik/x-tweet-scraper`, Starter plan ($19/month credit) | external | Post collection | Live |

### Secret Manager (all replicated in us-central1 only, per the harvard.edu location policy)

| Secret | Value | Read by |
|---|---|---|
| `vantagex-db-postgres-password` | `postgres` superuser password (admin only; apps use IAM auth) | project Owners |
| `vantagex-better-auth-secret` | Session signing secret (generated) | `vantagex-web` |
| `vantagex-demo-user-password` | Password of the shared demo account (generated) | `vantagex-web` |
| `vantagex-google-client-id` | Google OAuth client id | `vantagex-web` · **to be added** |
| `vantagex-google-client-secret` | Google OAuth client secret | `vantagex-web` · **to be added** |
| `vantagex-anthropic-api-key` | Claude API key for drafting | `vantagex-api` · **to be added** |

Read a value (Owners only): `gcloud secrets versions access latest --secret=<name>`.
Add a value: `printf %s "<value>" | gcloud secrets versions add <name> --data-file=-`.

### IAM roles granted

| Principal | Roles |
|---|---|
| 5 team members | Project Owner |
| `vantagex-web` | `roles/cloudsql.client`, `roles/cloudsql.instanceUser`, `roles/logging.logWriter`, secret accessor on its 4 secrets |
| `vantagex-api` | `roles/logging.logWriter`, `roles/storage.objectViewer` on the bucket, secret accessor on `vantagex-anthropic-api-key` |

## Containers

| Container | Source | Image | Runs on (now → target) | Status |
|---|---|---|---|---|
| web | `src/frontend/Dockerfile` | `…/vantagex/web` | dev server → Cloud Run `vantagex-web` → GKE (MS5) | Built locally (standalone); not deployed |
| api | `src/api/` (to create) | `…/vantagex/api` | → Cloud Run `vantagex-api` | Contract defined (`/retrieve`, `/draft`); not built |
| crawl | `src/crawl/` (Dockerfile to add) | `…/vantagex/crawl` | laptop (`make crawl`) → Cloud Run Job (scheduled) | CLI live; container pending |
| ingest | `src/ingest/Dockerfile` | `…/vantagex/ingest` | docker compose → VM / Cloud Run Job | Runs on sample data |
| retrieve | `src/retrieve/Dockerfile` | `…/vantagex/retrieve` | docker compose (one-off example) → merged into api | Runs on sample data |
| chroma | upstream `chromadb/chroma:1.0.0` | — | docker compose → VM `vantagex-chroma` → GKE + PVC (MS5) | Compose only |
| postgres | managed, **no container in the cloud** | — | Cloud SQL `vantagex-db` (local alternative: `postgres:16` via `DATABASE_URL`) | Live |

## Database (Cloud SQL)

- **Auth:** IAM database authentication; no app passwords. Each person connects as their Google email, the web app as
  `vantagex-web@vantagex-ac-215.iam`. The `postgres` superuser password sits in Secret Manager for admin tasks only.
- **Role model:** every login is a member of the group role `vantagex_app`; connections run `SET ROLE vantagex_app`
  (`DB_ROLE`), so tables are owned by the group, not by whoever ran the migration.
- **Connecting:** the app and scripts use the Cloud SQL Node connector (`src/frontend/src/db/index.ts`): set
  `CLOUD_SQL_INSTANCE`, `DB_NAME`, `DB_IAM_USER` and have ADC (`gcloud auth application-default login`). No IP allowlist.
- **Schema / migrations:** `src/frontend/src/db/schema.ts` → `npm run db:generate` → commit `src/frontend/drizzle/*.sql`
  → `npm run db:migrate`. Never edit an applied migration.
- **Tables:** `user`, `session`, `account`, `verification` (Better Auth), `profile`, `retrieval_run`, `draft_run`.
- **Browse data:** `npm run db:studio` (Drizzle Studio) with the same env, or Cloud Console → SQL → vantagex-db → Cloud SQL Studio.
- **Add a teammate as a DB user:** `gcloud sql users create <email> --instance=vantagex-db --type=cloud_iam_user`, then as
  `postgres`: `GRANT vantagex_app TO "<email>";` (see `src/frontend/scripts/db-bootstrap.sql`).

## Environment variables

### Web app (`vantagex-web`)

| Variable | Source | Value |
|---|---|---|
| `BETTER_AUTH_URL` | env (`deploy/web.env.yaml`) | Public URL of the service (set after first deploy) |
| `BETTER_AUTH_SECRET` | secret `vantagex-better-auth-secret` | — |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | secrets `vantagex-google-client-id` / `-secret` | — |
| `DEMO_USER_EMAIL` / `DEMO_USER_PASSWORD` | env / secret `vantagex-demo-user-password` | `demo@vantagex.app` |
| `CLOUD_SQL_INSTANCE`, `DB_NAME`, `DB_IAM_USER`, `DB_ROLE` | env | `vantagex-ac-215:us-central1:vantagex-db`, `vantagex`, `vantagex-web@vantagex-ac-215.iam`, `vantagex_app` |
| `BACKEND_URL` | env | URL of `vantagex-api` (empty = demo retrieval and demo drafts) |

Local development: copy `src/frontend/.env.example` to `src/frontend/.env.local` (git-ignored).

### ML API (`vantagex-api`, planned)

| Variable | Source | Value |
|---|---|---|
| `ANTHROPIC_API_KEY` | secret `vantagex-anthropic-api-key` | — |
| `CLAUDE_MODEL`, `CHROMA_HOST`, `CHROMA_PORT`, `EMBED_MODEL`, `DATA_VERSION`, `GCS_BUCKET` | env (`deploy/api.env.yaml`) | see file |

## API surface (web app)

| Route | Auth | Purpose |
|---|---|---|
| `GET/POST /api/auth/*` | — | Better Auth: email sign-up/in, Google OAuth + callback `/api/auth/callback/google`, link Google, sessions |
| `POST /api/retrieve` | session | `{query, k}` → similar peer posts + knn; proxies to `BACKEND_URL/retrieve` or demo data; stored in `retrieval_run` |
| `POST /api/drafts` | session | `{idea, n, context_k, material_ids}` → candidate posts; proxies to `BACKEND_URL/draft` or demo drafts; stored in `draft_run` |
| `GET /api/health` | — | Liveness probe |

Contracts: `src/frontend/src/lib/retrieval-contract.ts`, `src/frontend/src/lib/drafts-contract.ts` (the Python API must match).

## Deploying the web app (Cloud Run)

```bash
gcloud services enable cloudbuild.googleapis.com
gcloud builds submit src/frontend --tag us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/web:$(git rev-parse --short HEAD)
gcloud run deploy vantagex-web --region us-central1 \
  --image us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/web:$(git rev-parse --short HEAD) \
  --service-account vantagex-web@vantagex-ac-215.iam.gserviceaccount.com \
  --env-vars-file deploy/web.env.yaml \
  --set-secrets BETTER_AUTH_SECRET=vantagex-better-auth-secret:latest,DEMO_USER_PASSWORD=vantagex-demo-user-password:latest,GOOGLE_CLIENT_ID=vantagex-google-client-id:latest,GOOGLE_CLIENT_SECRET=vantagex-google-client-secret:latest \
  --allow-unauthenticated
```
After the first deploy, put the service URL in `BETTER_AUTH_URL` and add `<URL>/api/auth/callback/google` to the OAuth client.

## Manual setup (needs a person in the Console)

1. **Google OAuth (sign-in with Google).** Console → Google Auth Platform (APIs & Services → OAuth consent screen):
   - Audience: **External**. While "Testing", only listed test users (≤100) can sign in; after **Publish app**
     (In production) anyone with a Google account can. We only request `openid email profile`, which needs no Google review.
     ("Internal" would limit sign-in to harvard.edu accounts; that excludes the course staff's other accounts.)
   - Clients → Create client → Web application. Authorized JavaScript origins: `http://localhost:3000` (+ the Cloud Run URL).
     Authorized redirect URIs: `http://localhost:3000/api/auth/callback/google` (+ `<Cloud Run URL>/api/auth/callback/google`).
   - Store the values: `printf %s "<client id>" | gcloud secrets versions add vantagex-google-client-id --data-file=-`
     and the same for `vantagex-google-client-secret`; for local dev also put them in `src/frontend/.env.local`.
2. **Anthropic API key** (drafting, ML API): `printf %s "<key>" | gcloud secrets versions add vantagex-anthropic-api-key --data-file=-`.
3. **Each teammate, once:** `gcloud auth application-default login`, copy `src/frontend/.env.example` to `.env.local`,
   set `DB_IAM_USER` to their Google email (their IAM DB user already exists), `npm run db:migrate` is not needed (shared DB).

## Cost (approximate, list prices)

| Item | Cost |
|---|---|
| Cloud SQL `db-f1-micro` + 10 GB SSD + backups | ~$10–12 / month |
| GCS (~50 MB) | < $0.01 / month |
| Secret Manager (6 secrets) | < $0.50 / month |
| Cloud Run | pay per request; free tier covers development |
| Apify Starter | $19 credit / month (personal) |
