# MS3 — Integration and deployment: the trend model on Vertex AI, served on Cloud Run

Part of [VantageX](../../README.md). Commands run from the repo root.

MS3 turns the trend data collected since MS2 into a model and puts it into a running system: training tracked in
Weights & Biases, serverless training and an automated pipeline on Vertex AI, a public API on Cloud Run, and
structured logs in Cloud Logging. Every claim below has a command to reproduce it and a screenshot in
[images/](images/).

| Live | Link |
|---|---|
| Trend API (Cloud Run, public) | https://vantagex-trend-api-977384219102.us-central1.run.app · interactive docs: [/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs) |
| W&B project | https://forge.coreweave.com/wandb/xiaoruoqi01-harvard-university/vantagex-trends |
| Vertex AI pipeline run | [vantagex-trends-20261110031258](https://console.cloud.google.com/vertex-ai/locations/us-central1/pipelines/runs/vantagex-trends-20261110031258?project=vantagex-ac-215) |
| Web app (from MS2) | https://vantagex-web-977384219102.us-central1.run.app |

## What is new since MS2

| Area | MS2 | MS3 |
|---|---|---|
| Data | Bluesky peer-post snapshot for retrieval (DVC) | + trend data from arXiv, Hacker News, GitHub, Hugging Face, Bluesky: 12-month backfill, daily Cloud Run Jobs, weekly frozen versions (`src/collect`; first version `20261102`, 947k items) |
| Model | — (retrieval + knn feature only) | Trend model `lasting.v1`: has a name that just surfaced (GRPO, Qwen3-VL, ComfyUI …) lasting attention or is it a spike? (`src/trends`) |
| Experiment tracking | — | W&B: config, data / code / features versions, metrics, null runs, gate, tables, model artifact |
| Training | laptop | Vertex AI custom job (container, versioned data from GCS, W&B key from Secret Manager) |
| Workflow | `make run` (docker compose) | Vertex AI pipeline: features (+5 null versions) → train → gate → score → publish |
| Serving | ML API on a VM (VPC only) | + public trend API on Cloud Run (`src/trend_api`), reloads new scores without a redeploy |
| Monitoring | container logs on the VM | structured JSON logs in Cloud Logging (one line per request, trace-linked), Error Reporting, Cloud Run metrics, W&B, Vertex AI run pages |
| Tests | ingest / retrieve / API unit tests | + 33 trend-model tests (incl. "features never read the future", gs:// round trips, pipeline compiles) and 17 API tests, all synthetic |

## Architecture (trend path)

```mermaid
flowchart LR
  subgraph SRC["5 platforms"]
    A[arXiv] & H[Hacker News] & G[GitHub] & F[Hugging Face] & B[Bluesky]
  end
  SRC --> C["Cloud Run Jobs: collect<br/>daily + weekly freeze"]
  C --> V[("GCS trends/frozen/VERSION<br/>immutable data version")]
  subgraph VX["Vertex AI pipeline (service account vantagex-trends)"]
    F1["features"] & F2["features-null0..4<br/>(dates shuffled)"] --> T["train<br/>rolling-origin eval + gate"]
    T -->|gate passed| S["score"] --> P["publish"]
  end
  V --> F1 & F2
  T -.->|config, metrics, model| W[(W&B)]
  P --> J[("GCS trends/serving/latest/trends.json")]
  J --> API["Cloud Run: vantagex-trend-api<br/>/health /meta /trends /trends/{name}"]
  API --> L[(Cloud Logging<br/>Error Reporting)]
  U[curl / web app] --> API
```

The model's inputs are weekly counts over a whole data version, so scores are computed in batch once per data
version and the API only reads the published file (see [Design decisions](#design-decisions)).

## 1. The model

Details and all numbers: [src/trends/README.md](../../src/trends/README.md).

- **Task.** Each week, the names that just entered a source's top-20 bursts (arXiv, Hacker News, GitHub, Hugging
  Face) are candidates. Label `y = 1` (lasting) if, 4–11 weeks later, the name still has at least half its burst
  share and twice its earlier share of that source. Bluesky is a feature only (its collection is query-driven).
- **Why this label.** The trend exploration (`experiments/trend_exploration`) showed that hits cannot be predicted
  before they appear, and that the original "doubles within 2 weeks" label scored higher on random data than on
  real data. Telling lasting names from spikes is the question a researcher choosing a topic actually has.
- **No leakage.** Features use weeks before t only (a test checks it); the label uses weeks t+4..t+11; stars,
  likes and downloads are left out because the data stores them as of November 2026. Training rows for a test
  block must have their label window closed before the block starts (12-week embargo).
- **Null test.** The whole pipeline also runs on 5 versions of the data with document weeks shuffled within each
  source. A real signal must beat these, not just 0.5.
- **Gate.** The chosen model must reach ROC-AUC ≥ 0.55, a permutation p < 0.025 (0.05 / 2 models) and beat the
  null mean by ≥ 2 null standard deviations. Otherwise `train` exits with status 3 and the pipeline stops before
  publishing.

**Result on data version 20261102** (367 held-out candidates in 3 blocks from 2026-06-01, 35 lasting):

| Scorer | ROC-AUC [95% CI] | Null ROC-AUC (5 seeds) | Top-5 precision |
|---|---|---|---|
| **Logistic regression, cross-platform + name features (chosen)** | **0.656 [0.58–0.73]**, p = 0.002 | 0.525 ± 0.064 | 0.13 |
| Gradient boosting, same features | 0.620 [0.53–0.70] | 0.541 ± 0.049 | 0.16 |
| Logistic regression, all features | 0.613 [0.52–0.70] | 0.577 ± 0.083 | 0.11 |
| Baseline: number of platforms | 0.594 | 0.504 | 0.16 |
| Baseline: burst size | **0.387** (worse than random) | 0.483 | 0.02 |
| Baseline: growth rate | **0.351** (worse than random) | 0.533 | 0.04 |

Findings worth knowing:
- **The naive trend radar is wrong-way round**: ranking by burst size or growth puts spikes first.
- **Burst-size features learn regression to the mean**: they score as well on date-shuffled data (0.58) as on
  real data, so the model uses cross-platform spread and the kind of name only (`cross_name`).
- **Ablation: name categories from a local LLM** (Qwen3-4B, model / method / dataset / tool / …) lowered the
  score to 0.624 and failed the gate; kept as an optional module, not used.
- The signal is real but weak (top-5 precision 13% vs a 10% base rate); one year of data, wide intervals.

## 2. Experiment tracking (Weights & Biases)

Every `train` run logs to project `xiaoruoqi01-harvard-university/vantagex-trends`: config (data version,
features version, cleaning version, git commit, feature set, all training parameters, label definition), per-block
metrics, real and null ROC-AUC / PR-AUC / top-k precision for every scorer, the gate, out-of-fold predictions and
feature weights as tables, and the model folder as a versioned artifact (`trend-model-<data version>`).

| Run | Where | Features | ROC-AUC | Gate |
|---|---|---|---|---|
| astral-sea-1, fancy-tree-3 | laptop | `cross_name` | 0.656 | passed |
| fanciful-water-1 | laptop | `cross_name_cat` (LLM categories ablation) | 0.624 | failed |
| helpful-plasma-4 | Vertex AI custom job | `cross_name` | 0.656 | passed |
| 8lz74zgs | Vertex AI pipeline | `cross_name` | 0.656 | passed |

Setup: put `WANDB_API_KEY` and `WANDB_ENTITY` in the git-ignored `.env` (`make trends-train` reads it); without a key
runs are recorded offline under `outputs/wandb/` and can be uploaded with `wandb sync`. In the cloud the key comes
from Secret Manager (`vantagex-wandb-api-key`), never from the job spec.

![W&B runs](images/wandb_runs_table.webp)
![W&B run overview (Vertex AI host)](images/wandb_run_overview.webp)
![W&B config and summary](images/wandb_run_config_summary.webp)

## 3. Serverless training on Vertex AI

```bash
make trends-image                                   # Cloud Build -> …/vantagex/trends:<git sha>
make trends-vertex-job SNAPSHOT=20261102            # ARGS=--dry-run prints the job spec
```

| | |
|---|---|
| Job | custom job `trends-train-<snapshot>-<time>`, one replica, **e2-standard-8, no GPU** (logistic regression on ~1k rows trains in seconds; multi-GPU training does not apply) |
| Container | `src/trends/Dockerfile` (+ the collector's cleaning rules), `vertex/run_all.sh`: features for real + 5 null versions in parallel → train → score |
| Data in / out | `gs://vantagex-ac215-data/trends/frozen/<snapshot>` → `gs://vantagex-ac215-data/trends/runs/vertex/<snapshot>-<time>/` (features, model, metrics, model card, trends.json) |
| Identity | service account `vantagex-trends` (objects under `trends/` only, W&B secret, Vertex AI) |
| Reproducibility | image tag = git commit, immutable data version, all parameters in W&B. The cloud run reproduced the laptop result exactly (1,479 candidates, ROC-AUC 0.6555) |
| Run time / cost | 10.5 min, ≈ $0.05 |

![Vertex AI custom jobs](images/vertex_custom_job_list.webp)
![Vertex AI custom job details](images/vertex_custom_job_detail.webp)

## 4. ML workflow: Vertex AI pipeline

```bash
make trends-pipeline SNAPSHOT=20261102              # ARGS=--no-publish keeps the served file; --dry-run prints it
```

Definition: [src/trends/vertex/pipeline.py](../../src/trends/vertex/pipeline.py) (Kubeflow Pipelines v2), submitted by
[vertex/submit.py](../../src/trends/vertex/submit.py).

| Step | What it does |
|---|---|
| `features`, `features-null0..4` | candidates, features and labels of the data version, and 5 null versions; 6 steps in parallel |
| `train` | rolling-origin evaluation, null test, gate, final model, W&B run. **Fails when the gate fails**, so nothing below runs |
| `score` | scores the names of the last 12 weeks → `trends.json`; refuses a model that failed its gate |
| `publish` (inside `condition-1`) | copies `trends.json` to `gs://vantagex-ac215-data/trends/serving/latest/trends.json`, which the API serves |

Each run writes to its own folder `gs://vantagex-ac215-data/trends/runs/pipeline/<snapshot>-<time>/`; Vertex AI's
own run metadata goes to the private bucket `vantagex-ac215-pipelines` (30-day cleanup). The run shown took 25 min,
10/10 steps, ≈ $0.25. A weekly schedule after the Sunday freeze is the next step; it is not enabled yet because the
weekly freeze has produced only one version so far.

![Vertex AI pipeline run](images/vertex_pipeline_run.webp)

## 5. Serverless deployment: Cloud Run

```bash
make trend-api-image                                # Cloud Build -> …/vantagex/trend-api:<git sha>
make trend-api-deploy TAG=<git sha>                 # gcloud run deploy vantagex-trend-api …
```

| | |
|---|---|
| Service | `vantagex-trend-api`, us-central1, public (`--allow-unauthenticated`), read-only GET API |
| Resources | 1 vCPU, 512 MiB, 0–2 instances (scales to zero; free tier) |
| Config | `TRENDS_JSON=gs://vantagex-ac215-data/trends/serving/latest/trends.json`, `GOOGLE_CLOUD_PROJECT` |
| Identity | service account `vantagex-trend-api`: read access to `trends/serving/` only |
| New scores | no redeploy: the API checks the file's generation every 5 minutes and keeps the last good file if a new one is broken |
| Redeploy after code changes | `make trend-api-image && make trend-api-deploy TAG=$(git rev-parse --short HEAD)` |

All resources, accounts and permissions: [docs/infrastructure.md](../infrastructure.md).

## 6. The API

Reference with request and response fields: [src/trend_api/README.md](../../src/trend_api/README.md); OpenAPI:
[/docs](https://vantagex-trend-api-977384219102.us-central1.run.app/docs).

| Endpoint | Returns |
|---|---|
| `GET /health` | status, as-of week, data and model versions; 503 when no scores are loaded |
| `GET /meta` | versions, W&B run, gate and evaluation numbers, label definition, how to read the score |
| `GET /trends?view=lasting\|new\|all&source=&min_score=&limit=&offset=` | ranked names with score, sources in the last 4 weeks and the three strongest reasons |
| `GET /trends/{name}` | one name: every recent detection with reasons, weekly document counts per source (16 weeks) |

```bash
API=https://vantagex-trend-api-977384219102.us-central1.run.app
curl $API/health
curl "$API/trends?limit=3"
curl "$API/trends?view=new&source=github&limit=5"
curl $API/trends/Qwen3.8
```

The API serves names, counts and scores only, never item text.

![curl against the live API](images/api_curl_response.webp)

## 7. Monitoring

| What | Where |
|---|---|
| Every request: method, URL, status, latency, user agent, `endpoint`, `view`, `items_returned`, `total`, `request_id`, trace link | Cloud Logging, JSON lines from the app. [Logs Explorer query](https://console.cloud.google.com/logs/query;query=resource.type%3D%22cloud_run_revision%22%0Aresource.labels.service_name%3D%22vantagex-trend-api%22%0AjsonPayload.event%3D%22request%22?project=vantagex-ac-215), or `gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="vantagex-trend-api" AND jsonPayload.event="request"' --limit 20` |
| Errors: 4xx as WARNING, 5xx as ERROR with traceback | Cloud Logging (filter `severity>=WARNING`), grouped in Error Reporting |
| Which scores are served (file, as-of week, item count) | startup log line (`jsonPayload.event="startup"`), `GET /health`, `GET /meta` |
| Request count, latency percentiles, 5xx rate, instances | Cloud Run → `vantagex-trend-api` → Observability → Metrics |
| Training and pipeline runs | W&B project (metrics, gate, artifacts); Vertex AI console (per-step status and logs) |
| Model quality over time | the gate on every pipeline run; null-test gap and evaluation in `/meta` |

Optional log-based metric for names users look up that were not scored (not created yet):
`gcloud logging metrics create trend_api_names_not_found --log-filter 'resource.type="cloud_run_revision" AND resource.labels.service_name="vantagex-trend-api" AND jsonPayload.event="request" AND jsonPayload.endpoint="trend" AND jsonPayload.found=false'`.

![Cloud Logging: request entries](images/cloud_logging_requests.webp)
![Cloud Run: one structured log entry](images/cloud_run_log_detail.webp)

## 8. Tests

```bash
make test-trends        # 33 tests: names, features never read the future, labels, null test, folds/embargo,
                        # gate on planted signal vs noise, scoring, gs:// round trips (fake client), pipeline compiles
make test-trend-api     # 17 tests: health / 503, views and filters, 404 / 422, reload of a new file,
                        # bad file keeps the last good one, one JSON log line per request, error traceback
```

All tests use synthetic data. The pipeline compile test runs when the `pipeline` dependency group is installed
(`cd src/trends && uv run --group pipeline --group dev pytest`).

## Design decisions

| Decision | Why |
|---|---|
| Batch scoring + API that reads a file | Inputs change once a week; serving a file is sub-millisecond, needs no scikit-learn in the API image, and a new version needs no redeploy |
| Gate in the pipeline | Prevents publishing a model that does not beat shuffled data |
| Logistic regression over gradient boosting | Better on held-out weeks (0.656 vs 0.620, not significantly), stable on 1,120 rows, and its weights explain each score (the `reasons` field) |
| Least-privilege service accounts | `vantagex-trends` touches only `trends/` in the data bucket (the bucket also holds the peer-post DVC store); the API reads only `trends/serving/` |
| gs:// through the Storage API, not the `/gcs/` mount | The mount needs bucket-wide permissions; the first job failed with an I/O error on it |
| Separate bucket for Vertex AI's run metadata | The pipeline service checks bucket-wide read/write on `pipeline_root`; giving that on the data bucket would expose the post data |

## Limitations and next steps

- One data version (`20261102`, 52 weeks, uncleaned at freeze time, cleaned here). The weekly freeze for 20261108
  did not appear; once versions arrive weekly, schedule the pipeline after the Sunday freeze.
- The score ranks names but is not a calibrated probability; 35 lasting names in the test period, so wide intervals.
- About a third of candidates are generic acronyms or model-variant ids (rule-based name extraction).
- Show the trend lists in the web app next to the drafting workspace (MS4).

## Who did what (trend model)

| Part | Commits by |
|---|---|
| Features, label, training and evaluation, scoring, trend API (A–D) | Ruoqi Xiao (RuoqiXiao) |
| Container, Vertex AI custom job and pipeline, Cloud Run deployment, monitoring, MS3 evidence (E–G) | Chiver Wan (Chiver) |

Both worked on the design together; trend data collection (`src/collect`) is by Diwen.
