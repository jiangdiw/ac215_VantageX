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

Without any configuration the app runs in demo mode: demo sign-in and retrieval over a bundled synthetic sample.

## Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `SESSION_SECRET` | dev-only fallback | ≥32 chars; signs the session cookie. **Required in production** (`openssl rand -base64 32`) |
| `AUTH_DEV_LOGIN` | unset | `true` enables name + email sign-in without a password (development only) |
| `BACKEND_URL` | unset | Retrieval API base URL; unset = demo retrieval |
| `PROFILE_STORE_PATH` | `.data/profiles.json` | File-backed profile store (local only; Firestore planned) |

## Structure

```
src/
├── app/
│   ├── signin/                 sign-in page (demo, dev email)
│   ├── (workspace)/            signed-in area, shared AppShell
│   │   ├── overview/ library/ ideas/ published/ experiments/ account/
│   ├── actions/                Server Actions: auth.ts (sign in/out), account.ts (profile)
│   └── api/                    retrieve (POST), health (GET)
├── components/                 ui.tsx (primitives), app-shell.tsx, nav-links.tsx
├── lib/
│   ├── session-token.ts        JWT encode/decode (pure; used by proxy and tests)
│   ├── session.ts dal.ts       cookie session + Data Access Layer (all auth checks)
│   ├── profile-store.ts        ProfileStore interface + file implementation
│   └── retrieval*.ts           API contract (zod), demo retrieval, backend client
├── demo/peer-posts.json        synthetic sample (from data/sample, labels from src/ingest)
└── proxy.ts                    optimistic redirects to /signin
```

## Auth model

- Stateless session: HS256 JWT in an httpOnly, SameSite=Lax cookie (`vx_session`, 7 days).
- `proxy.ts` only redirects signed-out users; real checks live in `lib/dal.ts` (pages, actions) and in each Route Handler.
- With Cache Components, anything that reads the session runs inside `<Suspense>` so the static shell still prerenders.
- Sign-in methods now: demo workspace (shared, read-only) and development email. Google sign-in (Identity Platform) is planned.

## Retrieval API contract

`POST /api/retrieve` (signed-in) proxies to `POST {BACKEND_URL}/retrieve`, or answers from demo data.

```jsonc
// request
{ "query": "LLM-as-judge reliability", "k": 5 }
// response
{
  "mode": "live" | "demo", "query": "...", "k": 5, "data_version": "20261012-pilot-backfill",
  "results": [{ "post_id": "...", "author": "...", "author_followers": 12345, "created_at": "ISO 8601",
                "text": "...", "similarity": 0.83, "y": 0.42, "likes": 10, "reposts": 2, "replies": 1,
                "quotes": 0, "url": "https://x.com/<author>/status/<id>" | null }],
  "knn": { "value": 0.31, "n_used": 20 }
}
```
The zod schemas in `src/lib/retrieval-contract.ts` are the source of truth; the backend must return this shape.

## Container

```bash
docker build -t vantagex-frontend src/frontend
docker run -p 3000:3000 -e SESSION_SECRET=... vantagex-frontend
```
Multi-stage build on `node:22-alpine`, Next.js standalone server, non-root user, port 3000, health check at `/api/health`.
Deploy target: Cloud Run (MS3/MS4), then GKE (MS5).
