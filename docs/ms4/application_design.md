# VantageX — Application Design Document (MS4)

Part of [VantageX](../../README.md). This document describes the system as deployed on the `milestone4` branch: what
each component does, how data moves between them, and the main design decisions with what each one cost us.
Resource names, env vars and deploy commands are kept in one place, [docs/infrastructure.md](../infrastructure.md);
UI rules are in [docs/ui_spec.md](../ui_spec.md). This document links to them instead of repeating them.

| Live | Link |
|---|---|
| Web app (Google or email sign-in, or the demo account) | https://vantagex-web-977384219102.us-central1.run.app |
| Trend API (public, read-only) | https://vantagex-trend-api-977384219102.us-central1.run.app · [/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs) |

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

## 2. Architecture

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

## 3. Components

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

## 4. Data flows

### 4.1 Trending row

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

### 4.2 Search among researchers

1. The browser posts `{query, k}` to `/api/retrieve`.
2. The web app forwards it to `BACKEND_URL/retrieve` on the VM.
3. The ML API embeds the query with Qwen3-Embedding-0.6B, takes the top-k posts from Chroma (chunks merged per post)
   and computes knn(x), the similarity-weighted mean engagement of the 20 most similar labeled posts from the last 30 days.
4. The web app masks author handles (`src/frontend/src/lib/anonymize.ts`), stores the run with its `data_version` in
   `retrieval_run`, and returns it. Cards show % match and "× author's usual".

### 4.3 Search live on Bluesky

1. The browser posts `{query, k}` to `/api/search/live`.
2. The web app logs in to Bluesky with the server's app password (`com.atproto.server.createSession`), calls
   `app.bsky.feed.searchPosts` (sort `top`) and maps the posts to the same result shape, with no score and no baseline.
3. Results show the handle and a "View on Bluesky" link. They are not stored and are never used as draft references.

### 4.4 Adding a source

| Input | Path in the web app | Limits |
|---|---|---|
| PDF file | `POST /api/materials` (multipart) → `unpdf` extracts the text → the file is discarded | 20 MB, 300 pages; scanned PDFs (no text layer) are refused |
| Paper link | arXiv / OpenReview pages are rewritten to their PDF URL → the web app downloads it → same as a file | https only, public addresses only (checked on every DNS lookup and redirect), ≤ 3 redirects, 30 s, 20 MB |
| Note | Title + text | Refused above 100,000 characters |

Every source is stored whole in table `material` (owner, title, kind, permission, text, character count, pages,
`truncated`). PDF text longer than 100,000 characters is cut and marked as truncated. A user can keep 50 sources.
The demo account is read-only.

### 4.5 Drafting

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

### 4.6 Offline data paths

- **Researcher posts:** `make crawl` (Bluesky public API, `post.v2` schema) → immutable snapshot → `make data-push`
  (DVC → GCS) → `deploy/vm/load-snapshot.sh <snapshot>` on the VM (clean, label, embed, upsert into Chroma).
  The snapshot name is stored on every vector as `data_version` and returned with every result.
- **Trends:** `collect-daily` → weekly `collect-freeze` (immutable version) → Vertex AI pipeline (features ×6 → train
  with gate → score → publish `trends/serving/latest/trends.json`) → the trend API picks it up without a redeploy.

## 5. Data model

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

## 6. Security and privacy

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

## 7. Design decisions and trade-offs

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

## 8. Failure modes

| Failure | What the user sees | Still works |
|---|---|---|
| VM `vantagex-ml` stopped | Error card on "Search among researchers" and on Draft | Sign-in, Source library, trending row, live search |
| Trend API down | No trending row | Everything else |
| Bluesky login or search fails | "Live Bluesky search is unavailable right now." | Everything else |
| No Anthropic key on the VM | Mock drafts (`model: null`) | Everything else |
| Link points to a private address, is too large or too slow | Plain-language error in the Source library | Other upload methods |

## 9. Open questions (to be decided by the team)

- **O1. Should drafts also use live Bluesky results as references?** Today: no (D4). If yes, the prompt would label them
  "no engagement data, use for format only", and `/api/drafts` and the draft view would need to show which live
  posts were used (`src/api/app/drafting.py`, `src/frontend/src/app/api/drafts/route.ts`).
- **O2. What happens to Chroma and the Qwen embedding model?** They are still required by the researcher search and by
  drafting (D3, D4). They would become unnecessary only if both were replaced by live search. If instead the
  researcher accounts are crawled daily into Chroma (MS5, together with scheduled trend training), they stay.

## 10. Limitations and next steps

- Long or many sources make drafts slower and more expensive (D1); scanned PDFs need OCR.
- The researcher index is a manual snapshot; a daily crawl would keep it fresh (O2).
- The ML VM does not scale and is stopped when unused (D7); MS5 moves the services to GKE.
- Published and Overview are placeholders; the post-performance loop needs published posts and their metrics.
