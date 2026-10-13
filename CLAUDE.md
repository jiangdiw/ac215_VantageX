# CLAUDE.md

Guidance for coding agents (and humans) working in this repo. Project overview: [README.md](README.md).

## Layout
- `src/crawl/`: Apify runner, canonical `post.v1` schema, source adapters, snapshot crawl CLI. Details: `src/crawl/README.md`.
- `src/ingest/`, `src/retrieve/`: containers; clean/label/chunk/embed into Chroma, and the retrieval example.
- `src/api/`: FastAPI ML service (retrieval, personal index, grounded drafting with Claude). Runs on VM `vantagex-ml`; RAG design in `docs/infrastructure.md`.
- `src/frontend/`: Next.js 16 web app (App Router, Cache Components). Details: `src/frontend/README.md`; UI rules: `docs/ui_spec.md`.
- `data/`: `accounts/` (handle lists + `account.v1` annotations, in git), `raw/` and `canonical/` (DVC only, never git), `sample/` (synthetic).
- `docs/`: `gcp_setup.md` (cloud project), `data_workflow.md` (crawl -> DVC -> GCS), `account_annotations.md` (subfield / role / affiliation definitions), `msN/` (milestone write-ups).

## Commands
```bash
make test                 # ingest / retrieve unit tests (plain python3)
make test-crawl           # crawl schema, adapter and CLI tests (uv)
make test-api             # ML API tests (uv)
make crawl SNAPSHOT=<YYYYMMDD-purpose> SINCE=YYYY-MM-DD UNTIL=YYYY-MM-DD [ACCOUNTS=data/accounts/<list>.txt] [PER_ACCOUNT=300]
make data-push            # dvc add data/raw data/canonical && dvc push; then commit data/*.dvc
make data-pull            # dvc pull
make frontend-dev         # web app on :3000 (demo mode without config)
make frontend-test        # vitest + eslint
```
Cloud: GCP project `vantagex-ac-215`; DVC remote `gcs` = `gs://vantagex-ac215-data/dvc_store`; app DB Cloud SQL `vantagex-db` (IAM auth); auth via Application Default Credentials.
Every cloud resource, secret and env var: [docs/infrastructure.md](docs/infrastructure.md). Update it when you create, rename or remove a resource.
Full data procedure: [docs/data_workflow.md](docs/data_workflow.md).

## Rules
- Never commit raw or canonical data, Apify exports, or anything containing post text. Data goes through DVC to the private bucket.
- Never write secrets (Apify token, GCP keys) into files other than the git-ignored `.env`. Never print the token.
- Snapshots under `data/raw/` and `data/canonical/` are immutable; crawl a new snapshot instead of editing one.
- Every Apify run needs a spending cap (`max_total_charge_usd`); `crawl.py` sets one per run.
- Downstream code reads the canonical schema (`to_pipeline_record` / `posts_flat.jsonl`), never source-specific fields. A new data source means a new adapter in `src/crawl/adapters/`.
- Schema field names are English and follow the X API v2 data dictionary. If `schema.py` changes, run `python schema.py` to regenerate `schemas/post.v1.schema.json` (a test checks it), and bump the version for breaking changes.
- Claude calls live only in `src/api` (key in Secret Manager `vantagex-anthropic-api-key`); default model `claude-opus-5-5`. Drafts may state only facts from the user's idea or publishable material; `internal` material never goes to the model.
- Account annotations use the controlled vocabularies in `schema.py` (`Subfield`, `Role`); never invent new values in data files.
- Tests use synthetic fixtures only, never real post text.
- Frontend: Next.js 16 changed APIs (Proxy replaces Middleware, Cache Components). Read `node_modules/next/dist/docs/` before changing framework code. Auth checks go through `src/lib/dal.ts`; session reads sit inside `<Suspense>`. Follow `docs/ui_spec.md` (tokens, components, states). Public pages never show full scraped post text.
- Git: one local commit per finished feature, conventional messages (`feat(crawl): ...`, `docs: ...`). Do not push or open PRs unless asked. This is a team repo (owner: Diwen); keep changes small and explain changes to others' modules.
- Database: change `src/frontend/src/db/schema.ts`, run `npm run db:generate`, commit the new migration; never edit an applied migration. Apps connect with IAM auth (no DB passwords in env files). Secrets live in Secret Manager; never print them.
- Code, comments and docs in the repo are in English.
