# VantageX — Application Design Document

Part of [VantageX](README.md). The README explains what the project is and how to run it; this document is the
architecture view. It describes the system as deployed from `main` (written for MS4, updated for MS5): what each
component does, how data moves between them, how a change reaches production, and the main design decisions with what
each one cost us. The MS4 submission of this document is kept unchanged in [docs/ms4/](docs/ms4/application_design.md).
Resource names, env vars and deploy commands are kept in one place, [docs/infrastructure.md](docs/infrastructure.md);
UI rules are in [docs/ui_spec.md](docs/ui_spec.md). This document links to them instead of repeating them.

| Live | Link |
|---|---|
| Web app on Cloud Run (Google or email sign-in, or the demo account) | https://vantagex-web-977384219102.us-central1.run.app |
| Web app on Kubernetes, GKE (email or demo sign-in) | http://136.111.68.51 |
| Trend API (public, read-only) | https://vantagex-trend-api-977384219102.us-central1.run.app · [/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs) |

Where each part of the design document is answered:

| Design document item | Section |
|---|---|
| User interface mockups / wireframes and primary user flows | [2](#2-user-interface-and-primary-user-flow) |
| Solution architecture | [3](#3-solution-architecture) |
| Technical architecture (technologies, frameworks, patterns) | [4](#4-technical-architecture) |
| Data flow diagram (ingestion → preprocessing → model → API → frontend) | [5](#5-data-flows) |
| Sequence diagrams | [5.1](#51-trending-row), [5.5](#55-drafting) |
| API contract summary | [6](#6-api-contract-summary) |
| Code organization | [7](#7-code-organization) |
| Design decisions | [10](#10-design-decisions-and-trade-offs) |
| Deployment, scaling and how a change reaches production (MS5) | [3](#3-solution-architecture), [5.8](#58-deploying-a-change-cicd), [10](#10-design-decisions-and-trade-offs) (D13 to D16) |
| Automatic retraining behind a validation gate (MS5) | [5.7](#57-automatic-retraining) |
| Publishing to Bluesky (MS5) | [5.9](#59-publishing-to-bluesky) |

## 1. What the application does

VantageX helps AI researchers write social media posts about their work that land with their own community.
A signed-in user can:

1. **See what is trending.** The Ideas page shows the trend model's top 3 "lasting" names this week ("Trending in AI").
2. **Look up evidence.** For an idea, search either among posts by tracked AI researchers ("Search among researchers",
   with % match and engagement relative to the author's usual) or live on Bluesky ("Search live on Bluesky").
3. **Keep sources.** Upload a PDF, paste a paper link (arXiv, OpenReview or any https PDF) or write a note in the Source
   library, and mark each one `publishable` (may be used in drafts) or `internal` (never leaves the database).
4. **Draft.** Claude writes candidate posts. Facts come only from the idea and the selected publishable sources;
   researcher posts inform format and angle only. Each draft says which sources and posts it used.
5. **Publish.** Save a draft, connect their own Bluesky account with an app password, and publish it (text, or up to
   four images). Published posts are listed on the Published page.

The Overview page shows the trend radar (the trend model's top names per platform with their weekly mentions), the
user's recent activity and a get-started checklist.

## 2. User interface and primary user flow

The interface follows the MS1 high-fidelity workspace mock: a dark, content-first workspace with a left sidebar and
one primary action per view. Tokens, components and states are specified in [docs/ui_spec.md](docs/ui_spec.md).

### Screens

| Screen | Route | What is on it |
|---|---|---|
| Sign in | `/signin` | "Continue with Google", email + password (sign in or create an account), "Open the demo workspace (no account needed)" |
| Ideas and drafts | `/ideas` | "Trending in AI" row (3 pills); idea box; "Search among researchers" and "Search live on Bluesky" with a Top 3 / 5 / 10 selector; result cards; source picker; **Draft** (primary); draft candidates with their evidence and "Facts from <source>"; **Save** and **Publish** on a draft; saved drafts and history of past runs |
| Source library | `/library` | Add a source (upload a PDF, paste a link, write a note); list of sources with kind, size, pages, "truncated" mark and a `publishable` / `internal` switch; delete |
| Account | `/account` | Profile (display name, handle, topics); sign-in methods (connect Google, set a password); **Bluesky publishing** (connect or disconnect an account with a handle and an app password) |
| Overview | `/overview` | Trend radar (top names per platform and their weekly mentions), recent activity, get-started checklist |
| Trends | `/trends`, `/trends/[name]` | All ranked names with the model's reasons; one page per name with 16 weeks of counts per source |
| Published | `/published` | Every post published from the workspace, with its Bluesky link |

### Primary user flow

```mermaid
flowchart LR
  S["Sign in<br/>/signin"] --> L["Source library<br/>add a PDF, link or note;<br/>mark publishable / internal"]
  S --> I["Ideas<br/>click a trending name"]
  L --> I
  I --> LV["Live Bluesky results<br/>for that name"]
  LV --> E["Edit the idea"]
  E --> R["Search among researchers<br/>% match, × author's usual"]
  R --> P["Pick sources"]
  P --> D["Draft<br/>3 candidates with evidence<br/>and 'Facts from' each source"]
  D --> H["Saved in history<br/>(draft_run)"]
```

1. **Sign in** with Google, email + password, or the shared read-only demo account.
2. **Add sources** (optional) in the Source library: a PDF of the paper, its arXiv link, or a short note. Mark
   anything confidential as `internal`.
3. **Pick a topic** on Ideas: click a trending name. The idea box fills with "Write a post about <name>" and a live
   Bluesky search shows what people are saying about it now.
4. **Check the evidence**: rewrite the idea and run "Search among researchers" to see how similar posts by AI
   researchers performed relative to each author's usual.
5. **Draft**: choose which publishable sources to use (none selected = all of them) and press Draft. Three candidates
   come back, each with the researcher posts that shaped its format and the sources its facts come from.
6. **Publish** (optional): save a draft, edit it, and publish it to the user's connected Bluesky account.

### Usability basics

| Requirement | How the UI meets it |
|---|---|
| Responsive layout | 240px sidebar on desktop; below 768px it collapses to a top bar with icon-only navigation; the review panel stacks below the main column on narrow screens |
| Loading indicators | Spinner inside the button that was pressed (only that one of the two search buttons); previous results stay visible, dimmed, while refreshing |
| Error states | A bordered card with a plain-language message (for example "Live Bluesky search is unavailable right now."), never a status code or stack trace |
| Empty states | "No similar posts found." / "No posts on Bluesky match this search."; an empty Source library explains how to add the first source |
| Honest labels | "Demo data" badge on demo results; "Live index" / "Bluesky search" badges say where results came from |

### Interface choice: a drafting studio, not a chat

The usual LLM interface is a chat. VantageX uses a form ("studio") instead: one idea in, several candidate posts out,
side by side, each with its citations. Writing a post is a choose-between-options task, and every claim must be traceable
to a source or a researcher post, so the drafts come back whole as structured JSON (validated against a schema) rather
than as a streamed chat reply. The cost is that there is no token-by-token streaming; the Draft button shows a spinner
for the few seconds Claude takes.

### Screenshots

Taken at MS4 from the application running locally with `make up` (synthetic sample posts, synthetic trend scores,
mock drafter, local Postgres): the frontend calling the ML API, the trend API and the database end to end. Researcher
handles are masked (`@s***d`) as in production. The Overview, Trends and Published pages were added or reworked in
MS5; the Overview as served by the Kubernetes cluster is shown in [section 3](#3-solution-architecture).

**Sign in.** Google, email + password, or the shared demo workspace.

![Sign-in screen](docs/ms4/images/signin.png)

**Source library.** A PDF (text extracted, 2 pages), a publishable note and an internal note.

![Source library with a PDF and two notes, one internal](docs/ms4/images/library.png)

**Ideas: trending row.** The trend API's top names ("as of" the scored week), above the idea box.

![Ideas page with the Trending in AI row](docs/ms4/images/ideas_trending.png)

**Search among researchers.** Similar posts with % match and engagement × the author's usual, and the resonance
estimate knn(x) on the right.

![Researcher search results](docs/ms4/images/ideas_researchers.png)

**Draft.** Three candidates; each shows "Facts from" the publishable source it used and the researcher post that
shaped its format. The internal note is never cited. The run is saved in "Recent drafts".

![Three draft candidates with their sources and format references](docs/ms4/images/ideas_drafts.png)

The interface follows the MS1 high-fidelity workspace mock ([ui_spec.md](docs/ui_spec.md)); the mock itself is not in
this repository. The screens above keep its layout: sidebar, one primary action per view, evidence beside every claim.

## 3. Solution architecture

### Logical view

What talks to what, whatever it runs on. The web app and the trend API each run as the same image on two runtimes (Cloud
Run and Kubernetes); the second diagram shows where.

```mermaid
flowchart LR
  U[Browser]

  W["Web app (Next.js 16)<br/>UI, auth, route handlers, sources,<br/>Bluesky publishing"]
  TA["Trend API (FastAPI)<br/>read-only"]

  subgraph VM["VM vantagex-ml (VPC only)"]
    API["ML API (FastAPI)<br/>/retrieve, /draft<br/>Qwen3-Embedding-0.6B"]
    CH[("ChromaDB<br/>researcher-post index")]
  end

  SQL[("Cloud SQL Postgres<br/>users, profiles, sources, drafts,<br/>runs, Bluesky links, published posts")]
  GCS[("GCS vantagex-ac215-data<br/>DVC store · trends/")]

  subgraph BATCH["Batch (scheduled or on demand)"]
    COL["collect<br/>Cloud Run Jobs, daily + weekly freeze"]
    RT["trends-retrain job<br/>Cloud Scheduler, daily"]
    TR["trend model<br/>Vertex AI pipeline + W&B,<br/>validation gate"]
    CR["crawl (Bluesky researchers)<br/>+ ingest (clean, label, embed)"]
  end

  BSKY["Bluesky API"]
  CLAUDE["Anthropic API<br/>Claude"]
  PAPERS["arXiv / OpenReview /<br/>any https PDF"]

  U -->|HTTPS| W
  W -->|IAM auth| SQL
  W -->|private VPC egress| API
  W -->|"HTTP(S)"| TA
  W -->|"searchPosts; publish with the user's app password"| BSKY
  W -->|download PDF, guarded| PAPERS
  API --> CH
  API --> CLAUDE
  TA -->|reads trends.json| GCS
  COL --> GCS
  RT -->|"newest frozen version,<br/>once"| TR
  GCS --> TR
  TR -->|"publish only if the gate passes:<br/>trends/serving/latest"| GCS
  CR -->|snapshot via DVC| GCS
  GCS -->|load-snapshot.sh| CH
```

### Where it runs, and how a change gets there

```mermaid
flowchart LR
  DEV["Pull request"] --> CI["GitHub Actions<br/>tests on every PR"]
  CI -->|"merge to main"| DEP["deploy.yml<br/>build, push, roll out"]
  DEP --> AR[("Artifact Registry<br/>web:&lt;sha&gt;, trend-api:&lt;sha&gt;")]
  DEP -->|"kubectl apply -k deploy/k8s<br/>keyless login (Workload Identity Federation)"| K

  subgraph K["GKE Autopilot: vantagex-gke, namespace vantagex"]
    KW["Deployment web, 2 replicas<br/>Service: public load balancer"]
    KT["Deployment trend-api, 1 replica<br/>Service: ClusterIP"]
    KW --> KT
  end

  AR --> K
  KW --> SQL[("Cloud SQL")]
  KW -->|"VPC, firewall rule vantagex-gke-to-ml"| ML["VM vantagex-ml<br/>ML API + Chroma"]
  CRUN["Cloud Run: vantagex-web, vantagex-trend-api<br/>same images, deployed by hand"] --> SQL
  CRUN --> ML
```

The Overview served by the cluster (demo account; data from Cloud SQL, trend radar from the `trend-api` pods in the cluster):

![The web app served from the GKE cluster](docs/ms5/images/k8s_overview.jpg)

The design follows four rules:

- **The browser talks only to the web app.** Every other service is called server-side by the web app's route handlers,
  which check the session first (`src/frontend/src/lib/dal.ts`).
- **The web app is the only place that knows about users.** It is the only writer of Postgres. The ML API and the trend API
  never see a user id and store nothing per user; the web app stores what they return (`retrieval_run`, `draft_run`).
- **Offline work and online work are separate.** Data collection, training and indexing run as batch jobs that write
  versioned files. The online services read those files and never retrain or re-crawl on a request.
- **One image, two runtimes.** The same `web` and `trend-api` images run on Cloud Run and on GKE, against the same database,
  so an account works on both addresses. Only the GKE deployment is updated automatically; see
  [D13](#10-design-decisions-and-trade-offs).

## 4. Technical architecture

### Technologies

| Layer | Technologies |
|---|---|
| Frontend and web backend | Next.js 16 (App Router, Server Components, Cache Components, Route Handlers), React 19, TypeScript, Tailwind CSS 4, lucide icons; Better Auth (sessions, Google OAuth); Drizzle ORM + `pg` + Cloud SQL Node connector; zod (contracts); `unpdf` (PDF text); AES-256-GCM (Node `crypto`) for stored Bluesky credentials |
| ML and trend APIs | Python 3.12, FastAPI, Pydantic 2, uvicorn; Anthropic Python SDK (Claude `claude-opus-5-5`); sentence-transformers + PyTorch (CPU); ChromaDB client |
| Data science | Qwen3-Embedding-0.6B (frozen); ChromaDB 1.0.0; pandas / NumPy / pyarrow; scikit-learn (logistic regression); Vertex AI custom jobs and pipelines (KFP); Weights & Biases; DVC |
| Storage | Cloud SQL Postgres 17 (app data); GCS (DVC store, trend data, served scores); Chroma on a persistent disk (vectors) |
| Runtime and infrastructure | Docker (one image per service); **GKE Autopilot** with Kubernetes manifests applied by kustomize (web app, trend API) and Workload Identity (pods act as service accounts, no key files); Cloud Run (web app, trend API, collector and retraining jobs); Compute Engine VM (ML API + Chroma, docker compose); Cloud Scheduler; Secret Manager; Artifact Registry; Cloud Build; Cloud Logging |
| CI/CD | GitHub Actions: per-component workflows, cross-component and browser end-to-end tests, and `deploy.yml` (build, push, `kubectl apply -k`, rollout check); keyless login to GCP with Workload Identity Federation |
| Quality | ESLint, flake8; vitest + Testing Library, unittest / pytest, Playwright; coverage.py, `@vitest/coverage-v8`, 70 % line coverage required in CI (see [docs/testing.md](docs/testing.md), [docs/ci.md](docs/ci.md), [docs/ms5/ci_cd.md](docs/ms5/ci_cd.md)) |

### Design patterns

| Pattern | Where | Why |
|---|---|---|
| Backend for frontend | The web app's route handlers (`src/frontend/src/app/api/*`) are the only entry point for the browser and call every other service server-side | One place for auth, validation, storage and error wording; the ML API stays private |
| Data Access Layer | `src/frontend/src/lib/dal.ts` | Every session check goes through one module, instead of trusting the optimistic redirect in `proxy.ts` |
| Contract-first API schemas | zod in `src/frontend/src/lib/*-contract.ts`, Pydantic in `src/api/app/schemas.py` and `src/trend_api` | Both sides validate every request and response; a mismatch fails loudly in tests |
| Stateless services | ML API and trend API store nothing per user | They can be restarted, scaled or replaced without migrating user data |
| Batch scoring, serve a file | Trend model writes `trends.json`; the trend API only reads it | Weekly inputs; fast, cheap serving with no model in the API image |
| Adapters | `src/crawl/adapters/` (one per source), `src/collect/collect/sources/` (one module per platform) | Downstream code reads one canonical schema, so a new source is one new adapter |
| Injected I/O for tests | `fetch` and clock functions passed as options (e.g. `liveSearch(..., { fetch })`; `fetchImpl` and `now` in `trends.ts`) | Unit tests run offline with fakes instead of mocking modules |
| Graceful fallbacks | Demo retrieval and drafts without `BACKEND_URL`; mock drafter without an Anthropic key; trending row hidden when the trend API fails | The app runs locally with no credentials, and one failing service does not take down the page |
| Immutable, versioned data | DVC snapshots, frozen trend versions, `data_version` on every result | Every result shown can be traced to the data behind it |
| Validation gate before publish | The trend pipeline's `publish` step depends on `score`, which depends on `train`; a model that fails the gate stops the run before anything is copied | A bad weekly model can never replace the one being served |
| Declarative deployment, rolling update | Kubernetes Deployments with readiness probes and `maxUnavailable: 0` (`deploy/k8s/`) | A new version receives traffic only after `/api/health` answers; a broken image leaves the old pods serving |
| Idempotent triggers | The retraining job writes a marker object per data version with an "only if absent" write | Daily triggers, repeated triggers and two runs at once submit a given version at most once |

### Components

| Component | Code | Runs on | Responsibility | State it owns |
|---|---|---|---|---|
| Web app | `src/frontend` (Next.js 16, React 19, Tailwind 4, Better Auth, Drizzle) | Cloud Run `vantagex-web` (0–3 instances) and GKE Deployment `web` (2 replicas) | UI; sign-in (Google, email + password, shared read-only demo account); route handlers under `/api/*`; PDF text extraction (`unpdf`); link download; live Bluesky search; trending row and trend radar; saved drafts; publishing to the user's Bluesky account | All user data in Cloud SQL |
| App database | schema `src/frontend/src/db/schema.ts`, migrations `src/frontend/drizzle/` | Cloud SQL `vantagex-db` (Postgres 17) | Users and sessions, profiles, sources (`material`), retrieval and draft history | — |
| ML API | `src/api` (FastAPI) | Container on VM `vantagex-ml`, reachable only inside the VPC | `POST /retrieve`: embed the query, top-k researcher posts + knn(x). `POST /draft`: retrieve, then Claude writes N candidates grounded in the request's sources | None per user; reads Chroma |
| Vector DB | upstream `chromadb/chroma:1.0.0` | Container on the same VM | Peer index: one vector per researcher post (snapshot `20261128-bluesky-api`, 3,212 vectors) | Derived; rebuilt from DVC |
| Trend API | `src/trend_api` (FastAPI) | Cloud Run `vantagex-trend-api` (public) and GKE Deployment `trend-api` (1 replica, reachable only inside the cluster) | `/trends?view=lasting`, `/trends/{name}`, `/meta`, `/health`; reloads the published scores within 5 minutes | None; reads `trends/serving/latest/trends.json` |
| Kubernetes cluster | `deploy/k8s/` (kustomize), `deploy/k8s/setup.sh` | GKE Autopilot `vantagex-gke`, namespace `vantagex` | Runs `web` and `trend-api`; public address `http://136.111.68.51` through a load balancer; pods use Workload Identity; scaling is manual (`make k8s-scale`) | Kubernetes Secret `web-secrets`, copied from Secret Manager by the setup script |
| CI/CD | `.github/workflows/` | GitHub Actions | Tests every pull request; a merge to `main` builds, pushes and rolls out `web` and `trend-api` to the cluster | None; logs in with a short-lived token |
| Trend data collection | `src/collect` | Cloud Run Jobs + Cloud Scheduler | Daily collection from arXiv, Hacker News, GitHub, Hugging Face, Bluesky; weekly immutable versions | `gs://…/trends/raw`, `frozen/` |
| Trend model | `src/trends` | Vertex AI custom job / pipeline, W&B | Features → train (gated by a null test) → score → publish | `gs://…/trends/runs`, `serving/` |
| Retraining trigger | `src/trends/vertex/retrain.py`, `deploy/trends/deploy-retrain.sh` | Cloud Run Job `trends-retrain`, started daily by Cloud Scheduler | Finds the newest frozen data version; if it has no marker yet, submits the pipeline for it | Marker objects `gs://…/trends/retrain/<snapshot>.json` |
| Researcher posts | `src/crawl`, `src/ingest` | Laptop (crawl), VM job (ingest) | Crawl the tracked accounts into a DVC snapshot; clean, label (engagement vs the author's usual), embed into Chroma | DVC snapshots in GCS |

Details of the trend side (data, model, pipeline, monitoring) are in [docs/ms3](docs/ms3/README.md).

## 5. Data flows

End to end, from ingestion to the screen. The two pipelines meet only in the web app.

```mermaid
flowchart LR
  subgraph ING["Ingestion"]
    A1["Bluesky API<br/>tracked researchers"]
    A2["arXiv · HN · GitHub ·<br/>Hugging Face · Bluesky"]
    A3["User uploads<br/>PDF · link · note"]
  end
  subgraph PRE["Preprocessing"]
    B1["crawl → post.v2 snapshot (DVC)<br/>ingest: clean, label y, chunk"]
    B2["collect → weekly frozen version<br/>features: names, counts, label"]
    B3["web app: PDF text,<br/>100k-char limit"]
  end
  subgraph MOD["Model / inference"]
    C1["Qwen3 embeddings<br/>→ Chroma"]
    C2["trend model (Vertex AI)<br/>→ trends.json"]
    C3["Claude drafts"]
  end
  subgraph APIS["APIs"]
    D1["ML API<br/>/retrieve /draft"]
    D2["trend API<br/>/trends"]
  end
  W["Web app<br/>/api/* route handlers"] --> F["Frontend<br/>Ideas, Source library"]

  A1 --> B1 --> C1 --> D1
  A2 --> B2 --> C2 --> D2
  A3 --> B3 --> SQL[("Postgres<br/>material")]
  D1 --> C3
  SQL -->|publishable sources| D1
  D1 --> W
  D2 --> W
  SQL --> W
```

### 5.1 Trending row

```mermaid
sequenceDiagram
  participant B as Browser
  participant W as Web app
  participant T as Trend API
  participant G as GCS
  B->>W: GET /api/trends (session)
  alt cached (5 min, per instance)
    W-->>B: top 3 names
  else
    W->>T: GET /trends?view=lasting
    T->>G: (reloads trends.json at most every 5 min)
    T-->>W: ranked names with reasons and "as of" week
    W->>W: skip generic names (macOS, NumPy …), keep 3
    W-->>B: top 3 names
  end
```

If the trend API fails, `/api/trends` answers 502 and the row is hidden; nothing else on the page depends on it.
The Overview's trend radar works the same way through `GET /api/trends/radar?source=` (top names on one platform with
their weekly counts); if it fails, only that card shows an error.
Clicking a name fills the idea box with "Write a post about <name>" and runs a live Bluesky search for just the
name (`src/frontend/src/lib/live-query.ts` removes the instruction).

### 5.2 Search among researchers

1. The browser posts `{query, k}` to `/api/retrieve`.
2. The web app forwards it to `BACKEND_URL/retrieve` on the VM.
3. The ML API embeds the query with Qwen3-Embedding-0.6B, takes the top-k posts from Chroma (chunks merged per post)
   and computes knn(x), the similarity-weighted mean engagement of the 20 most similar labeled posts from the last 30 days.
4. The web app masks author handles (`src/frontend/src/lib/anonymize.ts`), stores the run with its `data_version` in
   `retrieval_run`, and returns it. Cards show % match and "× author's usual".

### 5.3 Search live on Bluesky

1. The browser posts `{query, k}` to `/api/search/live`.
2. The web app logs in to Bluesky with the server's app password (`com.atproto.server.createSession`), calls
   `app.bsky.feed.searchPosts` (sort `top`) and maps the posts to the same result shape, with no score and no baseline.
3. Results show the handle and a "View on Bluesky" link. They are not stored and are never used as draft references.

### 5.4 Adding a source

| Input | Path in the web app | Limits |
|---|---|---|
| PDF file | `POST /api/materials` (multipart) → `unpdf` extracts the text → the file is discarded | 20 MB, 300 pages; scanned PDFs (no text layer) are refused |
| Paper link | arXiv / OpenReview pages are rewritten to their PDF URL → the web app downloads it → same as a file | https only, public addresses only (checked on every DNS lookup and redirect), ≤ 3 redirects, 30 s, 20 MB |
| Note | Title + text | Refused above 100,000 characters |

Every source is stored whole in table `material` (owner, title, kind, permission, text, character count, pages,
`truncated`). PDF text longer than 100,000 characters is cut and marked as truncated. A user can keep 50 sources.
The demo account is read-only.

### 5.5 Drafting

```mermaid
sequenceDiagram
  participant B as Browser
  participant W as Web app
  participant DB as Cloud SQL
  participant A as ML API
  participant C as Chroma
  participant L as Claude
  B->>W: POST /api/drafts {idea, n, context_k, material_ids}
  W->>DB: load the user's publishable sources (selected ones, or all)
  W->>W: fit to 100,000 chars in total (shorten evenly, note which)
  W->>A: POST /draft {idea, n, context_k, sources[{material_id, title, text}]}
  A->>C: similar researcher posts (format references)
  A->>L: system prompt + idea + <author_sources> + posts, JSON-schema output
  L-->>A: N candidates, each citing source ids and post ids
  A->>A: drop citations to unknown ids
  A-->>W: drafts + model + data_version
  W->>DB: insert draft_run
  W-->>B: drafts, "Facts from <source>"
```

`internal` sources are never read for drafting. Without `ANTHROPIC_API_KEY` the ML API runs a deterministic mock
drafter through the same flow (`model: null`), which is what the tests use.

### 5.6 Offline data paths

- **Researcher posts:** `make crawl` (Bluesky public API, `post.v2` schema) → immutable snapshot → `make data-push`
  (DVC → GCS) → `deploy/vm/load-snapshot.sh <snapshot>` on the VM (clean, label, embed, upsert into Chroma).
  The snapshot name is stored on every vector as `data_version` and returned with every result.
- **Trends:** `collect-daily` → weekly `collect-freeze` (immutable version) → Vertex AI pipeline (features ×6 → train
  with gate → score → publish `trends/serving/latest/trends.json`) → the trend API picks it up without a redeploy.
  Since MS5 the pipeline is started automatically for each new version ([5.7](#57-automatic-retraining)).

### 5.7 Automatic retraining

```mermaid
flowchart TD
  F["Cloud Run Job collect-freeze<br/>Sundays 09:47 UTC"] -->|"writes trends/frozen/&lt;snapshot&gt;/, manifest.json last"| V[("gs://…/trends/frozen/")]
  S["Cloud Scheduler trends-retrain-trigger<br/>every day 12:17 UTC"] --> J["Cloud Run Job trends-retrain"]
  V --> J
  J -->|"newest version already has a marker"| X["nothing to do"]
  J -->|"no marker: create it, then submit"| P["Vertex AI pipeline"]
  P --> T{"train: validation gate"}
  T -->|"passed"| SC["score"] --> PU["publish to trends/serving/latest/"] --> API["trend API reloads within 5 minutes"]
  T -->|"failed"| N["run ends; score and publish do not run;<br/>the previous scores keep being served"]
```

The trigger runs daily rather than weekly so that a late or hand-made freeze is picked up the next day; on days without a
new version the job exits in seconds. A version is submitted once: the job creates a marker object for it with an
"only if absent" write before submitting, so repeated or simultaneous triggers do nothing. The gate passes only if the
best model has ROC-AUC ≥ 0.55, permutation p < 0.025 and is at least 2 standard deviations above the date-shuffled null
runs. A failed gate is a real result on that data, not an error to retry, so the marker stays and the next weekly
version is tried as usual. The consequence is visible in the product: when the newest version fails, the Trend radar
keeps showing the week of the last version that passed (`as_of_week` in the trend API's `/health`). Details and the
recorded runs: [docs/ms5/auto_retraining.md](docs/ms5/auto_retraining.md).

### 5.8 Deploying a change (CI/CD)

```mermaid
sequenceDiagram
  participant D as Developer
  participant GH as GitHub
  participant CI as Test workflows
  participant DP as deploy.yml
  participant AR as Artifact Registry
  participant K as GKE cluster
  D->>GH: open a pull request
  GH->>CI: lint, tests under coverage (≥ 70 %), docker build,<br/>cross-component tests, end-to-end tests
  CI-->>GH: green check or red X on the PR
  D->>GH: merge to main (after review)
  GH->>DP: push to main (web app, trend API or deploy/k8s changed)
  DP->>DP: log in to GCP with a short-lived GitHub token
  DP->>AR: build and push web and trend-api images tagged with the commit
  DP->>K: kubectl apply -k deploy/k8s with those two tags
  K->>K: roll pods one at a time; a pod gets traffic after /api/health answers
  DP->>K: wait for the rollout, then call /api/health on the public address
  DP-->>GH: success, or a red step that names where it stopped
```

Pull requests only test; nothing is deployed from them. The login uses Workload Identity Federation: GitHub proves which
repository and workflow is running, and GCP lets it act as the service account `vantagex-ci-deploy`, which may push
images to the registry and deploy to the cluster and nothing else. No key is stored in GitHub. If the new image does not
become healthy, the rolling update never takes the old pods away, so the site keeps serving the previous version and the
workflow fails. Setup, the coverage rule and troubleshooting: [docs/ms5/ci_cd.md](docs/ms5/ci_cd.md).

### 5.9 Publishing to Bluesky

```mermaid
sequenceDiagram
  participant B as Browser
  participant W as Web app
  participant DB as Cloud SQL
  participant BS as Bluesky
  Note over B,BS: Connect (once)
  B->>W: PUT /api/bluesky {identifier, appPassword}
  W->>BS: createSession (checks the login)
  W->>DB: store handle, DID and the app password encrypted (AES-256-GCM)
  Note over B,BS: Publish
  B->>W: POST /api/bluesky/publish (text, confirm=yes, images or one video)
  W->>DB: load the stored credentials, decrypt with BLUESKY_CREDENTIAL_KEY
  W->>BS: createSession, uploadBlob for each image, createRecord (post)
  BS-->>W: post address (uri, cid)
  W->>DB: insert published_post
  W-->>B: link to the post
```

Rules enforced on both the dialog and the API (`src/frontend/src/lib/bluesky-rules.ts`): at most 300 characters
(graphemes, as Bluesky counts), links are turned into clickable facets, up to 4 images (JPEG, PNG or WebP, 1 MB each) or
one MP4 video (30 MB, below Cloud Run's request limit; video upload is untested). The post is public, so the API refuses a
request without `confirm=yes`. The demo account is read-only and cannot connect or publish. The user's app password is
encrypted before storage and never returned; the key lives in Secret Manager, not in the database. If the history write
fails after the post went out, the user still gets a success, because the post is live.

## 6. API contract summary

All bodies are JSON unless noted. Validation lives in the contract files named under each table.

### Web app (`vantagex-web`, called by the browser; every route except auth and health needs a session)

| Method and path | Request | Response |
|---|---|---|
| `GET/POST /api/auth/*` | Better Auth (sign-up, sign-in, Google OAuth callback, sessions) | Better Auth |
| `GET /api/trends` | — | `{mode, as_of_week, items: [{name, display, score, sources[], reason}]}` (top 3); `502` when the trend API is down |
| `GET /api/trends/radar` | `source` = `all` / `arxiv` / `hackernews` / `github` / `huggingface` | `{mode, as_of_week, source, weeks[], items: [{…trend fields, values[], since}]}`; `502` when the trend API is down |
| `POST /api/retrieve` | `{query (≥3 chars), k (1–20)}` | `{mode, query, k, data_version, results: [post], knn: {value, n_used}}`; authors masked |
| `POST /api/search/live` | `{query, k}` | Same shape as `/api/retrieve`; `similarity` 0, `y` null, `url` to Bluesky; `data_version: "bluesky-live"` |
| `GET /api/drafts` | — | `{runs: [...]}`: the user's past draft runs |
| `GET /api/drafts/:id` | — | One stored draft run |
| `POST /api/drafts` | `{idea (10–4000 chars), n (1–8, default 3), context_k (0–20, default 5), material_ids[] (≤20; empty = all publishable)}` | `{mode, model, data_version, drafts: [{id, text, rationale, evidence_post_ids[], evidence_source_ids[], score}], evidence: {posts[], sources: [{material_id, title, chars}]}, sources_cut[]}` |
| `GET /api/materials` | — | `{read_only, materials: [{material_id, title, source, chars, kind, pages, url, truncated, permission, added_at}]}` |
| `POST /api/materials` | multipart form: `file` (PDF), or `url`, or `note` + `title`; optional `permission` | The new material; `4xx` with a plain-language `error` (`403` for the demo account) |
| `PATCH /api/materials/:id` | `{permission: "publishable" \| "internal"}` | The updated material |
| `DELETE /api/materials/:id` | — | `204` |
| `GET /api/saved-drafts` | — | The user's saved drafts, newest first |
| `POST /api/saved-drafts` | `{text (1–4000 chars), idea (≤4000)}` | The saved draft (`201`); `403` for the demo account |
| `DELETE /api/saved-drafts/:id` | — | `204`, or `404` when the draft is not the user's |
| `GET /api/bluesky` | — | Whether a Bluesky account is connected (`connected`, `handle`) and how many posts were published; never a secret |
| `PUT /api/bluesky` | `{identifier, appPassword}` | Connects the account once Bluesky accepts the login; the app password is stored encrypted and never returned |
| `DELETE /api/bluesky` | — | Removes the stored connection; posts already on Bluesky stay |
| `POST /api/bluesky/publish` | multipart form: `text`, `confirm=yes`, `media[]` (≤ 4 images, or one MP4 video) | `{uri, cid, url, handle}`; `400` without `confirm=yes` or on a rule violation, `409` when no account is connected or Bluesky rejects the saved password, `413` when the attachments are too large |
| `GET /api/bluesky/posts` | — | The user's most recent posts published from the workspace, with their Bluesky addresses |
| `GET /api/health` | — | Liveness (also the Kubernetes readiness and liveness probe) |

Contracts: `src/frontend/src/lib/retrieval-contract.ts`, `drafts-contract.ts`, `materials-contract.ts`, `trends-contract.ts`, `saved-drafts-contract.ts`; posting rules: `bluesky-rules.ts`. Routes under `/api/bluesky/*` and `/api/saved-drafts/*` return `403` for the demo account.

`post` = `{post_id, author, author_followers, created_at, text, similarity, y, likes, reposts, replies, quotes, url, media[], quoted}`.

### ML API (`src/api`, VPC only, called by the web app)

| Method and path | Request | Response |
|---|---|---|
| `GET /health` | — | `{status, index_size, data_version, drafter: <model id> \| "mock"}` |
| `GET /stats/formats` | — | Format statistics of the loaded snapshot (aggregates only), used by the web app |
| `POST /retrieve` | `{query (3–2000 chars), k (1–20, default 5)}` | `{mode: "live", query, k, data_version, results: [post], knn: {value, n_used}}`; `503` if the index is not loaded |
| `POST /draft` | `{idea (10–4000 chars), n (1–8), context_k (0–20), sources: [{material_id, title, text}] (≤50, ≤100,000 chars in total)}` | `{mode, model, data_version, drafts[], evidence: {posts[], sources[]}}`; `422` above the size cap, `502` if Claude fails, `503` if the index is not loaded |

Contracts: `src/api/app/schemas.py`. Interactive docs: FastAPI's `/docs` on the API.

### Trend API (`src/trend_api`, public, read-only)

| Method and path | Request | Response |
|---|---|---|
| `GET /health` | — | `{status, as_of_week, data_version, model_version, items}`; `503` when no scores are loaded |
| `GET /meta` | — | Data, feature and model versions; evaluation gate; how to read the score |
| `GET /trends` | `view` = `lasting` (default) / `new` / `all`; `source`; `min_score` (0–1); `limit` (1–100, default 20); `offset` | `{as_of_week, view, total, items: [{rank, name, display, source, detected_week, weeks_ago, lasting_score, burst_z, n_sources_last_4_weeks, sources_last_4_weeks[], reasons[]}]}` |
| `GET /trends/{name}` | — | Every recent detection of the name with its reasons, and 16 weeks of counts per source; `404` if not scored |

Full reference and examples: [src/trend_api/README.md](src/trend_api/README.md) and the live
[/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs) (OpenAPI, from MS3).

## 7. Code organization

Each folder under `src/` is one service with its own dependencies, Dockerfile and tests, so frontend, backend and data
science code never share a package.

```
src/
├── frontend/      FRONTEND + WEB BACKEND (Next.js, TypeScript)
│   ├── src/app/(workspace)/   pages: ideas/, library/, account/, overview/, trends/, published/
│   ├── src/app/api/           route handlers (the backend for the browser)
│   ├── src/components/        UI primitives (ui.tsx), app shell, navigation
│   ├── src/lib/               contracts (*-contract.ts), service clients, auth (auth.ts, dal.ts), sources (materials.ts,
│   │                          pdf-text.ts, paper-link.ts), live search, trends, anonymization, Bluesky publishing
│   │                          (bluesky-api.ts, publish.ts, bluesky-rules.ts, credential-crypto.ts), saved drafts
│   ├── src/db/                Drizzle schema and connection;  drizzle/ = SQL migrations
│   └── e2e/                   Playwright specs (run by tests/e2e/run_e2e.py)
├── api/           BACKEND: ML API (FastAPI): app/main.py (routes), schemas.py (contract), index.py (Chroma
│                  retrieval + knn), drafting.py (Claude prompt and mock drafter), embedder.py
├── trend_api/     BACKEND: trend API (FastAPI): app/main.py, store.py (loads and reloads trends.json)
├── crawl/         DATA: Bluesky crawler, post.v2 schema, source adapters, snapshot checks
├── ingest/        DATA: clean → label → chunk → embed → upsert into Chroma
├── retrieve/      DATA: retrieval example (same embedder as the API)
├── collect/       DATA: trend data collection from 5 platforms, weekly freeze
└── trends/        DATA SCIENCE: names, features, labels, training (W&B), scoring; vertex/ = custom job, pipeline, retrain.py
experiments/       DATA SCIENCE: trend exploration scripts, figures and reports (before MS3)
tests/             tests that span components: ingest/retrieve, cross-component, e2e runner
deploy/            k8s/ (GKE manifests and cluster setup), vm/ (compose + boot script), collect/ and trends/ (job and
                   scheduler deploy scripts), Cloud Run env files
.github/workflows/ CI per component, cross-component, end-to-end, and deploy.yml (GKE)
scripts/           test-label and test-catalog checks, coverage helpers
docs/              index in docs/README.md: infrastructure, testing, CI, milestone write-ups, compliance
```

Rules that keep the split clean: Claude is called only from `src/api`; only `src/frontend` touches the app database;
data-science code reads only the canonical schemas and versioned data, never the app database; shared code is copied
on purpose (the embedder, `make sync-embedder`) rather than imported across services, so each image builds alone.

## 8. Data model

**Cloud SQL (Postgres, Drizzle):**

| Table | Contents | Written by |
|---|---|---|
| `user`, `session`, `account`, `verification` | Better Auth: users, sessions (7 days), one `account` row per sign-in method | Better Auth |
| `profile` | Display name, handle, niche, topics | Account page |
| `material` | User sources: title, kind (`text` / `pdf`), source file name or URL, `permission`, full text, chars, pages, `truncated` | `/api/materials` |
| `retrieval_run` | Query, k, mode (`live` / `demo`), `data_version`, knn value, the exact results shown | `/api/retrieve` |
| `draft_run` | Idea, mode, model, `data_version`, the request and the drafts returned | `/api/drafts` |
| `saved_draft` | Drafts the user chose to keep: idea and text | `/api/saved-drafts` |
| `bluesky_account` | One row per user: Bluesky handle, DID and the **encrypted** app password | `/api/bluesky` |
| `published_post` | Every post published to Bluesky: handle, text, post address (`uri`, `cid`), number of attachments (the media itself is not kept) | `/api/bluesky/publish` |

Every app table references `user.id` with `on delete cascade`, so deleting a user deletes their data.
Runs store the exact results shown so that the evidence behind a draft can be reproduced later.

**GCS / DVC:** researcher-post snapshots (`dvc_store`), trend data (`trends/raw`, `trends/frozen/<version>`),
training runs and the served scores (`trends/runs`, `trends/serving`), and one marker per data version that has been
submitted for retraining (`trends/retrain/<snapshot>.json`).

**Chroma:** collection `peer_posts__qwen_qwen3_embedding_0_6b` (one collection per embedding model, so vectors of
different models never mix), with post metadata and the engagement label `y`.

## 9. Security and privacy

| Concern | Design |
|---|---|
| Authentication | Better Auth with sessions in Postgres. `proxy.ts` only redirects when there is no session cookie; every route handler checks the session through `dal.ts` |
| Database access | IAM database authentication (no app password); all logins act as group role `vantagex_app` |
| Network | The ML API listens only inside the VPC; the web app reaches it through Direct VPC egress (private ranges only) |
| Secrets | Secret Manager only (Better Auth, Google OAuth, demo password, Bluesky handle + app password, the Bluesky credential key, Anthropic key); nothing in git or images. On the cluster the web app's secrets are copied from Secret Manager into a Kubernetes Secret by the setup script; they are not in the manifests |
| Least privilege | One service account per service; the trend jobs may only touch `trends/`, the trend API may only read `trends/serving/`. On GKE the pods act as the same service accounts through Workload Identity, with no key files |
| Users' Bluesky credentials | The app password is encrypted with AES-256-GCM before it is stored and is never returned to the browser; the key is in Secret Manager. Posting needs an explicit `confirm=yes`. Users can revoke the app password in Bluesky at any time |
| CI/CD access | GitHub Actions logs in with a short-lived OIDC token (Workload Identity Federation), accepted only for this repository. The deploy service account may push images and deploy to the cluster, nothing else. No key is stored in GitHub |
| Link downloads (SSRF) | Public addresses only, checked on every DNS lookup (blocks DNS rebinding) and every redirect; size, time and redirect caps |
| Prompt injection from sources | Source text is wrapped in `<author_sources>` tags that a source cannot close; the system prompt says it is material, not instructions; citations to unknown ids are dropped |
| Internal sources | Never read for drafting, so they never leave the database |
| Researcher privacy | Researcher-index results mask handles (`s***r`), hide display names and do not link to the original post. Public pages never show full scraped post text |
| Live Bluesky results | Public posts shown as on Bluesky (handle + link); Bluesky Terms of Service checked 2026-11-28 |

## 10. Design decisions and trade-offs

| # | Decision | Why | What we gave up |
|---|---|---|---|
| D1 | **User sources are stored as text in Postgres and sent whole to Claude, instead of being chunked into a personal vector index** (changed in MS4) | A paper is context for Claude to read whole, not something to search. Embedding it on the CPU VM took minutes per paper and kept the ML API busy, so other requests queued and timed out (one upload was a 3-minute request that timed out) | Every draft request carries up to 100,000 characters (about 25k tokens), so cost and latency grow with source length; very long or many sources are shortened. Retrieval over sources is the fallback if this becomes too expensive |
| D2 | **PDF extraction and link downloads happen in the web app, not the ML API** | Text extraction is cheap and has nothing to do with ML; keeping it next to the database keeps the ML API stateless and user-free | The web app now needs the download guards (SSRF) and a PDF library |
| D3 | **Two searches side by side: the researcher index (Chroma) and live Bluesky** | Live search shows what is being said right now, including about a name that just started trending. The researcher index is the only source with an engagement baseline ("× author's usual") and % match | Two code paths and two result variants in the UI. The crawl, ingest and Chroma components stay because the researcher index depends on them |
| D4 | **Drafts use only researcher posts as format references, never live results** | Live posts have no engagement baseline, so the model cannot tell which style worked | Drafts cannot imitate a style that only appears in live results (open question O1) |
| D5 | **Trend scores are computed in batch and the API serves a file** | Inputs change once a week; a file read is fast, needs no scikit-learn in the API, and new scores need no redeploy | Scores are up to a week old; there is no online inference |
| D6 | **The web app is the only writer of user data; the ML and trend APIs are stateless** | One place for auth checks, history and deletion; the ML services can be restarted or replaced freely | Large payloads (sources) travel from the web app to the ML API on every draft |
| D7 | **ML API + Chroma on one Compute Engine VM, stopped when unused** | The embedding model needs memory and a warm process, and Chroma needs a persistent disk; a small VM costs about $0.07/hour and nothing but disk when stopped | No autoscaling; with the VM off, researcher search and drafting fail (other pages work). the web app and trend API also run on GKE (D13), but the ML API and Chroma stay on the VM |
| D8 | **Web app on Cloud Run** (kept next to the GKE deployment, D13) | Scales to zero, HTTPS and revisions for free, and reaches the VM through the VPC | Cold starts; the per-instance trend cache is not shared between instances |
| D9 | **Graceful degradation instead of hard dependencies** | Each optional service fails alone: no trend API → row hidden; no `BACKEND_URL` → demo retrieval and drafts; no Anthropic key → mock drafter; Bluesky down → one plain-language error card | Demo and mock paths need their own data and labels ("Demo data") so they are never mistaken for real results |
| D10 | **Typed contracts on both sides** (zod in `src/frontend/src/lib/*-contract.ts`, Pydantic in `src/api/app/schemas.py`) | The web app and the ML API are deployed separately; both validate every request and response | A field change has to be made twice (and the ML API deployed first) |
| D11 | **Versioned data everywhere**: immutable snapshots, `data_version` on vectors, results and stored runs | Any result shown to a user can be traced to the exact data it came from | Updating the index means a new snapshot and a re-ingest, not an in-place edit |
| D12 | **Live search logs in to Bluesky on every request** | Simplest correct version; no token to store or refresh | An extra round trip per search, and Bluesky rate-limits logins per account; caching the session token is the fix if traffic grows |
| D13 | **GKE Autopilot as a second deployment of the web app and trend API; Cloud Run stays** (MS5) | MS5 asks for a Kubernetes deployment that scales. Running the same images against the same database next to Cloud Run needs no data migration, keeps the Cloud Run address (which has Google sign-in, because it is https on a domain) working, and makes Autopilot's per-pod billing and node management someone else's problem | Two places to keep current (only the cluster is deployed automatically). The cluster address is plain http on an IP, so it offers email and demo sign-in only. Scaling is manual (`make k8s-scale`), and the cluster costs roughly US$0.10 to 0.17 per hour while it exists |
| D14 | **Retrain automatically, publish only through the gate, consider only the newest data version** (MS5) | A new weekly version should not need a person, but a bad model must never replace a good one: `publish` depends on `score`, which depends on `train`'s gate. A failed gate is a result on that data, not an error, so it is not retried. A marker per version makes a repeated trigger harmless | The Trend radar can lag when the newest week fails the gate. Older versions are not caught up. Only a failed gate is reported clearly; other pipeline failures are not retried and no alert is sent |
| D15 | **Deploy from CI after the merge, with a keyless login; pull requests only test** (MS5) | Every deployed image is tagged with the commit it was built from, so what runs is traceable; a merge to `main` is already reviewed and tested; Workload Identity Federation means there is no service-account key to leak or rotate | One-time setup in GCP. The login trusts the whole repository, so anyone who can change a workflow in the repo can deploy: `main` must be protected (pull request, review, green checks) |
| D16 | **Publishing to Bluesky with the user's own app password, stored encrypted** (MS5) | The post must come from the user's account, not ours. An app password is revocable in Bluesky and is limited to what the user chose to connect; AES-256-GCM with a key in Secret Manager keeps it unreadable in the database | We hold one encrypted credential per connected user; changing the key invalidates all stored connections (users must reconnect). The password is checked at connect time and again at every publish. Video upload is untested |

## 11. Failure modes

| Failure | What the user sees | Still works |
|---|---|---|
| VM `vantagex-ml` stopped | Error card on "Search among researchers" and on Draft | Sign-in, Source library, trending row, live search |
| Trend API down | No trending row | Everything else |
| Bluesky login or search fails | "Live Bluesky search is unavailable right now." | Everything else |
| No Anthropic key on the VM | Mock drafts (`model: null`) | Everything else |
| Link points to a private address, is too large or too slow | Plain-language error in the Source library | Other upload methods |
| Bluesky account not connected, or Bluesky rejects the saved app password | The Publish dialog sends the user to the Account page to connect or reconnect | Everything else, including drafting and saving drafts |
| The newest weekly data version fails the validation gate | The Trend radar keeps showing the older week (`as_of_week`); nothing else changes | Everything; the previous model keeps being served |
| A new image does not become healthy during a deploy | Nothing: the old pods keep serving. The **Deploy to GKE** run turns red at the rollout step | The whole site, on the previous version |
| A pod of the web app crashes on the cluster | Kubernetes restarts it; with 2 replicas the other keeps answering | The whole site |

## 12. Open questions (to be decided by the team)

- **O1. Should drafts also use live Bluesky results as references?** Today: no (D4). If yes, the prompt would label them
  "no engagement data, use for format only", and `/api/drafts` and the draft view would need to show which live
  posts were used (`src/api/app/drafting.py`, `src/frontend/src/app/api/drafts/route.ts`).
- **O2. What happens to Chroma and the Qwen embedding model?** They are still required by the researcher search and by
  drafting (D3, D4). They would become unnecessary only if both were replaced by live search. If instead the
  researcher accounts are crawled daily into Chroma (not done yet), they stay.

## 13. Limitations and next steps

- Long or many sources make drafts slower and more expensive (D1); scanned PDFs need OCR.
- The researcher index is a manual snapshot; a daily crawl would keep it fresh (O2).
- The ML API and Chroma run on one VM that does not scale and is stopped when unused (D7); only the web app and the trend
  API run on Kubernetes (D13).
- The cluster scales by hand, is reached over plain http on an IP (no Google sign-in there), and Cloud Run is not part of
  the automatic deployment.
- Retraining only considers the newest data version and sends no alert when a version fails the gate or a pipeline step
  fails (D14).
- Bluesky video upload is untested; a changed Bluesky handle is only picked up after reconnecting.
- The post-performance loop (how published posts do) needs the posts' metrics and is not built.
