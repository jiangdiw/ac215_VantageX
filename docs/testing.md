# Testing

What we test, how the tests are organized, how to run them locally, and the coverage numbers. CI runs all of it on
every push and pull request; see [ci.md](ci.md) for the workflows.

Every test has a comment (Python: a docstring; TypeScript: a `// What:` / `// Why:` comment above `it(...)`) saying
what it checks and why it is needed. Read those first when you need to explain a test.

## Tools

| Tool | Used for |
|---|---|
| **pytest** | Trend model (`src/trends`) and trend API (`src/trend_api`) tests; fixtures such as `tmp_path` |
| **unittest** (standard library) | ML API, collector, crawler, ingest/retrieve tests; `unittest.mock` for fakes |
| **coverage.py** | Line coverage of every Python component (`coverage run -m ...`, `coverage report`) |
| **FastAPI TestClient** | Calling an API in-process without a server (integration tests) |
| **uvicorn + urllib** | Starting the real API process and calling it over HTTP (system tests) |
| **Chroma server (`chroma run`)** | A real vector-database process for the ML API system test |
| **vitest** + **@vitest/coverage-v8** | Frontend unit tests and their coverage |
| **flake8**, **ESLint** | Static checks (lint), run in CI before the tests |

All tests use synthetic data only (no collected post text), and no test needs a secret or the network:
Claude, Bluesky, GitHub, Hugging Face, arXiv, Hacker News and GCS are replaced by fakes.

## Test levels

We follow the test pyramid from the lecture: many fast unit tests, fewer integration tests, a few system tests on
the most important user flows.

### Unit tests: one function or module on its own

| Component | Where | Examples |
|---|---|---|
| Collector | `src/collect/tests/` | language and topic filters, generic-name rules, retry/backoff, every source adapter against a fake HTTP server |
| Trend model | `src/trends/tests/` | name candidates, features never read future weeks, labels, training gate, scoring |
| Crawler | `src/crawl/tests/` | canonical post/account schema, Bluesky adapter, paging in `fetch_posts`, snapshot checks, committed JSON schemas match the models |
| Ingest / retrieve | `tests/test_pipeline.py`, `tests/test_ingest_retrieve.py` | cleaning, labeling, chunking, the knn(x) feature; Chroma wait/retry in both containers; the three `embedder.py` copies are identical; query prompt only on queries |
| ML API | `src/api/tests/test_api.py`, `test_main.py` | prompt building (sources cannot break out of their tags), Claude response parsing, Chroma connection retries, drafter selection from env vars |
| Frontend | `src/frontend/src/lib/*.test.ts` | paper-link rules (arXiv/OpenReview to PDF, private addresses blocked), PDF text extraction, source text limits, live Bluesky search errors and result mapping, API response contracts |

### Integration tests: several parts working together, in one process

| Component | Where | What is combined |
|---|---|---|
| ML API | `src/api/tests/test_api.py` (`TestEndpoints`, `TestSourcesEndpoint`), `test_main.py` (`TestErrorResponses`, `TestLifespan`) | FastAPI routes + request/response schemas + an in-memory Chroma collection + the drafter; includes the 503 (index missing) and 502 (drafter failed) responses |
| Trend API | `src/trend_api/tests/test_api.py` | FastAPI routes + the file-backed score store + structured request logging |
| Collector | `src/collect/tests/test_cli.py` (`test_full_cycle`) | backfill -> daily -> freeze -> export through the real CLI on a temporary store |
| Trend model | `src/trends/tests/test_train.py`, `test_score.py` | features -> training -> scoring on a small generated data version |
| Ingest / retrieve | `tests/test_ingest_retrieve.py` (`IngestMainTests`, `RetrieveMainTests`) | each container's `main()` on the sample file against an in-memory fake Chroma: ingest writes every chunk and a matching report (idempotent, reset drops old vectors); retrieve writes top-k posts and the knn(x) feature, "n/a" for an empty window |

### System tests: the real process, over HTTP, along a user flow

| Component | Where | Flow |
|---|---|---|
| ML API | `src/api/tests/test_system.py` | Starts a Chroma server and the API (uvicorn, configured by env vars like the container). 1) before ingest, "find similar posts" returns 503, then works once the index is written; 2) health -> similar posts -> draft from an idea and the author's source, with evidence; 3) Claude unreachable -> `/draft` returns 502 "Could not reach the Claude API" while search keeps working |
| Trend API | `src/trend_api/tests/test_system.py` | Starts the API on a scores file. 1) browse the trend list and open one name; 2) the weekly job publishes a new file and the running API serves it without a restart; 3) a broken file keeps the last good week and `/health` reports the failed reload |
| Trend API container | CI job `trend-api / container smoke test` | The built Docker image starts, `/` returns 200, `/health` returns 503 "unavailable" without a scores file |

## Run the tests locally

Python components use [uv](https://docs.astral.sh/uv/); the first run creates each component's environment.

```bash
make test-api         # ML API: unit + integration + system (starts Chroma and uvicorn itself, ~10 s)
make test-trend-api   # trend API: unit + integration + system
make test-trends      # trend model (~1.5 min)
make test-collect     # collector (standard library only)
make test-crawl       # crawler
make test             # ingest / retrieve
make frontend-test    # vitest + ESLint (needs Node 22: npm --prefix src/frontend ci first)
make lint             # flake8 on all Python code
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
| Trend API (`src/trend_api/app`) | 20 | 95 % | 50 % |
| Trend model (`src/trends/trends`) | 32 (+1 skipped) | 88 % | 50 % |
| Collector (`src/collect/collect`) | 59 | 93 % | 50 % |
| Crawler (`src/crawl`) | 29 | 64 % | 50 % |
| Ingest / retrieve (`src/ingest`, `src/retrieve`) | 24 | 96 % | 50 % |
| Frontend (`src/frontend/src`) | 92 | 24 % | report only |

Notes:
- System tests run the API in a separate process, so coverage.py does not count their lines; the numbers above come
  from unit and integration tests.
- Frontend: the tested code is `src/lib/` (contracts, paper links, PDF text, source limits: 77-100 %). Pages and React
  components have no tests yet. MS4 does not require a frontend threshold.
- The trend model's skipped test compiles the Vertex AI pipeline and runs only when the optional `pipeline`
  dependency group (kfp) is installed.

## Known gaps (next steps for MS5, target 70 %)

- Frontend: component tests for the Ideas page and the Draft studio; the server-side fetch with its DNS-rebinding
  guard in `paper-link.ts`; the 413 (too many pages) and 422 (scanned PDF) paths in `pdf-text.ts`.
- Collector: the GitHub 403 rate-limit wait (`x-ratelimit-reset`) is not tested.
