# Testing

What we test, how the tests are organized, how to run them locally, and the coverage numbers. CI runs all of it on
every push and pull request; see [ci.md](ci.md) for the workflows.

Every test starts its description with its **type** and **one sentence saying what it does**, then a `Why:` line:

```python
def test_new_weekly_file_is_served_without_restart(server):
    """System test: after the weekly job replaces trends.json, the running API serves the new week without a restart.

    Why: the trend API runs continuously and is never redeployed for new data; ...
    """
```

TypeScript tests carry the same two lines as `//` comments (or a `/** */` block) above `it(...)`. CI enforces the rule
with `scripts/check_test_labels.py` (also part of `make lint`): a test without a label fails the lint job.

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
| **System** | The real service process started like in production (uvicorn, Chroma server, Docker image), driven over HTTP along a user flow. | health -> similar posts -> draft with sources; Claude unreachable -> 502 |

### Every component has its own tests, at several levels

Counts are test functions (a parametrized test counts once; vitest `it.each` counts once).

| Component | Where | Unit | Isolation | Integration | System | Cross-component chain | Total |
|---|---|---|---|---|---|---|---|
| ML API | `src/api/tests/` | 14 | 13 | — | 3 | draft chain | 30 |
| Trend API | `src/trend_api/tests/` | 1 | 1 | 11 | 3 (+ container smoke test in CI) | trend chain | 16 |
| Trend model | `src/trends/tests/` | 19 | 4 | 9 | — | trend chain | 32 |
| Collector | `src/collect/tests/` | 24 | 24 | 11 | — | — (see gaps) | 59 |
| Crawler | `src/crawl/tests/` | 17 | 12 | 3 | — | crawler -> ingest (1) | 33 |
| Ingest / retrieve | `tests/test_pipeline.py`, `tests/test_ingest_retrieve.py` | 17 | 6 | 1 | — | draft chain, crawler -> ingest | 24 |
| Frontend | `src/frontend/src/**/*.test.ts(x)` | 91 | 175 | — | — | trend chain, draft chain | 266 |

What the levels cover, per component:

| Component | Unit | Isolation | Integration / System |
|---|---|---|---|
| ML API | prompt building (sources cannot break out of their tags), Claude response parsing, knn(x), Chroma retries, drafter choice | endpoints through TestClient with in-memory Chroma and mock/fake Claude; 503 (index missing) and 502 (drafter failed); startup wiring | System: Chroma server + API process: index missing -> 503 then recovers; health -> similar posts -> draft with sources; Claude unreachable -> 502 |
| Trend API | request-id log field | error logging with a failing store | Integration: routes + real file store + logging. System: browse list and one name; new weekly file served without restart; broken file keeps last week |
| Trend model | name extraction, labels, training gate, null test | categorize with a fake LLM; GCS I/O and CLI with a fake bucket | features never read the future; features -> train -> score on synthetic data |
| Collector | language/topic filters, generic names, retry/backoff, parsers | every source adapter against a fake HTTP server; runner; full CLI cycle against a fake Hacker News API | freeze / clean / export / check on a real local store |
| Crawler | canonical post/account schema, Bluesky adapter, committed JSON schemas | crawl script and snapshot check against a fake Bluesky API | Integration: `backfill` writes a snapshot whose manifest and hashes match the files; `check_snapshot` reads it back and finds a post deleted after the crawl; snapshots cannot be overwritten |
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
| Frontend | Integration, System | a real end-to-end run needs a browser (Playwright), Google sign-in and a database; the app's database is the shared production one, which CI must not touch | pages are rendered in jsdom and driven like a user, with the database, session and backends faked (Isolation); the cross-component tests run the web app's real clients against the real APIs; browser end-to-end tests are planned for MS5 |

### Components connected: cross-component integration tests

`tests/cross_component/` (Python orchestrator) + `src/frontend/src/cross-component/cross-component.test.ts` (vitest).
Each component runs as itself, in its own environment, and hands its real output to the next one. CI workflow
`cross-component.yml`; locally `make test-cross` (~20 s after the environments exist; the frontend half needs Node 22).

| Chain | Tests | What is checked at each hand-off |
|---|---|---|
| **Trend chain**: trend model (real `train` + `score`) -> `trends.json` -> trend API (uvicorn) -> web app trend client | 2 Python + 1 vitest | the API serves exactly the file the model wrote (week, versions, ranking, scores, weekly series); the web app's `getTrendSuggestions()` shows the model's top 3 names in order |
| **Draft chain**: ingest entry point -> Chroma server -> ML API (uvicorn) -> web app retrieval client + draft contract | 3 Python + 2 vitest | `/health` matches the ingest report (vector count, data version); retrieved posts carry the metadata ingest stored; the web app's `retrieve()` and `DraftResponse` contract read the live responses |
| **Crawler -> ingest** (`src/crawl/tests/test_crawl_integration.py`) | 1 Python | the `posts_flat.jsonl` the crawler writes goes through the ingest pipeline (clean, labels, chunks, Chroma metadata) without losing a post |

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

Line coverage of each component's own code (tests excluded), as of this change. CI fails a component below 50 %
(MS4 requirement for API and backend code).

| Component | Tests | Line coverage | CI threshold |
|---|---|---|---|
| ML API (`src/api/app`) | 30 | 93 % (`main.py` 100 %) | 50 % |
| Trend API (`src/trend_api/app`) | 16 (20 with parametrized cases) | 95 % | 50 % |
| Trend model (`src/trends/trends`) | 32 (+1 skipped) | 88 % | 50 % |
| Collector (`src/collect/collect`) | 59 | 93 % | 50 % |
| Crawler (`src/crawl`) | 33 | 90 % | 50 % |
| Ingest / retrieve (`src/ingest`, `src/retrieve`) | 24 | 96 % | 50 % |
| Frontend (`src/frontend/src`) | 266 (301 with `it.each` rows) | 96 % | 50 % |

Notes:
- System and cross-component tests run the services in separate processes, so coverage.py does not count their lines;
  the numbers above come from unit, isolation and integration tests.
- Frontend: every API route, lib module, page and component has tests (most files 100 % of lines). Test helpers in
  `src/frontend/src/test/` (a fake Drizzle database, a server-component renderer) are excluded from coverage.
- The trend model's skipped test compiles the Vertex AI pipeline and runs only when the optional `pipeline`
  dependency group (kfp) is installed.

## Known gaps (next steps for MS5)

- Collector: the GitHub 403 rate-limit wait (`x-ratelimit-reset`) is not tested.
- Collector -> trend model: the trend model's tests build data versions with their own helper (`tests/helpers.py`);
  no test feeds a version frozen by the real collector into `trends features` yet.
- Frontend: browser end-to-end tests (Playwright) of sign-in -> trend row -> draft, against a test database.
