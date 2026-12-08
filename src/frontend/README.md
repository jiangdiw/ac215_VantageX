# frontend

VantageX web app: Next.js 16 (App Router, Cache Components), React 19, Tailwind CSS 4, TypeScript.
UI rules: [docs/ui_spec.md](../../docs/ui_spec.md). Next.js 16 differs from older versions; read the bundled
docs in `node_modules/next/dist/docs/` before changing framework code (see `AGENTS.md`).

## Run

```bash
make frontend-install     # npm ci
make frontend-dev         # http://localhost:3000, sign in with the demo workspace
make frontend-test        # vitest + eslint
make frontend-build       # production build (standalone output)
```

Needs a database (see Configuration). Without `BACKEND_URL`, retrieval and drafts run on bundled demo data.

## Configuration (environment variables)

Copy `.env.example` to `.env.local` (git-ignored). Production values: [docs/infrastructure.md](../../docs/infrastructure.md).

| Variable | Purpose |
|---|---|
| `BETTER_AUTH_URL`, `BETTER_AUTH_SECRET` | Public base URL; ≥32-char signing secret |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google sign-in (button hidden when unset) |
| `DEMO_USER_EMAIL`, `DEMO_USER_PASSWORD` | Shared read-only demo account (button hidden when unset) |
| `CLOUD_SQL_INSTANCE`, `DB_NAME`, `DB_IAM_USER`, `DB_ROLE` | Cloud SQL via the Node connector with IAM auth (your Google email locally) |
| `DATABASE_URL` | Alternative: plain Postgres URL (overrides the Cloud SQL settings) |
| `BACKEND_URL` | ML API base URL; unset = demo retrieval and demo drafts |
| `FORMAT_STATS_URI` | `gs://` URI of the overview format card's stats (written by `deploy/vm/load-snapshot.sh`); unset or unreadable = bundled `src/data/niche-formats.json` |
| `TREND_API_URL` | Trend API base URL (Cloud Run `vantagex-trend-api`); unset = demo trend suggestions |

## Database

```bash
gcloud auth application-default login   # once; the connector uses these credentials
npm run db:generate    # after editing src/db/schema.ts: writes a migration to drizzle/
npm run db:migrate     # apply pending migrations
npm run db:seed        # create / refresh the demo account
npm run db:studio      # browse tables (Drizzle Studio)
```

## Structure

```
src/
├── app/
│   ├── signin/                 Google, email + password (sign in / create account), demo
│   ├── (workspace)/            signed-in area, shared AppShell
│   │   ├── overview/ library/ ideas/ published/ experiments/ account/
│   ├── actions/                Server Actions: auth.ts (demo sign-in, sign out), account.ts (profile, set password)
│   └── api/                    auth/[...all] (Better Auth), retrieve, search/live, drafts (POST), trends (GET), health (GET)
├── components/                 ui.tsx (primitives), app-shell.tsx, nav-links.tsx
├── db/                         schema.ts (Drizzle), index.ts (Cloud SQL connector / DATABASE_URL)
├── lib/
│   ├── auth.ts auth-client.ts  Better Auth server config / browser client
│   ├── dal.ts                  Data Access Layer (all auth checks)
│   ├── profile-store.ts        profile table access
│   ├── retrieval*.ts drafts*.ts  API contracts (zod), demo implementations, backend clients
│   ├── trends*.ts              trend suggestions: contract (zod), demo data, server-side client with a 5-minute cache
├── demo/peer-posts.json        synthetic sample (from data/sample, labels from src/ingest)
└── proxy.ts                    optimistic redirects to /signin
drizzle/                        SQL migrations (committed)
scripts/                        migrate.ts, seed-demo.ts, db-bootstrap.{ts,sql}
```

## Auth model

- Better Auth, sessions stored in Postgres (7 days, 5-minute cookie cache).
- Sign-in methods: Google, email + password, demo account. One `user` row with one `account` row per method.
- Email user → Account page → **Connect Google** (`linkSocial`); the Google email may differ.
- Google user → Account page → **Set a password** (server-side `setPassword`), then email + password works too.
- Google sign-in never auto-links into an existing email account whose email is unverified (prevents pre-registration
  takeover); the user signs in with the password and connects Google explicitly.
- `proxy.ts` only redirects when there is no session cookie; real checks live in `lib/dal.ts` and each Route Handler.
- With Cache Components, anything that reads the session runs inside `<Suspense>`.

## API contracts

`POST /api/drafts` (signed-in) proxies to `POST {BACKEND_URL}/draft`, or returns demo drafts; schema in
`src/lib/drafts-contract.ts` (`{idea, n, context_k, material_ids}` → `{mode, model, data_version, drafts[{id, text,
rationale, evidence_post_ids, evidence_source_ids, score}], evidence{posts, sources}, sources_cut}`). Every run is
stored in `draft_run`. Before calling the backend the server reads the user's publishable sources (`publishableTexts`,
owner-scoped; none selected = all) and sends their text, fitted to 100,000 characters in total (`fitSources`: short
sources whole, long ones share the rest; `sources_cut` names the shortened ones). Tests: `src/lib/material-text.test.ts`,
`src/lib/drafts.test.ts`, and `src/api/tests/test_api.py` on the ML API side.

`POST /api/retrieve` (signed-in) proxies to `POST {BACKEND_URL}/retrieve`, or answers from demo data.

`POST /api/search/live` (signed-in) runs a keyword search on Bluesky (`app.bsky.feed.searchPosts`, sort `top`) with the
server's Bluesky account (`BSKY_IDENTIFIER`, `BSKY_APP_PASSWORD`). Results have no similarity or baseline, and the route
stores nothing. Without those variables it answers 503.

```jsonc
// request
{ "query": "LLM-as-judge reliability", "k": 5 }
// response
{
  "mode": "live" | "demo", "query": "...", "k": 5, "data_version": "20261012-pilot-backfill",
  "results": [{ "post_id": "...", "author": "...", "author_followers": 12345, "created_at": "ISO 8601",
                "text": "...", "similarity": 0.83, "y": 0.42, "likes": 10, "reposts": 2, "replies": 1,
                "quotes": 0, "url": "https://bsky.app/profile/<did>/post/<rkey>" | null }],
  "knn": { "value": 0.31, "n_used": 20 }
}
```
The zod schemas in `src/lib/retrieval-contract.ts` are the source of truth; the backend must return this shape.

`GET /api/trends` (signed-in) returns the trend model's top names for the "Trending in AI" row above the idea box:

```jsonc
{ "mode": "live" | "demo", "as_of_week": "2026-11-09",
  "items": [{ "name": "qwen3.8", "display": "Qwen3.8", "score": 0.92,
              "sources": ["arxiv", "hackernews"], "reason": "spread here from another platform" }] }
```
The route calls `{TREND_API_URL}/trends?view=lasting&limit=10` server-side (the browser never calls the trend API), keeps
the first 3 names in the model's order after skipping generic names (`GENERIC_NAMES` in `src/lib/trends.ts`), and caches
the answer for 5 minutes per instance. Without `TREND_API_URL` it returns 3 demo names; if the trend API is down the
route answers 502 and the row is hidden. Clicking a name puts "Write a post about <name>" in the idea box, sets "Top 3
posts" and runs "Search live on Bluesky" (the query is the name, see `src/lib/live-query.ts`); drafting still states only facts from the idea and the user's sources.
Contracts: `src/lib/trends-contract.ts`. Tests: `src/lib/trends.test.ts`.

Sources (Library) live in the web app's database, table `material` (no ML API involved). `POST /api/materials`
(multipart, own account only) takes exactly one of `note` (pasted text, needs a title), `file` (a PDF, up to 20 MB) or
`url` (an https link to a PDF), plus `permission` and an optional `title`. The text of a PDF is extracted on the server
(`src/lib/pdf-text.ts`, library `unpdf`; scanned PDFs without a text layer are refused, at most 300 pages) and the file
itself is not kept. At most 100,000 characters are kept per source (a longer PDF is cut and marked; a longer note is
refused) and at most 50 sources per user. `GET /api/materials` lists them, `PATCH` changes `publishable` / `internal`,
`DELETE` removes one; every query is scoped to the signed-in user.

Links: the Next.js server downloads the PDF itself (`src/lib/paper-link.ts`); arXiv (`/abs/…`) and OpenReview
(`/forum?id=…`) pages are rewritten to their PDF. Safety rules: https only, default port, no user name or password, no
IP addresses or local names; every DNS answer must be a public address (private, loopback and cloud-metadata ranges are
refused, which also stops DNS rebinding); at most 3 redirects, each checked again; 30 s timeout; at most 20 MB; the body
must start with `%PDF-`. Tests: `src/lib/paper-link.test.ts`, `src/lib/material-text.test.ts`, `src/lib/pdf-text.test.ts`.

## Container

```bash
docker build -t vantagex-frontend src/frontend
docker run -p 3000:3000 -e SESSION_SECRET=... vantagex-frontend
```
Multi-stage build on `node:22-alpine`, Next.js standalone server, non-root user, port 3000, health check at `/api/health`.
Deploy target: Cloud Run (MS3/MS4), then GKE (MS5).
