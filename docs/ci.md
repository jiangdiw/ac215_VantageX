# Continuous integration (GitHub Actions)

Every push (any branch) and every pull request runs the checks for the components it touches. Results show as a
green check or red X on the commit and the PR; each run's summary page has a coverage table per component.
What the tests cover and how they are organized: [testing.md](testing.md).

## Workflows

| Workflow file | Component | Runs when these paths change | Jobs |
|---|---|---|---|
| `api.yml` | ML API (`src/api`) | `src/api/**` | flake8 + test label/catalog checks, unittest + coverage, docker build |
| `trend-api.yml` | Trend API (`src/trend_api`) | `src/trend_api/**` | flake8 + test label/catalog checks, pytest + coverage, docker build, container smoke test |
| `trends.yml` | Trend model (`src/trends`) | `src/trends/**`, `src/collect/collect/**` (copied into the image) | flake8 + test label/catalog checks, pytest + coverage, docker build |
| `collect.yml` | Collector (`src/collect`) | `src/collect/**` | flake8 + test label/catalog checks, unittest + coverage, docker build |
| `crawl.yml` | Bluesky crawler (`src/crawl`) | `src/crawl/**`, `src/ingest/pipeline.py` | flake8 + test label/catalog checks, unittest + coverage, docker build |
| `pipeline.yml` | Ingest / retrieve (`src/ingest`, `src/retrieve`, `tests/`) | those folders | flake8 + test label/catalog checks, unittest + coverage, docker build (2 images) |
| `frontend.yml` | Web app (`src/frontend`) | `src/frontend/**`, `data/sample/materials/**` | ESLint, test label/catalog checks, vitest + coverage (fails below 70 %), `next build`, docker build |
| `cross-component.yml` | Trend chain + draft chain (`tests/cross_component/`) | **every pull request**; on a push, any component on either chain or `data/sample/**` | real components connected: trend model -> trend API -> web app client; ingest -> Chroma -> ML API -> web app clients |
| `e2e.yml` | Whole app in a real browser (`src/frontend/e2e/`) | frontend, ML API, trend API, ingest, `data/sample/**`, `tests/e2e/**` | Postgres service container + every service started by `tests/e2e/run_e2e.py`, Playwright in Chromium; artifacts on failure |
| `deploy.yml` | Continuous deployment to GKE | a push to `main` that changes `src/frontend/**`, `src/trend_api/**` or `deploy/k8s/**`; or the Run workflow button | builds the `web` and `trend-api` images tagged with the commit, pushes them, `kubectl apply -k deploy/k8s`, waits for the rollout, checks `/api/health`. See [ms5/ci_cd.md](ms5/ci_cd.md) |
| `python-component.yml` | (shared) | called by the Python workflows above | the lint / test / build steps themselves |

Every Python workflow also runs when `.flake8` or `python-component.yml` changes, because those change its checks.
All workflows have a **Run workflow** button on the Actions tab (`workflow_dispatch`).

**Why path filters:** a change in the collector does not rebuild the ML API image (PyTorch, several minutes) or the
frontend. Each component is tested on its own, the way it is deployed on its own.

**Why one shared Python workflow:** the six Python components are checked with the same steps; the caller files only
say which folder, test command and image. A change to the pipeline is made once.

## Stages and what fails the pipeline

1. **Lint** (`flake8` 7.1.1, rules in `/.flake8`; ESLint for the frontend), the **test label check**
   (`scripts/check_test_labels.py`: every test starts with "<Type> test: <one sentence>") and the **test catalog check**
   (`scripts/test_catalog.py --check`: `docs/test_catalog.md` matches the tests). Any problem fails the job.
2. **Tests + coverage.** Tests run under `coverage run`; any failing test fails the job. Then
   `coverage report --fail-under=70` fails the job if line coverage of the component's code (tests excluded) is
   below 70 % (MS5 requirement; MS4 was 50 %). The HTML report is uploaded as an artifact named `coverage-<component>`.
3. **Docker build**, only after lint and tests pass. On a pull request images are built, not pushed; `deploy.yml` pushes and
   deploys after the merge to `main`.
4. **Smoke test** (trend API): the built container starts, `/` returns 200, and `/health` returns 503
   `"unavailable"` when no scores file is configured, i.e. the API degrades instead of crashing.

A newer push to the same branch cancels the older run (`concurrency`).

## Secrets

The test workflows use none. `deploy.yml` stores no key either: it logs in to GCP with a short-lived token
(Workload Identity Federation, [ms5/ci_cd.md](ms5/ci_cd.md)). Tests use synthetic fixtures and fake clients for Claude, Bluesky, GitHub and GCS; the frontend tests fake the
database, session and backends, and `next build` needs no database. Nothing in CI can reach the shared Cloud SQL database.

## Reproduce locally

```bash
make lint                 # flake8, same version and rules as CI
make test-api             # or test-trend-api, test-trends, test-collect, test-crawl, test
make frontend-test        # vitest + ESLint
make frontend-build
```

Coverage for one component, as CI computes it (example: ML API):

```bash
cd src/api
uv run --group dev --with coverage coverage run --source=app -m unittest discover -s tests -t .
uv run --group dev --with coverage coverage report --show-missing
```

## Coverage (line coverage, tests excluded)

| Component | Coverage |
|---|---|
| ML API (`app`) | 96 % |
| Trend API (`app`) | 99 % |
| Trend model (`trends`) | 94 % |
| Collector (`collect`) | 96 % |
| Crawler | 96 % |
| Ingest / retrieve | 96 % |
| Frontend (`src`) | 96 % |

Every component, the frontend included, fails CI below 70 % of lines (MS5). Details per test level: [testing.md](testing.md).
