# VantageX — Application Design Document (MS4)

> **This is the MS4 submission, kept as it was.** The current version, updated for MS5 (Kubernetes, CI/CD, automatic
> retraining, Bluesky publishing), is [application_design.md](../../application_design.md) at the repository root.

Part of [VantageX](../../README.md). This document describes the system as deployed on the `milestone4` branch: what
each component does, how data moves between them, and the main design decisions with what each one cost us.
Resource names, env vars and deploy commands are kept in one place, [docs/infrastructure.md](../infrastructure.md);
UI rules are in [docs/ui_spec.md](../ui_spec.md). This document links to them instead of repeating them.

| Live | Link |
|---|---|
| Web app (Google or email sign-in, or the demo account) | https://vantagex-web-977384219102.us-central1.run.app |
| Trend API (public, read-only) | https://vantagex-trend-api-977384219102.us-central1.run.app · [/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs) |

Where each part the MS4 brief asks for is answered:

| MS4 design document item | Section |
|---|---|
| User interface mockups / wireframes and primary user flows | [2](#2-user-interface-and-primary-user-flow) |
| Solution architecture | [3](#3-solution-architecture) |
| Technical architecture (technologies, frameworks, patterns) | [4](#4-technical-architecture) |
| Data flow diagram (ingestion → preprocessing → model → API → frontend) | [5](#5-data-flows) |
| Sequence diagrams | [5.1](#51-trending-row), [5.5](#55-drafting) |
| API contract summary | [6](#6-api-contract-summary) |
| Code organization | [7](#7-code-organization) |
| Design decisions | [10](#10-design-decisions-and-trade-offs) |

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

Overview shows illustrative numbers and Published is "Coming soon"; both are placeholders, not part of the MS4 flow.

## 2. User interface and primary user flow

The interface follows the MS1 high-fidelity workspace mock: a dark, content-first workspace with a left sidebar and
one primary action per view. Tokens, components and states are specified in [docs/ui_spec.md](../ui_spec.md).

### Screens

| Screen | Route | What is on it |
|---|---|---|
| Sign in | `/signin` | "Continue with Google", email + password (sign in or create an account), "Open the demo workspace (no account needed)" |
| Ideas and drafts | `/ideas` | "Trending in AI" row (3 pills); idea box; "Search among researchers" and "Search live on Bluesky" with a Top 3 / 5 / 10 selector; result cards; source picker; **Draft** (primary); draft candidates with their evidence and "Facts from <source>"; history of past runs |
| Source library | `/library` | Add a source (upload a PDF, paste a link, write a note); list of sources with kind, size, pages, "truncated" mark and a `publishable` / `internal` switch; delete |
| Account | `/account` | Profile (display name, handle, topics); sign-in methods (connect Google, set a password) |
| Overview, Published | `/overview`, `/published` | Placeholders: illustrative numbers and "Coming soon" |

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

Taken from the application running locally with `make up` (synthetic sample posts, synthetic trend scores, mock
drafter, local Postgres): the frontend calling the ML API, the trend API and the database end to end.
Researcher handles are masked (`@s***d`) as in production.

**Sign in.** Google, email + password, or the shared demo workspace.

![Sign-in screen](images/signin.png)

**Source library.** A PDF (text extracted, 2 pages), a publishable note and an internal note.

![Source library with a PDF and two notes, one internal](images/library.png)

**Ideas: trending row.** The trend API's top names ("as of" the scored week), above the idea box.

![Ideas page with the Trending in AI row](images/ideas_trending.png)

**Search among researchers.** Similar posts with % match and engagement × the author's usual, and the resonance
estimate knn(x) on the right.

![Researcher search results](images/ideas_researchers.png)

**Draft.** Three candidates; each shows "Facts from" the publishable source it used and the researcher post that
shaped its format. The internal note is never cited. The run is saved in "Recent drafts".

![Three draft candidates with their sources and format references](images/ideas_drafts.png)

The interface follows the MS1 high-fidelity workspace mock ([ui_spec.md](../ui_spec.md)); the mock itself is not in
this repository. The screens above keep its layout: sidebar, one primary action per view, evidence beside every claim.

## 3. Solution architecture

```mermaid
flowchart LR
  U[Browser]

  subgraph RUN["Cloud Run"]
    W["vantagex-web<br/>Next.js 16: UI, auth, route handlers,<br/>sources (PDF / link / note)"]
    TA["vantagex-trend-api<br/>FastAPI, read-only"]
  end

  subgraph VM["VM vantagex-ml (VPC only)"]
    API["ML API (FastAPI)<br/>/retrieve, /draft<br/>Qwen3-Embedding-0.6B"]
    CH[("ChromaDB<br/>peer-post index")]
  end

  SQL[("Cloud SQL Postgres<br/>users, profiles, sources,<br/>retrieval and draft runs")]
  GCS[("GCS vantagex-ac215-data<br/>DVC store · trends/")]

  subgraph BATCH["Batch (scheduled or on demand)"]
    COL["collect<br/>Cloud Run Jobs, daily + weekly freeze"]
    TR["trend model<br/>Vertex AI pipeline + W&B"]
    CR["crawl (Bluesky researchers)<br/>+ ingest (clean, label, embed)"]
  end

  BSKY["Bluesky API"]
  CLAUDE["Anthropic API<br/>Claude"]
  PAPERS["arXiv / OpenReview /<br/>any https PDF"]

  U -->|HTTPS| W
  W -->|IAM auth| SQL
  W -->|private VPC egress| API
  W -->|HTTPS| TA
  W -->|searchPosts, app password| BSKY
  W -->|download PDF, guarded| PAPERS
  API --> CH
  API --> CLAUDE
  TA -->|reads trends.json| GCS
  COL --> GCS
  GCS --> TR
  TR -->|publish trends/serving/latest| GCS
  CR -->|snapshot via DVC| GCS
  GCS -->|load-snapshot.sh| CH
```

The design follows three rules:

- **The browser talks only to the web app.** Every other service is called server-side by the web app's route handlers,
  which check the session first (`src/frontend/src/lib/dal.ts`).
- **The web app is the only place that knows about users.** It is the only writer of Postgres. The ML API and the trend API
  never see a user id and store nothing per user; the web app stores what they return (`retrieval_run`, `draft_run`).
- **Offline work and online work are separate.** Data collection, training and indexing run as batch jobs that write
  versioned files. The online services read those files and never retrain or re-crawl on a request.

## 4. Technical architecture

### Technologies

| Layer | Technologies |
|---|---|
| Frontend and web backend | Next.js 16 (App Router, Server Components, Cache Components, Route Handlers), React 19, TypeScript, Tailwind CSS 4, lucide icons; Better Auth (sessions, Google OAuth); Drizzle ORM + `pg` + Cloud SQL Node connector; zod (contracts); `unpdf` (PDF text) |
| ML and trend APIs | Python 3.12, FastAPI, Pydantic 2, uvicorn; Anthropic Python SDK (Claude `claude-opus-5-5`); sentence-transformers + PyTorch (CPU); ChromaDB client |
| Data science | Qwen3-Embedding-0.6B (frozen); ChromaDB 1.0.0; pandas / NumPy / pyarrow; scikit-learn (logistic regression); Vertex AI custom jobs and pipelines (KFP); Weights & Biases; DVC |
| Storage | Cloud SQL Postgres 17 (app data); GCS (DVC store, trend data, served scores); Chroma on a persistent disk (vectors) |
| Runtime and infrastructure | Docker (one image per service); Cloud Run (web app, trend API, collector jobs); Compute Engine VM (ML API + Chroma, docker compose); Cloud Scheduler; Secret Manager; Artifact Registry; Cloud Build; Cloud Logging |
| Quality | GitHub Actions; ESLint, flake8; vitest + Testing Library, unittest / pytest, Playwright; coverage.py, `@vitest/coverage-v8` (see [docs/testing.md](../testing.md), [docs/ci.md](../ci.md)) |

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

### Components

| Component | Code | Runs on | Responsibility | State it owns |
|---|---|---|---|---|
| Web app | `src/frontend` (Next.js 16, React 19, Tailwind 4, Better Auth, Drizzle) | Cloud Run `vantagex-web`, 0–3 instances | UI; sign-in (Google, email + password, shared read-only demo account); route handlers under `/api/*`; PDF text extraction (`unpdf`); link download; live Bluesky search; trending row | All user data in Cloud SQL |
| App database | schema `src/frontend/src/db/schema.ts`, migrations `src/frontend/drizzle/` | Cloud SQL `vantagex-db` (Postgres 17) | Users and sessions, profiles, sources (`material`), retrieval and draft history | — |
| ML API | `src/api` (FastAPI) | Container on VM `vantagex-ml`, reachable only inside the VPC | `POST /retrieve`: embed the query, top-k researcher posts + knn(x). `POST /draft`: retrieve, then Claude writes N candidates grounded in the request's sources | None per user; reads Chroma |
| Vector DB | upstream `chromadb/chroma:1.0.0` | Container on the same VM | Peer index: one vector per researcher post (snapshot `20261128-bluesky-api`, 3,212 vectors) | Derived; rebuilt from DVC |
| Trend API | `src/trend_api` (FastAPI) | Cloud Run `vantagex-trend-api`, public | `/trends?view=lasting`, `/trends/{name}`, `/meta`, `/health`; reloads the published scores within 5 minutes | None; reads `trends/serving/latest/trends.json` |
| Trend data collection | `src/collect` | Cloud Run Jobs + Cloud Scheduler | Daily collection from arXiv, Hacker News, GitHub, Hugging Face, Bluesky; weekly immutable versions | `gs://…/trends/raw`, `frozen/` |
| Trend model | `src/trends` | Vertex AI custom job / pipeline, W&B | Features → train (gated by a null test) → score → publish | `gs://…/trends/runs`, `serving/` |
| Researcher posts | `src/crawl`, `src/ingest` | Laptop (crawl), VM job (ingest) | Crawl the tracked accounts into a DVC snapshot; clean, label (engagement vs the author's usual), embed into Chroma | DVC snapshots in GCS |

Details of the trend side (data, model, pipeline, monitoring) are in [docs/ms3](../ms3/README.md).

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

## 6. API contract summary

All bodies are JSON unless noted. Validation lives in the contract files named under each table.

### Web app (`vantagex-web`, called by the browser; every route except auth and health needs a session)

| Method and path | Request | Response |
|---|---|---|
| `GET/POST /api/auth/*` | Better Auth (sign-up, sign-in, Google OAuth callback, sessions) | Better Auth |
| `GET /api/trends` | — | `{mode, as_of_week, items: [{name, display, score, sources[], reason}]}` (top 3); `502` when the trend API is down |
| `POST /api/retrieve` | `{query (≥3 chars), k (1–20)}` | `{mode, query, k, data_version, results: [post], knn: {value, n_used}}`; authors masked |
| `POST /api/search/live` | `{query, k}` | Same shape as `/api/retrieve`; `similarity` 0, `y` null, `url` to Bluesky; `data_version: "bluesky-live"` |
| `GET /api/drafts` | — | `{runs: [...]}`: the user's past draft runs |
| `GET /api/drafts/:id` | — | One stored draft run |
| `POST /api/drafts` | `{idea (10–4000 chars), n (1–8, default 3), context_k (0–20, default 5), material_ids[] (≤20; empty = all publishable)}` | `{mode, model, data_version, drafts: [{id, text, rationale, evidence_post_ids[], evidence_source_ids[], score}], evidence: {posts[], sources: [{material_id, title, chars}]}, sources_cut[]}` |
| `GET /api/materials` | — | `{read_only, materials: [{material_id, title, source, chars, kind, pages, url, truncated, permission, added_at}]}` |
| `POST /api/materials` | multipart form: `file` (PDF), or `url`, or `note` + `title`; optional `permission` | The new material; `4xx` with a plain-language `error` (`403` for the demo account) |
| `PATCH /api/materials/:id` | `{permission: "publishable" \| "internal"}` | The updated material |
| `DELETE /api/materials/:id` | — | `204` |
| `GET /api/health` | — | Liveness |

Contracts: `src/frontend/src/lib/retrieval-contract.ts`, `drafts-contract.ts`, `materials-contract.ts`, `trends-contract.ts`.

`post` = `{post_id, author, author_followers, created_at, text, similarity, y, likes, reposts, replies, quotes, url, media[], quoted}`.

### ML API (`src/api`, VPC only, called by the web app)

| Method and path | Request | Response |
|---|---|---|
| `GET /health` | — | `{status, index_size, data_version, drafter: <model id> \| "mock"}` |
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

Full reference and examples: [src/trend_api/README.md](../../src/trend_api/README.md) and the live
[/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs) (OpenAPI, from MS3).

## 7. Code organization

Each folder under `src/` is one service with its own dependencies, Dockerfile and tests, so frontend, backend and data
science code never share a package.

```
src/
├── frontend/      FRONTEND + WEB BACKEND (Next.js, TypeScript)
│   ├── src/app/(workspace)/   pages: ideas/, library/, account/, overview/, published/
│   ├── src/app/api/           route handlers (the backend for the browser)
│   ├── src/components/        UI primitives (ui.tsx), app shell, navigation
│   ├── src/lib/               contracts (*-contract.ts), service clients, auth (auth.ts, dal.ts), sources (materials.ts,
│   │                          pdf-text.ts, paper-link.ts), live search, trends, anonymization
│   ├── src/db/                Drizzle schema and connection;  drizzle/ = SQL migrations
│   └── e2e/                   Playwright specs (run by tests/e2e/run_e2e.py)
├── api/           BACKEND: ML API (FastAPI): app/main.py (routes), schemas.py (contract), index.py (Chroma
│                  retrieval + knn), drafting.py (Claude prompt and mock drafter), embedder.py
├── trend_api/     BACKEND: trend API (FastAPI): app/main.py, store.py (loads and reloads trends.json)
├── crawl/         DATA: Bluesky crawler, post.v2 schema, source adapters, snapshot checks
├── ingest/        DATA: clean → label → chunk → embed → upsert into Chroma
├── retrieve/      DATA: retrieval example (same embedder as the API)
├── collect/       DATA: trend data collection from 5 platforms, weekly freeze
└── trends/        DATA SCIENCE: names, features, labels, training (W&B), scoring; vertex/ = custom job + pipeline
experiments/       DATA SCIENCE: trend exploration scripts, figures and reports (before MS3)
tests/             tests that span components: ingest/retrieve, cross-component, e2e runner
deploy/            Cloud Run env files, VM compose + boot script, collector deploy script
docs/              infrastructure, UI spec, testing, CI, milestone write-ups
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

Every app table references `user.id` with `on delete cascade`, so deleting a user deletes their data.
Runs store the exact results shown so that the evidence behind a draft can be reproduced later.

**GCS / DVC:** researcher-post snapshots (`dvc_store`), trend data (`trends/raw`, `trends/frozen/<version>`),
training runs and the served scores (`trends/runs`, `trends/serving`).

**Chroma:** collection `peer_posts__qwen_qwen3_embedding_0_6b` (one collection per embedding model, so vectors of
different models never mix), with post metadata and the engagement label `y`.

## 9. Security and privacy

| Concern | Design |
|---|---|
| Authentication | Better Auth with sessions in Postgres. `proxy.ts` only redirects when there is no session cookie; every route handler checks the session through `dal.ts` |
| Database access | IAM database authentication (no app password); all logins act as group role `vantagex_app` |
| Network | The ML API listens only inside the VPC; the web app reaches it through Direct VPC egress (private ranges only) |
| Secrets | Secret Manager only (Better Auth, Google OAuth, demo password, Bluesky handle + app password, Anthropic key); nothing in git or images |
| Least privilege | One service account per service; the trend jobs may only touch `trends/`, the trend API may only read `trends/serving/` |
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
| D7 | **ML API + Chroma on one Compute Engine VM, stopped when unused** | The embedding model needs memory and a warm process, and Chroma needs a persistent disk; a small VM costs about $0.07/hour and nothing but disk when stopped | No autoscaling; with the VM off, researcher search and drafting fail (other pages work). GKE is planned for MS5 |
| D8 | **Web app on Cloud Run** | Scales to zero, HTTPS and revisions for free, and reaches the VM through the VPC | Cold starts; the per-instance trend cache is not shared between instances |
| D9 | **Graceful degradation instead of hard dependencies** | Each optional service fails alone: no trend API → row hidden; no `BACKEND_URL` → demo retrieval and drafts; no Anthropic key → mock drafter; Bluesky down → one plain-language error card | Demo and mock paths need their own data and labels ("Demo data") so they are never mistaken for real results |
| D10 | **Typed contracts on both sides** (zod in `src/frontend/src/lib/*-contract.ts`, Pydantic in `src/api/app/schemas.py`) | The web app and the ML API are deployed separately; both validate every request and response | A field change has to be made twice (and the ML API deployed first) |
| D11 | **Versioned data everywhere**: immutable snapshots, `data_version` on vectors, results and stored runs | Any result shown to a user can be traced to the exact data it came from | Updating the index means a new snapshot and a re-ingest, not an in-place edit |
| D12 | **Live search logs in to Bluesky on every request** | Simplest correct version; no token to store or refresh | An extra round trip per search, and Bluesky rate-limits logins per account; caching the session token is the fix if traffic grows |

## 11. Failure modes

| Failure | What the user sees | Still works |
|---|---|---|
| VM `vantagex-ml` stopped | Error card on "Search among researchers" and on Draft | Sign-in, Source library, trending row, live search |
| Trend API down | No trending row | Everything else |
| Bluesky login or search fails | "Live Bluesky search is unavailable right now." | Everything else |
| No Anthropic key on the VM | Mock drafts (`model: null`) | Everything else |
| Link points to a private address, is too large or too slow | Plain-language error in the Source library | Other upload methods |

## 12. Open questions (to be decided by the team)

- **O1. Should drafts also use live Bluesky results as references?** Today: no (D4). If yes, the prompt would label them
  "no engagement data, use for format only", and `/api/drafts` and the draft view would need to show which live
  posts were used (`src/api/app/drafting.py`, `src/frontend/src/app/api/drafts/route.ts`).
- **O2. What happens to Chroma and the Qwen embedding model?** They are still required by the researcher search and by
  drafting (D3, D4). They would become unnecessary only if both were replaced by live search. If instead the
  researcher accounts are crawled daily into Chroma (MS5, together with scheduled trend training), they stay.

## 13. Limitations and next steps

- Long or many sources make drafts slower and more expensive (D1); scanned PDFs need OCR.
- The researcher index is a manual snapshot; a daily crawl would keep it fresh (O2).
- The ML VM does not scale and is stopped when unused (D7); MS5 moves the services to GKE.
- Published and Overview are placeholders; the post-performance loop needs published posts and their metrics.
