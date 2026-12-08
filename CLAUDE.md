# CLAUDE.md

Guidance for coding agents (and humans) working in this repo. Project overview: [README.md](README.md).

## Layout
- `src/crawl/`: Bluesky crawler (public API, no login), canonical `post.v2` schema, snapshot crawl CLI. Details: `src/crawl/README.md`.
- `src/ingest/`, `src/retrieve/`: containers; clean/label/chunk/embed into Chroma, and the retrieval example.
- `src/api/`: FastAPI ML service (retrieval, grounded drafting with Claude). Runs on VM `vantagex-ml`; RAG design in `docs/infrastructure.md`.
- `src/frontend/`: Next.js 16 web app (App Router, Cache Components). Details: `src/frontend/README.md`; UI rules: `docs/ui_spec.md`.
- `data/`: `accounts/` (handle lists + account annotations, in git), `raw/` and `canonical/` (DVC only, never git), `raw-<snap>.dvc` and `canonical-<snap>.dvc` pointers (in git), `sample/` (synthetic).
- `docs/`: `gcp_setup.md` (cloud project), `data_workflow.md` (crawl -> DVC -> GCS), `account_annotations.md` (subfield / role / affiliation definitions), `msN/` (milestone write-ups).

## Commands
```bash
make test                 # every Python component's tests
make test-ingest-retrieve # ingest / retrieve container tests (plain python3)
make test-crawl           # crawl schema, adapter and CLI tests (uv)
make test-api             # ML API tests (uv)
make crawl SNAPSHOT=<YYYYMMDD-purpose> SINCE=YYYY-MM-DD UNTIL=YYYY-MM-DD [ACCOUNTS=data/accounts/<list>.txt] [CAP=200]
make data-push SNAPSHOT=<name>  # dvc add that snapshot, move its pointers to data/, dvc push; then commit them
make data-pull            # dvc pull
make frontend-dev         # web app on :3000 (demo mode without config)
make frontend-test        # vitest + eslint
make test-catalog         # regenerate docs/test_catalog.md after adding or changing tests
```
Cloud: GCP project `vantagex-ac-215`; DVC remote `gcs` = `gs://vantagex-ac215-data/dvc_store`; app DB Cloud SQL `vantagex-db` (IAM auth); auth via Application Default Credentials.
Every cloud resource, secret and env var: [docs/infrastructure.md](docs/infrastructure.md). Update it when you create, rename or remove a resource.
Full data procedure: [docs/data_workflow.md](docs/data_workflow.md).

## Rules
- Never commit raw or canonical data, crawl exports, or anything containing post text. Data goes through DVC to the private bucket.
- Never write secrets (GCP keys, any API token) into files other than the git-ignored `.env`. Never print a token.
- Snapshots under `data/raw/` and `data/canonical/` are immutable; crawl a new snapshot instead of editing one.
- Push one snapshot at a time by name (`make data-push SNAPSHOT=...`). Never push whole `data/raw` or `data/canonical` folders.
- Downstream code reads the canonical schema (`to_pipeline_record` / `posts_flat.jsonl`), never source-specific fields. A new data source means a new adapter in `src/crawl/adapters/`.
- Schema field names are English and follow the Bluesky AT Protocol where possible. If the post or account schema changes, regenerate `schemas/post.v2.schema.json` and `schemas/account.v2.schema.json` with `write_json_schema` in `src/crawl/bluesky.py` (a test checks them), and bump the version for breaking changes.
- Claude calls live only in `src/api` (key in Secret Manager `vantagex-anthropic-api-key`); default model `claude-opus-5-5`. Drafts may state only facts from the user's idea or publishable sources (stored as text in Postgres, sent with each `/draft` request); `internal` sources never leave the database.
- Account annotations use the controlled vocabularies in `schema.py` (`Subfield`, `Role`); never invent new values in data files.
- Tests use synthetic fixtures only, never real post text. Every test's docstring/comment starts with `<Type> test: <one sentence>`
  (Unit, Isolation, Integration, Integration (cross-component), System) plus a `Why:` line; then run `make test-catalog` (CI checks both).
- Frontend: Next.js 16 changed APIs (Proxy replaces Middleware, Cache Components). Read `node_modules/next/dist/docs/` before changing framework code. Auth checks go through `src/lib/dal.ts`; session reads sit inside `<Suspense>`. Follow `docs/ui_spec.md` (tokens, components, states). Public pages never show full scraped post text.
- Git: one local commit per finished feature, conventional messages (`feat(crawl): ...`, `docs: ...`). Do not push or open PRs unless asked. This is a team repo (owner: Diwen); keep changes small and explain changes to others' modules.
- Database: change `src/frontend/src/db/schema.ts`, run `npm run db:generate`, commit the new migration; never edit an applied migration. Apps connect with IAM auth (no DB passwords in env files). Secrets live in Secret Manager; never print them.
- Code, comments and docs in the repo are in English.
