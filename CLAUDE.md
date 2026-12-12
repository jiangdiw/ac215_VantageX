# CLAUDE.md

Rules for coding agents (and humans) working in this repo. Claude Code reads this file at the start of every session, so it
holds only what an agent must not get wrong; everything else is in the other docs.

- What the project is, how to run, test and deploy it, and every `make` target: [README.md](README.md).
- Architecture, flows and API contracts: [application_design.md](application_design.md).
- Cloud resources, secrets and env vars (update `docs/infrastructure.md` when you create, rename or remove one): [docs/infrastructure.md](docs/infrastructure.md).
- Index of all docs: [docs/README.md](docs/README.md). Data procedure (crawl, DVC, GCS): [docs/data_workflow.md](docs/data_workflow.md).

## Rules
- `main` is protected: work on a branch and open a pull request; CI must be green and one teammate must review.
- Deploying: a merge to `main` deploys the web app and trend API to GKE (`.github/workflows/deploy.yml`). Never run `make k8s-deploy` or `kubectl apply -k deploy/k8s` without explicit image tags: the manifests pin older tags and a bare apply rolls the live cluster back. Never run `gcloud run deploy --set-secrets` without listing every secret of the service (it replaces the list).
- Never commit raw or canonical data, crawl exports, or anything containing post text. Data goes through DVC to the private bucket.
- Never write secrets (GCP keys, any API token) into files other than the git-ignored `.env`. Never print a token.
- Snapshots under `data/raw/` and `data/canonical/` are immutable; crawl a new snapshot instead of editing one.
- Push one snapshot at a time by name (`make data-push SNAPSHOT=...`). Never push whole `data/raw` or `data/canonical` folders.
- Downstream code reads the canonical schema (`to_pipeline_record` / `posts_flat.jsonl`), never source-specific fields. A new data source means a new adapter in `src/crawl/adapters/`.
- Schema field names are English and follow the Bluesky AT Protocol where possible. If the post or account schema changes, regenerate `schemas/post.v2.schema.json` and `schemas/account.v2.schema.json` with `write_json_schema` in `src/crawl/bluesky.py` (a test checks them), and bump the version for breaking changes.
- Claude calls live only in `src/api` (key in Secret Manager `vantagex-anthropic-api-key`); default model `claude-opus-5-5`. Drafts may state only facts from the user's idea or publishable sources (stored as text in Postgres, sent with each `/draft` request); `internal` sources never leave the database.
- Account annotations use the controlled vocabularies in `src/crawl/bluesky.py` (`Subfield`, `Role`); never invent new values in data files.
- Tests use synthetic fixtures only, never real post text. Every test's docstring/comment starts with `<Type> test: <one sentence>`
  (Unit, Isolation, Integration, Integration (cross-component), System) plus a `Why:` line; then run `make test-catalog` (CI checks both).
- Frontend: Next.js 16 changed APIs (Proxy replaces Middleware, Cache Components). Read `node_modules/next/dist/docs/` before changing framework code. Auth checks go through `src/lib/dal.ts`; session reads sit inside `<Suspense>`. Follow `docs/ui_spec.md` (tokens, components, states). Public pages never show full scraped post text.
- Git: one local commit per finished feature, conventional messages (`feat(crawl): ...`, `docs: ...`). Do not push or open PRs unless asked. This is a team repo (owner: Diwen); keep changes small and explain changes to others' modules.
- Database: change `src/frontend/src/db/schema.ts`, run `npm run db:generate`, commit the new migration; never edit an applied migration. Apps connect with IAM auth (no DB passwords in env files). Secrets live in Secret Manager; never print them.
- Code, comments and docs in the repo are in English.
