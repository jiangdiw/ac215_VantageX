# Testing

What we test, how the tests are organized, how to run them locally, and the coverage numbers. CI runs all of it on
every push and pull request; see [ci.md](ci.md) for the workflows.

**Every single test, with its file, type and a one-sentence description, is listed in
[test_catalog.md](test_catalog.md)** (543 tests). This page explains the strategy; the catalog is the inventory.

## Where the tests are

| Component | Test folder | Run with | Framework |
|---|---|---|---|
| ML API | `src/api/tests/` | `make test-api` | unittest |
| Trend API | `src/trend_api/tests/` | `make test-trend-api` | pytest |
| Trend model | `src/trends/tests/` | `make test-trends` | pytest |
| Collector | `src/collect/tests/` | `make test-collect` | unittest |
| Crawler | `src/crawl/tests/` | `make test-crawl` | unittest |
| Ingest / retrieve | `tests/test_*.py` (repo root) | `make test-ingest-retrieve` | unittest |
| Frontend | next to the code: `src/frontend/src/**/*.test.ts(x)` | `make frontend-test` | vitest (+ Testing Library, jsdom) |
| Cross-component | `tests/cross_component/` + `src/frontend/src/cross-component/` | `make test-cross` | unittest + vitest |
| End-to-end (browser) | `src/frontend/e2e/*.spec.ts` + orchestrator `tests/e2e/run_e2e.py` | `make test-e2e` | Playwright (real Chromium) |

`make test` runs every Python component; `make lint` also checks that every test is labeled and that the catalog is
current.

## How CI runs the tests

GitHub Actions (`.github/workflows/`, full details in [ci.md](ci.md)) runs on **every push to any branch and every pull
request**. Each component has its own workflow with a `paths` filter, so only the components a change touches are
checked (a collector change does not rebuild the ML API image). Every workflow also has a **Run workflow** button.

| Workflow | What it runs | Fails the build when |
|---|---|---|
| `api.yml`, `trend-api.yml`, `trends.yml`, `collect.yml`, `crawl.yml`, `pipeline.yml` (all through the shared `python-component.yml`) | 1. flake8, test-label check, test-catalog check -> 2. the component's tests under coverage.py, coverage table on the run's summary page, HTML report as an artifact -> 3. `docker build` of the component's image(s) | a lint error, an unlabeled test, an outdated `test_catalog.md`, a failing test, line coverage **below 70 %**, or an image that does not build |
| `trend-api.yml` (extra job) | container smoke test: the built image starts, `/` is 200, `/health` is 503 without a scores file | the container does not start or answers wrongly |
| `frontend.yml` | ESLint, test-label and catalog checks -> vitest with v8 coverage -> `next build` -> `docker build` | same as above, with the 70 % line threshold set in `vitest.config.ts` |
| `cross-component.yml` | `tests/cross_component/`: the trend chain and the draft chain with every component running as itself, including the frontend half in Node 22 | any hand-off between components breaks (file format, metadata, response schema) |
| `e2e.yml` | browser end-to-end tests: a Postgres service container, the trend API, Chroma + ingest + ML API and the web app's production build, driven by Playwright in Chromium | any user flow breaks in a real browser; traces, screenshots, videos and service logs are uploaded on failure |

Stage order follows the lecture's pipeline: cheap checks first (lint), then tests, then the container build, which
only starts after lint and tests passed. CI needs **no secrets** (Claude, Bluesky, GitHub, GCS and the database are
faked) and never touches the shared Cloud SQL database. A newer push to the same branch cancels the older run.

Where to see results: the Actions tab, or the checks on a pull request. Each run's **Summary** has a coverage table
per component; the **Artifacts** section has the HTML coverage report (`coverage-<component>`).

Every test starts its description with its **type** and **one sentence saying what it does**, then a `Why:` line:

```python
def test_new_weekly_file_is_served_without_restart(server):
    """System test: after the weekly job replaces trends.json, the running API serves the new week without a restart.

    Why: the trend API runs continuously and is never redeployed for new data; ...
    """
```

TypeScript tests carry the same two lines as `//` comments (or a `/** */` block) above `it(...)`. Helper functions,
fixtures and fake classes in test files have a docstring too, saying what they build or fake.

Two scripts keep this true, both run in every component's CI lint job and in `make lint`:
- `scripts/check_test_labels.py`: a test without a type label fails the job.
- `scripts/test_catalog.py --check`: fails when [test_catalog.md](test_catalog.md) no longer matches the tests.
  After adding or changing tests, run `make test-catalog` and commit the regenerated file.

## Tools

| Tool | Used for |
|---|---|
| **pytest** | Trend model (`src/trends`) and trend API (`src/trend_api`) tests; fixtures such as `tmp_path` |
| **unittest** (standard library) | ML API, collector, crawler, ingest/retrieve tests; `unittest.mock` for fakes |
| **coverage.py** | Line coverage of every Python component (`coverage run -m ...`, `coverage report`) |
| **FastAPI TestClient** | Calling an API in-process without a server (isolation and integration tests) |
| **uvicorn + urllib** | Starting the real API process and calling it over HTTP (system tests) |
| **Chroma server (`chroma run`)** | A real vector-database process for the ML API system test and the cross-component draft chain |
| **vitest** + **@vitest/coverage-v8** | Frontend unit and isolation tests and their coverage; the frontend half of the cross-component tests |
| **Testing Library** (`@testing-library/react`, `user-event`) + **jsdom** | Rendering React components and pages in a simulated browser and driving them like a user (click, type, upload) |
| **flake8**, **ESLint** | Static checks (lint), run in CI before the tests |

All tests use synthetic data only (no collected post text), and no test needs a secret or the network:
Claude, Bluesky, GitHub, Hugging Face, arXiv, Hacker News and GCS are replaced by fakes.

## Test types

We follow the test pyramid from the lecture: many fast unit tests, fewer isolation and integration tests, and a few
system and cross-component tests on the most important flows.

| Type | What it means here | Example |
|---|---|---|
| **Unit** | One function or class on its own, inputs built in memory. | `normalizePaperUrl` turns an arXiv page into its PDF link |
| **Isolation** | One whole component driven through its public boundary (HTTP endpoint via TestClient, CLI command, container `main()`, client module) with every external dependency replaced by a fake: Claude, Chroma, Bluesky/GitHub/arXiv APIs, GCS, other components. | `/draft` returns 502 when the (fake) drafter fails |
| **Integration** | Several real parts of one component working together, with no fake at the junction being tested (synthetic data is fine). | freeze -> clean -> export on a real local store |
| **Integration (cross-component)** | Two or more of our components connected through their real interface (a file, Chroma, HTTP), each running as itself. | trend model writes trends.json -> trend API serves it -> web app client shows the top names |
| **System** | The real service process started like in production (uvicorn, Chroma server, Docker image), driven over HTTP along a user flow; or the **whole application in a real browser** (end-to-end, Playwright). | health -> similar posts -> draft with sources; Claude unreachable -> 502; sign up -> trend row -> draft in Chromium |

### Every component has its own tests, at several levels

Counts are test functions (a parametrized test counts once; vitest `it.each` counts once).

| Component | Where | Unit | Isolation | Integration | System | Cross-component chain | Total |
|---|---|---|---|---|---|---|---|
| ML API | `src/api/tests/` | 14 | 19 | — | 3 | draft chain | 36 |
| Trend API | `src/trend_api/tests/` | 10 | 4 | 11 | 3 (+ container smoke test in CI) | trend chain | 28 |
| Trend model | `src/trends/tests/` | 31 | 22 | 9 | — | trend chain | 62 |
| Collector | `src/collect/tests/` | 44 | 24 | 11 | — | — (see gaps) | 79 |
| Crawler | `src/crawl/tests/` | 19 | 21 | 3 | — | crawler -> ingest (1) | 44 |
| Ingest / retrieve | `tests/test_pipeline.py`, `tests/test_ingest_retrieve.py` | 17 | 6 | 1 | — | draft chain, crawler -> ingest | 24 |
| Frontend | `src/frontend/src/**/*.test.ts(x)` | 91 | 175 | — | — | trend chain, draft chain | 266 |
| End-to-end (browser) | `src/frontend/e2e/*.spec.ts` | — | — | — | 8 | the whole app | 8 |

What the levels cover, per component:

| Component | Unit | Isolation | Integration / System |
|---|---|---|---|
| ML API | prompt building (sources cannot break out of their tags), Claude response parsing, knn(x), Chroma retries, drafter choice | endpoints through TestClient with in-memory Chroma and mock/fake Claude; every Claude error (rate limit, 5xx, unreachable, timeout, no text, malformed JSON) mapped to a readable DraftError; 503 (index missing) and 502 (drafter failed); startup wiring | System: Chroma server + API process: index missing -> 503 then recovers; health -> similar posts -> draft with sources; Claude unreachable -> 502 |
| Trend API | request-id log field; score store: name keys, schema check, refresh interval, keeps the last good file, env config | error logging with a failing store; the `gs://` scores file (the Cloud Run path) with a fake GCS client: reload on a new generation, last good file kept | Integration: routes + real file store + logging. System: browse list and one name; new weekly file served without restart; broken file keeps last week |
| Trend model | name extraction, labels, training gate, null test, W&B tracker modes | categorize with a fake LLM; GCS I/O, `gs://` data-version download and copies, Secret Manager key and CLI with fakes; W&B logging with a fake `wandb`; training stops before writing a model when tracking is on but `wandb` is missing; automatic retraining (newest data version, submit once, retry after a failed submission) on an in-memory object store | features never read the future; features -> train -> score on synthetic data |
| Collector | language/topic filters (incl. non-Latin scripts), generic names, retry/backoff incl. GitHub 403 rate-limit wait and network errors, parsers | every source adapter against a fake HTTP server; runner; full CLI cycle against a fake Hacker News API | freeze / clean / export / check on a real local store |
| Crawler | canonical post/account schema, Bluesky adapter, committed JSON schemas, account list parsing | crawl script and snapshot check against a fake Bluesky API; `get_json` retries (429 Retry-After, 5xx backoff, network errors) with a fake `urlopen` | Integration: `backfill` writes a snapshot whose manifest and hashes match the files; `check_snapshot` reads it back and finds a post deleted after the crawl; snapshots cannot be overwritten |
| Ingest / retrieve | cleaning, labels, chunks, knn(x), Chroma wait, embedder copies identical | `ingest.main()` / `retrieve.main()` on the sample file against a fake Chroma | sample file through the whole cleaning + labeling path |
| Frontend | paper-link rules (SSRF), PDF text, source limits, trend picking, anonymization, contracts; presentational components (`ui.tsx`, charts, post card, drafts list, sources picker) | every API route with a fake database and session (sign-in required, demo account read-only, owner-only access, 50-source / 100k-character / 20 MB / 300-page limits, 502 on backend errors); lib modules with a fake DB / fetch (internal sources never sent, DNS-rebinding guard); pages and panels in jsdom with a fake `fetch` (Ideas studio: search, draft, history, deep links; Source library: upload, link, note, permission, delete; sign-in and account forms) | see cross-component below |

### Why some components have no integration or system tests

System tests are for components that run as **services with a user flow**: the ML API and the trend API. The other
components are batch jobs or offline tools, so their place in the system is covered by the cross-component chains.

| Component | Missing | Reason | Covered instead by |
|---|---|---|---|
| ML API | Integration | its in-process tests fake Claude, so they are Isolation by definition | 3 System tests (real Chroma server + API process) and the draft chain (real ingest -> Chroma -> API -> web app) |
| Trend model | System | a weekly batch job (Vertex AI), no HTTP interface and no user interacts with it | the trend chain runs its real train + score and hands trends.json to the API and the web app |
| Collector | System | a batch job whose real flow calls arXiv, GitHub, Hugging Face, Hacker News and Bluesky; doing that in CI would be flaky (rate limits, changing sites), need tokens and touch the sites' terms of use | Isolation: full CLI cycle against a fake API; Integration: freeze / clean / export / check on a real store |
| Crawler | System | an offline MS2 tool run by hand; its only external dependency is the Bluesky API | Integration: backfill -> snapshot files -> check_snapshot; crawler -> ingest hand-off |
| Ingest / retrieve | System | batch containers that exit when done, not services | the draft chain runs the real `ingest.py` into a real Chroma server read by the real ML API |
| Frontend | Integration | pages are tested in jsdom with fakes (Isolation) and, whole, in a real browser (System) | the browser end-to-end tests below run the web app with every real dependency except Claude |

### Components connected: cross-component integration tests

`tests/cross_component/` (Python orchestrator) + `src/frontend/src/cross-component/cross-component.test.ts` (vitest).
Each component runs as itself, in its own environment, and hands its real output to the next one. CI workflow
`cross-component.yml`; locally `make test-cross` (~20 s after the environments exist; the frontend half needs Node 22).

| Chain | Tests | What is checked at each hand-off |
|---|---|---|
| **Trend chain**: trend model (real `train` + `score`) -> `trends.json` -> trend API (uvicorn) -> web app trend client | 2 Python + 1 vitest | the API serves exactly the file the model wrote (week, versions, ranking, scores, weekly series); the web app's `getTrendSuggestions()` shows the model's top 3 names in order |
| **Draft chain**: ingest entry point -> Chroma server -> ML API (uvicorn) -> web app retrieval client + draft contract | 3 Python + 2 vitest | `/health` matches the ingest report (vector count, data version); retrieved posts carry the metadata ingest stored; the web app's `retrieve()` and `DraftResponse` contract read the live responses |
| **Crawler -> ingest** (`src/crawl/tests/test_crawl_integration.py`) | 1 Python | the `posts_flat.jsonl` the crawler writes goes through the ingest pipeline (clean, labels, chunks, Chroma metadata) without losing a post |

### The whole application in a real browser: end-to-end tests

`src/frontend/e2e/*.spec.ts` (Playwright) run in **real Chromium** against the **whole application**, started by
`tests/e2e/run_e2e.py`: a throwaway Postgres (a Docker container locally, a service container in CI), the trend API on
`tests/e2e/fixtures/trends.json`, Chroma filled by the real ingest job from `data/sample/`, the ML API, and the web
app's production build (the same standalone server the container image runs). Only Claude is replaced (the ML API's
mock drafter). Each test signs up its own fresh user. Labeled `System test:` (they are system tests of the whole app).

| Spec | User flow |
|---|---|
| `account.spec.ts` | anonymous visit to `/ideas` -> redirected to sign-in; create an account -> lands in the workspace -> sign in again; wrong password refused (no session); repeated attempts get 429 from the sign-in rate limit |
| `ideas.spec.ts` | the trend row shows the trend API's top names and clicking one starts a post; an idea -> 3 drafts + similar posts, saved in the history after a reload |
| `sources.spec.ts` | a publishable note added in the Source library grounds the next draft ("Facts from <note>"); an internal note is never cited |

Better Auth's sign-in rate limit stays on (the tests run the production configuration); the helper
`submitAuthForm()` waits out a 429 the way a person would. Playwright retries are off, so a flaky test fails instead
of passing on a rerun. Run: `make test-e2e` (Docker, uv, Node 22; ~3 min). In CI: `e2e.yml`.

## Run the tests locally

Python components use [uv](https://docs.astral.sh/uv/); the first run creates each component's environment.

```bash
make test-api              # ML API: unit + isolation + system (starts Chroma and uvicorn itself, ~10 s)
make test-trend-api        # trend API: unit + isolation + integration + system
make test-trends           # trend model (~1.5 min)
make test-collect          # collector (standard library only)
make test-crawl            # crawler
make test-ingest-retrieve  # ingest / retrieve
make test                  # all of the Python ones above
make frontend-test         # vitest + ESLint (needs Node 22: npm --prefix src/frontend ci first)
make test-cross            # cross-component chains (trend chain, draft chain)
make test-e2e              # browser end-to-end tests (Docker for Postgres, uv, Node 22; ~3 min)
make lint                  # flake8 on all Python code + test label check
```

One file or one test:

```bash
cd src/api && uv run --group dev python -m unittest tests.test_system -v
cd src/trend_api && uv run --group dev pytest -q tests/test_system.py
cd src/trends && uv run --group dev pytest -q tests/test_features.py -k future
```

Coverage, the same way CI measures it (example: ML API; swap the folder, `--source` and test command per component):

```bash
cd src/api
uv run --group dev --with coverage coverage run --source=app -m unittest discover -s tests -t .
uv run --group dev --with coverage coverage report --show-missing    # add: coverage html  -> htmlcov/index.html
```

Frontend coverage: `npm --prefix src/frontend run test:coverage` (report in `src/frontend/coverage/`).

## Coverage

Line coverage of each component's own code (tests excluded), as of this change. CI fails a component below 70 %
(MS5 requirement; it was 50 % in MS4). The functions the tests do not fully run are listed on every run's summary page,
and the current list is in [ms5/ci_cd.md](ms5/ci_cd.md#untested-code).

| Component | Tests | Line coverage | CI threshold (MS5) |
|---|---|---|---|
| ML API (`src/api/app`) | 36 | 96 % (`main.py`, `drafting.py` 100 %) | 70 % |
| Trend API (`src/trend_api/app`) | 28 (33 with parametrized cases) | 99 % (`store.py` 100 %) | 70 % |
| Trend model (`src/trends/trends`) | 60 (+2 skipped) | 94 % | 70 % |
| Collector (`src/collect/collect`) | 79 | 96 % | 70 % |
| Crawler (`src/crawl`) | 44 | 96 % | 70 % |
| Ingest / retrieve (`src/ingest`, `src/retrieve`) | 24 | 96 % | 70 % |
| Frontend (`src/frontend/src`) | 266 (301 with `it.each` rows) | 96 % | 70 % |

Notes:
- System and cross-component tests run the services in separate processes, so coverage.py does not count their lines;
  the numbers above come from unit, isolation and integration tests.
- Frontend: every API route, lib module, page and component has tests (most files 100 % of lines). Test helpers in
  `src/frontend/src/test/` (a fake Drizzle database, a server-component renderer) are excluded from coverage.
- The trend model's two skipped tests compile the Vertex AI pipeline and run only when the optional `pipeline`
  dependency group (kfp) is installed. The retraining tests (`test_retrain.py`) cover `src/trends/vertex/retrain.py`,
  which is outside the measured package.

## Deliberately not tested

Coverage is not 100 % on purpose in a few places; these lines are left out for a reason, not by oversight:

| Code | Why it has no test |
|---|---|
| `src/trends/trends/categorize.py`: loading the local LLM (torch / transformers) | optional feature (`python -m trends categorize`) that downloads several GB of model weights; the model does not use it. The categorize logic around it is tested with a fake scorer |
| `SentenceTransformerEmbedder` in `src/api/app/embedder.py` and `src/retrieve/embedder.py` | the three `embedder.py` copies are byte-identical (a test checks this) and the `src/ingest` copy is tested with a fake model |
| `src/collect/collect/common.py` `fetch()`: the raw `urllib` call | the one function every collector test replaces with a fake server; the retry and rate-limit logic around it is tested |
| `__main__.py` files of the collector and the trend model | one line each that calls `cli.main()`, which is tested |

## Known gaps (next steps for MS5)

- Collector -> trend model: the trend model's tests build data versions with their own helper (`tests/helpers.py`);
  no test feeds a version frozen by the real collector into `trends features` yet.
- End-to-end: Google sign-in is not covered (it needs Google's servers); the tests use email + password. Live
  Bluesky search needs a Bluesky account, so the E2E run only sees its "unavailable" state.
