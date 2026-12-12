# MS4 — Design and development: the full-stack app, CI and tests

Part of [VantageX](../../README.md). Commands run from the repo root.

> MS4 write-up, kept as submitted. What changed afterwards: [ms5/](../ms5/README.md). The current architecture
> document is [application_design.md](../../application_design.md) at the repository root.

MS4 joins the pieces from MS2 (researcher-post retrieval) and MS3 (trend model and trend API) into one user-facing
application: a Next.js web app where an AI researcher picks a trending topic, looks up evidence, keeps their own sources
and gets Claude drafts grounded in them. Every push is checked by GitHub Actions: lint, tests with coverage, and a
Docker build of each service.

| Live | Link |
|---|---|
| Web app (Google or email sign-in, or the demo account) | https://vantagex-web-977384219102.us-central1.run.app |
| Trend API (from MS3) | https://vantagex-trend-api-977384219102.us-central1.run.app · [/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs) |
| CI runs | [GitHub Actions](https://github.com/jiangdiw/ac215_VantageX/actions) |

## Deliverables

| # | MS4 deliverable | Where |
|---|---|---|
| 1 | Application design document: UI and user flow, solution and technical architecture, data flow and sequence diagrams, API contracts, code organization | [application_design.md](application_design.md) |
| 2 | APIs and frontend | Web app `src/frontend` ([README](../../src/frontend/README.md)); ML API `src/api`; trend API `src/trend_api` ([README](../../src/trend_api/README.md)); API contracts in [application_design.md §6](application_design.md#6-api-contract-summary) |
| 2 | Containerization and local run | One Dockerfile per service (`src/*/Dockerfile`), built by CI on every push; `make up` runs them all locally ([Run it locally](#run-it-locally)); container list in [infrastructure.md](../infrastructure.md#containers) |
| 2 | Frontend ↔ API end to end | Browser end-to-end tests drive the real app (web app + ML API + Chroma + trend API + Postgres): [testing.md](../testing.md#the-whole-application-in-a-real-browser-end-to-end-tests); screenshots in [application_design.md §2](application_design.md#screenshots) |
| 3 | Continuous integration | 9 GitHub Actions workflows (one per component, cross-component, end-to-end) sharing one reusable Python workflow: [ci.md](../ci.md) |
| 4 | Automated tests: unit, integration, system, coverage ≥ 50 % | [testing.md](../testing.md); every test listed in [test_catalog.md](../test_catalog.md) |
| 5 | Test documentation: tools and how to run tests manually | [testing.md](../testing.md#run-the-tests-locally) |

## What is new since MS3

| Area | MS3 | MS4 |
|---|---|---|
| Frontend | Retrieval and drafting on the Ideas page | **Trending row** from the trend model (click a name to start a post); **live Bluesky search** next to the researcher search; **Source library** (PDF upload, paper links, notes; `publishable` / `internal`); drafts cite their sources ("Facts from …") |
| User sources | Chunked and embedded into a personal Chroma index on the ML VM | Stored whole as text in Postgres and sent to Claude with each draft; the personal index and the ML API's `/materials` were removed (why: [design decision D1](application_design.md#10-design-decisions-and-trade-offs)) |
| APIs | ML API `/retrieve`, `/draft`; trend API | ML API `/draft` takes the sources' text; web app routes `/api/trends`, `/api/search/live`, `/api/materials` |
| Data | Researcher snapshot `20261029-bluesky-api` (50 accounts) | `20261128-bluesky-api` (60 accounts, 3,667 posts), loaded on the VM |
| CI | none | GitHub Actions per component: flake8 / ESLint, test-label and catalog checks, tests under coverage (fails below 50 %), `next build`, `docker build`; plus cross-component and browser end-to-end workflows |
| Tests | Unit tests per component | 543 tests: unit, isolation, integration, cross-component, system and browser end-to-end (Playwright); line coverage 94–99 % per component |

## Run it locally

One command starts the whole application (web app, ML API, trend API, Postgres, Chroma) with local, synthetic data
and no cloud credentials:

```bash
make up          # = docker compose up --build
```

| Service | URL |
|---|---|
| Web app | http://localhost:3000 (create an account, or "Open the demo workspace") |
| ML API | http://localhost:8080/docs |
| Trend API | http://localhost:8081/docs |

Details and optional settings (real Claude drafts, live Bluesky search, real trend scores): the
[README quick start](../../README.md#quick-start-run-everything-locally). Screenshots of this local run:
[application_design.md §2](application_design.md#screenshots).

![Draft candidates in the locally running app](images/ideas_drafts.png)

## Tests and coverage

Line coverage of each component's own code (tests excluded); CI fails a component below 50 %. Source and details:
[testing.md](../testing.md#coverage).

| Component | Line coverage |
|---|---|
| ML API (`src/api`) | 96 % |
| Trend API (`src/trend_api`) | 99 % |
| Trend model (`src/trends`) | 94 % |
| Collector (`src/collect`) | 96 % |
| Crawler (`src/crawl`) | 96 % |
| Ingest / retrieve | 96 % |
| Frontend (`src/frontend`) | 96 % |

Run them yourself:

```bash
make test             # every Python component
make frontend-test    # vitest + ESLint
make lint             # flake8, test labels, test catalog (same as CI)
make test-cross       # components connected (trend model -> trend API -> frontend; ingest -> Chroma -> ML API -> frontend)
make test-e2e         # the whole app in a real browser (needs Docker, uv, Node 22)
```

## Demo flow (for the presentation)

1. Sign in on the web app (Google, or "Open the demo workspace").
2. **Source library**: paste an arXiv link; the paper's text is extracted and listed with its page count. Mark a
   note `internal` to show it is never sent to Claude.
3. **Ideas**: click a name in "Trending in AI"; the idea box fills in and live Bluesky posts about it appear.
4. **Search among researchers**: similar researcher posts with % match and engagement × the author's usual.
5. **Draft**: three candidates, each with the researcher posts that shaped it and "Facts from <source>".
6. **CI**: open a recent run in GitHub Actions and show the coverage table on its Summary page.

The ML VM is stopped when idle to save cost; start it before the demo
(`gcloud compute instances start vantagex-ml --zone us-central1-a`), otherwise researcher search and drafting fail.

## Design decisions (short)

| Decision | Why |
|---|---|
| Sources stored as text, sent whole to Claude (D1) | A paper is context to read, not to search; embedding on the CPU VM blocked the ML API |
| Two searches: researcher index and live Bluesky (D3) | Live shows what is said now; only the index has an engagement baseline |
| Drafts use only researcher posts as references (D4) | Live posts have no baseline, so the model cannot tell which format worked |
| Web app is the only writer of user data; ML and trend APIs are stateless (D6) | One place for auth, history and deletion |
| Graceful fallbacks (D9) | Demo data without the ML API, mock drafter without a Claude key, trending row hidden without the trend API |

All twelve, with what each one cost: [application_design.md §10](application_design.md#10-design-decisions-and-trade-offs).
