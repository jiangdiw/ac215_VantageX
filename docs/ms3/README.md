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

## Before building: trend exploration

Full report: [experiments/trend_exploration/README.md](../../experiments/trend_exploration/README.md).

Before the build (2026-10-27 to 10-29, free APIs and local compute, $0), we tested whether the trend design in the
MS3 plan would work. The exploration used different data from the model below: arXiv cs.CL (40,499 papers) and
Hacker News (112,562 stories) from 2023-07 to 2025-06, plus GitHub and Hugging Face Daily Papers samples. Six known
events were fixed in advance as test cases (DPO, Mamba, KAN, o1, MCP, DeepSeek-R1/GRPO); the detectors never saw the
list. Every result was compared with the same method on date-shuffled data (or random vectors), not only with 0.5.

### What was tested

| Question | Method | Result |
|---|---|---|
| Can we predict the next hit **before** it appears? | Signal for the 6 events in the weeks before each | **No.** The relevant names appear fewer than 5 times before every event |
| Does the plan's take-off label work ("next 2 weeks ≥ 2× previous 4")? | Train on it with real topics and with random topics (random vectors) | **No.** ROC-AUC 0.75 on real topics but **0.92 on random topics**: it rewards bouncing back after a quiet month (mean reversion) |
| Can we catch something new **soon after** it appears, with no keywords given? | Each week, rank name-like terms (o1, GRPO, DeepSeek-R1) by burst z-score, keep the top 20 | **Yes, 0–2 weeks.** o1: Hacker News the same week, arXiv 2 weeks later. R1: 1 and 2 weeks. MCP: 16 weeks, when it went viral. Mamba and KAN missed (cs.LG not pulled) |
| Is the weekly top-20 list real signal? | Share of listed terms still rising 8 weeks later, real vs shuffled dates | **Names: yes**, about 2× shuffled (25% vs 14% arXiv, 19% vs 10% HN), but 3 in 4 fade. **All words: no** (35% vs 30%, 21% vs 27%) |
| Will a name that just surfaced **last**? | Logistic regression on each name's first top-20 entry (364 candidates, 206 scored out-of-time), rolling-origin split, label weeks 4–11 | **Weak signal.** ROC-AUC 0.61 [0.50–0.72] vs 0.49 shuffled; the interval touches 0.5. Top 10% of scores: 43% lasting (9/21) vs 19% base rate (40/206). The burst z-score alone: 0.46. arXiv-only features: 0.51 |
| Do topic clusters predict? | 50 topics from Qwen3 embeddings; 8 settings (KMeans 25–200, UMAP + HDBSCAN), 3 seeds each, future-only label | **They describe, not predict.** Coarse topics put the o1 and R1 topics in the top 5 in 75–88% of post-event weeks, but top-ranked topics keep rising no more often than random topics, for every setting |
| Can embeddings beat names? | 6 ways: coarse topics, fine concepts, merging names by context, novelty, local density growth, BERTrend replication | **No, at this data scale.** 3 of 6 failed the null test (fine concepts 0.70 vs 0.76 shuffled, BERTrend 0.61 vs 0.72); new things grow in already crowded regions, so "far from the past" misses them |
| Which platform moves first? | Weekly GRPO / R1 counts on GitHub, arXiv, HF Daily Papers | GitHub leads arXiv by about 5 weeks, but moves with the event, not before it. HF Daily Papers is not faster than arXiv |

Topic clustering: 50 KMeans topics on Qwen3 embeddings. Papers mentioning GRPO / DeepSeek-R1 (red) concentrate in
the reasoning and math topics, so clusters show where an event lands, but a topic as a whole did not predict.

![Topic map of arXiv cs.CL with GRPO / DeepSeek-R1 papers](../../experiments/trend_exploration/topic_trends/report/topic_map.png)

"Will it last" model on the exploration data: logistic regression trends above chance and its own shuffled-date run
(the interval touches 0.5), the burst z-score does not; its top 10% lasted 43% of the time vs 19% for all candidates
(17% for the rest; Fisher p ≈ 0.008).

![Will a newly surfaced name last: ROC-AUC vs shuffled dates and precision of the top scores](../../experiments/trend_exploration/early_hotspots/results_candidates/lasting_model.png)

### Insights and what they changed

| Insight | What MS3 does because of it |
|---|---|
| A hit cannot be predicted before its name exists; the useful question is whether a name that just surfaced will last | The model's task is "lasting vs spike" (`lasting.v1`, §2), not "predict the next hit" |
| The unit that surfaces new things early is a **name**, not a topic cluster | Candidates are names (rule-based extraction, `src/trends/trends/names.py`); clusters are left for display |
| The plan's take-off label scores higher on random data | Replaced by the lasting label (§1.4) |
| The biggest burst is not the most lasting (z-score 0.46 in the exploration) | Burst size and growth kept as baselines only; on the MS3 data they score 0.39 and 0.35, worse than random |
| The signal came from cross-platform spread and title features; arXiv alone fell to random (0.51) | Five platforms collected; the chosen model uses cross-platform and name features (`cross_name`) |
| Evaluation is easy to fool: a label window that overlaps the ranking window gave a 4–8× "lift" even on shuffled dates. Null tests caught **6 false results** (plan label, a looser lasting label, fine concepts, BERTrend, topic-ranking "5× random", all-words burst) | Label window strictly after t, 12-week embargo, every pipeline run trains on 5 date-shuffled versions, and the gate requires beating them by 2 sd |
| Spelling variants split one name (llama3, llama-3, llama3-8b) and were the main source of false flags | Variant merging in the name rules (`Llama-3-8B-Instruct` → `llama3`) |
| Mamba and KAN were missed because only cs.CL was pulled; GitHub history cannot be recovered later (search shows repos as they are now) | arXiv cs.LG and cs.AI added; GitHub collected by a daily job |

## 1. Data preparation

The team's MS3 plan split the work into eight workstreams; data preparation is workstreams 1 (collection from
permitted sources) and 2 (topics, features and labels). The collection system was built first and the model's
training table on top of it.

### 1.1 Collection from five platforms

Details: [src/collect/README.md](../../src/collect/README.md).

| | |
|---|---|
| Sources and scope | **arXiv** (cs.CL, cs.LG, cs.AI: title, abstract, categories), **Hacker News** (stories with ≥ 10 points matching an AI word list), **GitHub** (repos with one of 16 AI topics, ≥ 2 stars, no forks), **Hugging Face** (models, datasets, spaces, Daily Papers, trending), **Bluesky** (public posts for 17 AI search terms, ≤ 300 per term per day) |
| Access | Official public APIs only; rate limits respected (arXiv one request per 3 s, backoff on 429/5xx), contact address in the User-Agent; tokens in Secret Manager |
| Schema | One row per item (`item.v1`): source, kind, id, title, text, url, tags, `created_at`, metrics (stars, likes, downloads, points …), the query that found it, when the collector saw it. No author names, handles or avatars |
| Collection | 12-month backfill (2025-11-01 → 2026-11-01), then Cloud Run Job `collect-daily` (05:17 UTC) re-fetching recent windows; `collect-check` reports stale sources and failed windows |
| Versioning | Cloud Run Job `collect-freeze` (Sundays) merges the raw files into a deduplicated, checksummed, **immutable data version** `gs://…/trends/frozen/<date>/` with a `manifest.json` (counts, coverage, sha256, cleaning settings); a version is pinned in git with DVC (`data/trends-20261102.dvc`) |
| Container and tests | `src/collect/Dockerfile` (`python -m collect`, standard library only), 59 offline tests with a fake HTTP layer (`make test-collect`) |
| First version `20261102` | 1,287,857 items: arXiv 109,168 · Hacker News 11,702 · GitHub 94,891 · Hugging Face 124,616 · Bluesky 947,480 |

### 1.2 Cleaning

Rules `clean.v1` ([src/collect/collect/clean.py](../../src/collect/collect/clean.py)) keep English, on-topic items:
non-English Bluesky posts and GitHub repos are left out, and Bluesky posts found only through an ambiguous term
(Llama, RAG, MCP, Gemini, Claude, GPT) must also contain a context word. `20261102` was frozen before the rules
existed, so the trend model applies the same rules when it reads it (`src/trends/trends/cleaning.py` imports the
collector's code) and records which rules it applied. It also drops items outside the 52-week window (back-dated
Bluesky posts, Hugging Face models created before November 2025).

| Source | Kept for the model | Left out |
|---|---|---|
| arXiv | 108,903 | 265 outside the window |
| Hacker News | 11,665 | 37 outside the window |
| GitHub | 89,705 | 4,908 non-English, 278 outside the window |
| Hugging Face | 119,301 | 5,315 outside the window |
| Bluesky | 584,172 | 225,776 non-English, 131,415 off-topic, 6,117 outside the window |

### 1.3 From items to a training table

Code and settings: [src/trends](../../src/trends/README.md) (`python -m trends features`, `make trends-features`).

1. **Names.** Name-like terms are extracted per item (arXiv title + abstract, HN title, GitHub repo name +
   description + topics, Hugging Face model id + model family + base-model tags, Bluesky text): terms with letters
   and digits (`o1`, `Qwen3`), acronyms (`GRPO`), CamelCase (`DeepSeek`). Common acronyms, units, dates and YC batches
   are dropped; spelling variants are merged (`Llama-3-8B-Instruct` → `llama3`, `GPT-5-6` → `gpt5.6`).
2. **Weekly counts.** Documents per (source, week, name) over 52 complete weeks; 5,424 names with ≥ 10 documents
   in one source.
3. **Candidates.** Each week, the names entering a source's top-20 bursts (recent 2 weeks vs their share in the
   8 weeks before). Candidate sources: arXiv, Hacker News, GitHub, Hugging Face. 1,479 candidates (1,359 names).
4. **Features** from weeks before t only: cross-platform spread (sources mentioning the name in the last 4 weeks,
   first seen here or elsewhere, mentions per source), where it surfaced, and the name itself (digit, length,
   acronym); burst-size features are computed too but not used by the final model (see §2).
5. **Label** from weeks t+4..t+11 only, in shares per 1,000 documents of the source (raw counts followed changes in
   collection volume: GitHub tripled from December to March). 1,120 labeled candidates, 14.6% lasting; the last 12
   weeks are unlabeled and are what the model scores.
6. **Checks and data card.** Tests check that features never read the future, that a growing source does not make
   names "lasting", and that the null version keeps weekly totals. Each build writes `data_card.json` (data version,
   cleaning applied, rows per filter step, candidates, label rate, git commit) next to the tables. A hand check of
   80 random candidates found about two thirds are names of specific things.

### 1.4 Plan vs what was built

| Plan (MS3 plan) | Built | Why |
|---|---|---|
| Topics = clusters of item embeddings (Qwen + Chroma) | Topics = **names** (models, methods, tools) | The trend exploration found new names are caught 0–2 weeks after they appear, while cluster-level topics did not predict |
| Label "take off": volume in the next 14 days ≥ 2× the previous 4 weeks | Label "**lasting**": share 4–11 weeks later ≥ half the burst share and ≥ 2× the earlier share | The take-off label scored higher on date-shuffled data than on real data; predicting a hit before it appears was not possible |
| Sources: arXiv, Hugging Face, GitHub first, HN second, Bluesky not needed | All five collected; Bluesky used as a **feature only** | Bluesky shows whether a name has reached social media, but its collection is capped per query, so its counts are not volumes |
| Growth features + growth-rate baseline | Growth / burst baselines kept; the model uses cross-platform and name features | Burst features predict shuffled data as well as real data (§2) |
| Evaluation: time split, precision, days early | Rolling-origin split with embargo, ROC-AUC with CI and permutation p, null test, top-k precision | Lead time does not apply to the lasting question; the null test guards against artefacts |
| Pipeline registers the model | Model saved with each run in GCS and as a versioned W&B artifact; scores published for the API | The API serves batch scores, so a Vertex AI endpoint is not needed |

## 2. The model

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

## 3. Experiment tracking (Weights & Biases)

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

## 4. Serverless training on Vertex AI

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

The runs shown used images `trends:0838a2f` and `trend-api:d053fed`, tagged before the commit authors' emails were
corrected. The same code is commit `fcfd437` (trends) and `4c4bf20` (trend API): identical file trees, only the
commit metadata changed.

![Vertex AI custom jobs](images/vertex_custom_job_list.webp)
![Vertex AI custom job details](images/vertex_custom_job_detail.webp)

## 5. ML workflow: Vertex AI pipeline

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

## 6. Serverless deployment: Cloud Run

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

## 7. The API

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

## 8. Monitoring

| What | Where |
|---|---|
| Every request: method, URL, status, latency, user agent, `endpoint`, `view`, `items_returned`, `total`, `request_id`, trace link | Cloud Logging, JSON lines from the app. [Logs Explorer query](https://console.cloud.google.com/logs/query;query=resource.type%3D%22cloud_run_revision%22%0Aresource.labels.service_name%3D%22vantagex-trend-api%22%0AjsonPayload.event%3D%22request%22?project=vantagex-ac-215), or `gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="vantagex-trend-api" AND jsonPayload.event="request"' --limit 20`. Screenshots: [request logs](images/monitoring/trend_api/request_logs.webp), [one log entry](images/monitoring/trend_api/log_detail.webp), [requests in the Cloud Run console](images/monitoring/trend_api/request_list.webp) |
| Errors: 4xx as WARNING, 5xx as ERROR with traceback | Cloud Logging (filter `severity>=WARNING`), grouped in Error Reporting. Screenshot: [a 404 for an unknown name](images/monitoring/trend_api/not_found_404.webp) |
| Which scores are served (file, as-of week, item count) | startup log line (`jsonPayload.event="startup"`), `GET /health`, `GET /meta`. Live: [/health](https://vantagex-trend-api-977384219102.us-central1.run.app/health), [/meta](https://vantagex-trend-api-977384219102.us-central1.run.app/meta) |
| Request count, latency percentiles, 5xx rate, instances | Cloud Run → `vantagex-trend-api` → Observability → Metrics. Screenshot: [metrics](images/monitoring/trend_api/metrics.webp) |
| Data collection jobs (`collect-daily`, `collect-freeze`, `collect-backfill`): status of each execution; per source window `chunk done` with items; `retrying request` as WARNING, failed chunks as ERROR; a `run finished` summary (`done`, `skipped`, `failed`, `items`), ERROR when a chunk failed | Cloud Run → Jobs → job → History / Observability → Logs, or `gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="collect-daily"' --limit 20`. Screenshots: `collect-daily` [executions](images/monitoring/collect_daily/history.webp), [logs](images/monitoring/collect_daily/logs.webp), [run summary](images/monitoring/collect_daily/log_detail.webp); `collect-backfill` [executions](images/monitoring/collect_backfill/history.webp), [logs](images/monitoring/collect_backfill/logs.webp) |
| Data health: `collect-check` (daily 11:23 UTC) checks freshness per source, errors in the newest run, age of the newest frozen version and missing backfill windows; the execution fails when a check fails | Cloud Run → Jobs → `collect-check` → History (failed checks show red), or `gcloud run jobs executions list --job collect-check --region us-central1`. Screenshots: [executions](images/monitoring/collect_check/history.webp), [report](images/monitoring/collect_check/logs.webp) |
| Training and pipeline runs | W&B project (metrics, gate, artifacts); Vertex AI console → Pipelines → run → step → Logs (per-step status and logs). Screenshot: [train step logs](images/monitoring/vertex/train_step_logs.webp) |
| Model quality over time | the gate on every pipeline run; null-test gap and evaluation in `/meta`. Live: [/meta](https://vantagex-trend-api-977384219102.us-central1.run.app/meta); runs over time: [W&B runs table](images/wandb_runs_table.webp) |

Not done from the plan: an alert and a dashboard. Optional log-based metric for names users look up that were not scored (not created yet):
`gcloud logging metrics create trend_api_names_not_found --log-filter 'resource.type="cloud_run_revision" AND resource.labels.service_name="vantagex-trend-api" AND jsonPayload.event="request" AND jsonPayload.endpoint="trend" AND jsonPayload.found=false'`.

## 9. Tests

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
