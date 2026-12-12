# trends: the trend model (features, labels, training)

Turns one frozen trend data version (from [`src/collect`](../collect/README.md)) into the training table of the trend model: one row per **name that just surfaced**, its features, and a **lasting vs spike** label (MS3 workstream 2), then trains and evaluates the model on it with Weights & Biases tracking (workstream 3).

Why names and this label: the trend exploration ([experiments/trend_exploration](../../experiments/trend_exploration/README.md), sections 2.4, 2.5 and 5) found that new names (o1, DeepSeek-R1, GRPO, MCP) are caught 0–2 weeks after they appear, that predicting a hit before it appears is not possible, that clustered topics do not predict, and that the MS3 plan's "doubles within 2 weeks" label scores higher on random data than on real data. So the model answers: **a name has just surfaced; will it keep getting attention, or is it a one-off spike?**

## What it does

```
data version (data/trends/<snapshot> or gs://vantagex-ac215-data/trends/frozen/<snapshot>)
  │ 1. load: keep items created in the last 52 complete weeks; apply the collector's clean.v1 rules
  │          if the version was frozen without them (20261102 was)
  │ 2. names: name-like terms per item (GRPO, DeepSeek-R1, Qwen3-8B), spelling variants merged (names.py)
  │ 3. weekly counts: documents per (source, week, name)
  │ 4. candidates: each week, the top-20 bursts per source; a candidate is a name's first entry
  │ 5. features from weeks < t only; label from weeks t+4 .. t+11 only
  v
outputs/trends/<snapshot>/features/      candidates.parquet  weekly_counts.parquet  names.parquet  data_card.json
outputs/trends/<snapshot>/features-null/ the same with document weeks shuffled (null test)
```

| Step | Detail |
|---|---|
| Text searched for names | arXiv: title + abstract. Hacker News: title. GitHub: repo name, description, topics. Hugging Face: model/dataset id, its model family (part before the size, `Qwen3.8-27B-…` → `qwen3.8`) and its `base_model` tags. Bluesky: post text without links and mentions |
| Name-like | has letters and digits (`o1`, `qwen3`), an acronym (`GRPO`), CamelCase (`DeepSeek`) or a hyphenated name with a capital inside a part (`LLM-as-judge`). Not: common acronyms (AI, LLM, API, DNS …), title-cased compounds (`Self-Play`), descriptions (`AI-powered`), units and dates (`4k`, `3x`, `Q3`, `v2`), YC batches (`W26`) |
| Variants merged | lower case; size, format and tier suffixes removed (`-8B`, `-Instruct`, `-GGUF`, `-Pro`, `-Flash`, `-mini`); `llama-3` → `llama3`; `gpt-5-6` → `gpt5.6` |
| Burst score at week t | documents in weeks t-2..t-1 vs the share the name had in t-10..t-3: `z = (obs − exp) / sqrt(max(exp, 1))` |
| Candidate sources | arXiv, Hacker News, GitHub, Hugging Face. **Bluesky is a feature only**: its collection is query-driven and capped at 300 posts per query per day, so its counts do not measure volume |
| Label `y` (lasting) | on the source where the name surfaced at week t, with shares in documents per 1,000 of that source (L = t+4..t+11, B = t-2..t-1, P = t-10..t-3): `y = 1` if L ≥ 0.5·B and L ≥ 2·P and the name still has ≥ 1 document a week. The first month after the burst is skipped so the burst's own tail does not count. Shares, not raw counts, because sources yield more items in some months (GitHub tripled from December to March, Hugging Face jumped in October); with raw counts 89% of January's GitHub candidates were 'lasting' |
| Unlabeled rows | candidates of the last 12 weeks (their future is not known yet) and week "now" (`week_idx = 52`): these are what the model scores |

### Features (`trends.features.FEATURE_COLUMNS`)

| Group | Columns |
|---|---|
| Burst | `z`, `log_obs_recent` (t-2..t-1), `log_obs_base` (t-10..t-3), `share_recent_per_mille`, `share_base_per_mille`, `accel`, `brand_new_here`, `brand_new_anywhere`, `age_weeks` |
| Cross-platform | `n_sources_cross` (sources with the name in t-4..t-1), `n_sources_ever`, `first_seen_here`, `code_not_social` (on GitHub/Hugging Face, not on Bluesky), `log_cross_<source>` for all five sources |
| Where it surfaced | `src_arxiv`, `src_hackernews`, `src_github`, `src_huggingface` |
| The name | `has_digit`, `name_length`, `is_acronym` |

Stars, likes, downloads and points are **not** features: the data version stores them as of the last observation (November 2026), which would leak the future into earlier weeks.

## Run

```bash
dvc pull data/trends-20261102.dvc               # once
make trends-features SNAPSHOT=20261102           # ~4 minutes: features + 5 null versions (features-null0..4)
make trends-train SNAPSHOT=20261102              # ~1 minute: evaluation, gate, final model, W&B run
make test-trends                                 # synthetic tests, incl. "features never read the future"
make trends-categorize SNAPSHOT=20261102        # optional, ~17 min on an M4 Max: name categories from a local LLM
```

W&B: put `WANDB_API_KEY` (and `WANDB_ENTITY` for a team) in your shell or the git-ignored `.env`; without a key the run is recorded offline under `outputs/wandb/` and can be uploaded later with `wandb sync outputs/wandb/wandb/offline-run-*`. `--no-track` turns tracking off. With tracking on, the `wandb` package is required: if it is missing, `train` stops with an error before training (install it with `uv sync --extra track`, which `make trends-train` and the trends image already do), so no model is published without its experiment record. `make trends-train` exits with status 3 when the gate fails, so a pipeline can stop there.

Settings (`trends/config.py`, `trends/train.py: TrainParams`) can be overridden, e.g. `make trends-features SNAPSHOT=20261102 ARGS="--top-k 50"` or `make trends-train SNAPSHOT=20261102 ARGS="--feature-set all"`. Every setting, the data version, the cleaning applied, row counts per filter step and the git commit are written to `data_card.json` and `metrics.json`.

## First run: data version 20261102

| | |
|---|---|
| Weeks | 2025-11-03 .. 2026-10-26 (52) |
| Items kept | arXiv 108,903 · Hacker News 11,665 · GitHub 89,705 · Hugging Face 119,301 · Bluesky 584,172 (of 947,480) |
| Cleaning | clean.v1 applied here: Bluesky 225,776 non-English and 131,415 off-topic posts left out, GitHub 4,908 non-English repos; 12,012 items outside the window (fake Bluesky dates, Hugging Face models created before November 2025) |
| Names | 5,424 with ≥ 10 documents in one candidate source; 4,295 of them appear in 2 or more sources |
| Candidates | 1,479 (arXiv 587, Hugging Face 468, GitHub 406, Hacker News 18), 26–60 a week from 2026-01-12; 1,359 distinct names |
| Labeled | 1,120 (up to 2026-08-10): 163 lasting (14.6%); arXiv 17%, GitHub 21%, Hugging Face 5%, Hacker News 4 of 13. Monthly rate 7–23%, no trend |
| Unlabeled | 359: the last 12 weeks plus week "now", scored by the model |
| Null version | 905 labeled, 9.5% lasting |

**Signal check** (rank AUC of single features on labeled rows, real vs null): sources the name is in during t-4..t-1 0.59 vs 0.49, its GitHub activity 0.62 vs 0.49, its share before the burst 0.63 vs 0.38, burst score 0.38 vs 0.59. Cross-platform spread carries signal that shuffled dates do not have, and the biggest spikes are the least lasting, as in the exploration.

**Label robustness**: with 0.3 or 0.7 instead of 0.5 the positive rate is 19.6% or 9.1%, and 95% of labels stay the same.

**Name quality** (random sample of 80 candidates, judged by hand): about two thirds are names of specific things (Qwen3-VL, HunyuanVideo, TabArena, ComfyUI, KiCad, DeepSeek-V4.1). Noise by source: arXiv about half generic technical acronyms (ELBO, FDR, ANOVA, CUSUM); GitHub a few generic terms (P2P, PPT); Hugging Face mostly real models, but fine-tune variants are not always merged into their family (`Qwen3.8-27B-Uncensored` next to `Qwen3.8`) and some template clones remain (`Annoy-PyEdu-Rs`). A name-category feature from a small local LLM was tried to separate these; it did not improve the model (see [Name categories](#name-categories-from-a-local-llm-ablation-not-used)).

## Model (workstream 3)

`python -m trends train` writes `outputs/trends/<snapshot>/model/`: `model.joblib` (final model + feature list + gate), `metrics.json`, `model_card.md`, `oof_predictions.csv` (test-block predictions of every scorer) and `feature_weights_logreg.csv`; the same go to W&B (config, metrics, tables, model artifact).

| Step | Detail |
|---|---|
| Split | Rolling origin over time, 4-week test blocks. Training rows for a block starting at week T are candidates whose label window ended before T (12-week embargo), so no training label looks into the test period |
| Scorers | logistic regression and gradient boosting (class-balanced) on the chosen feature set; logistic regression on all features (comparison); baselines: burst score, growth rate (recent vs earlier share), cross-platform count, random |
| Metrics | pooled out-of-fold ROC-AUC with bootstrap 95% CI and a permutation p-value (labels shuffled within each test block), PR-AUC, top-5 / top-10 precision per week |
| Null test | the whole evaluation on 5 versions of the data with document weeks shuffled (seeds 0–4) |
| Gate | best model's ROC-AUC ≥ 0.55, p < 0.025 (0.05 / 2 models), and ≥ null mean + 2 null sd. The final model is refit on all labeled candidates |

### Feature set: why not all features

| Features | Real ROC-AUC | Null ROC-AUC (5 seeds) | Gap |
|---|---|---|---|
| all | 0.613 | 0.577 ± 0.074 | +0.04 |
| burst size + name | 0.607 | 0.582 ± 0.068 | +0.03 |
| **cross-platform + name (`cross_name`, default)** | **0.656** | **0.525 ± 0.058** | **+0.13** |

Burst-size features (z, counts and shares before and during the burst, acceleration, age) predict the label as well on date-shuffled data as on real data: they learn regression to the mean, not trends. Cross-platform spread and the kind of name carry the signal that shuffling removes, as in the exploration (section 2.5).

### Result on 20261102

367 test candidates in 3 blocks (weeks from 2026-06-01), 35 lasting (base rate 9.5%).

| Scorer | ROC-AUC [95% CI] | p | PR-AUC | Top-5 precision | Null ROC-AUC |
|---|---|---|---|---|---|
| **logistic regression (`cross_name`)** | **0.656 [0.58–0.73]** | 0.002 | 0.157 | 0.13 | 0.525 ± 0.064 |
| gradient boosting (`cross_name`) | 0.620 [0.53–0.70] | 0.021 | 0.127 | 0.16 | 0.541 ± 0.049 |
| logistic regression (all features) | 0.613 [0.52–0.70] | 0.004 | 0.120 | 0.11 | 0.577 ± 0.083 |
| baseline: cross-platform count | 0.594 [0.49–0.69] | 0.026 | 0.145 | 0.16 | 0.504 ± 0.043 |
| baseline: burst score | 0.387 [0.30–0.47] | 0.988 | 0.075 | 0.02 | 0.483 ± 0.045 |
| baseline: growth rate | 0.351 [0.28–0.43] | 1.000 | 0.070 | 0.04 | 0.533 ± 0.027 |
| random | 0.562 [0.47–0.65] | 0.100 | 0.113 | 0.13 | 0.476 ± 0.072 |

Gate passed: logistic regression, 2.0 null standard deviations above the null mean (just at the threshold). Reading:
- **The naive trend radar is worse than random**: ranking by burst size or growth rate puts spikes first (0.35–0.39). The biggest jumps are the least lasting.
- **The model's signal is real but weak**, in line with the exploration (0.61–0.63): about 1 in 7 of a week's top-5 names lasts, vs 1 in 10 overall. Only 35 lasting test names, so the interval is wide.
- Largest weights: Hugging Face surfacing (−; model releases fade), name length (−), acronym (−; generic acronyms), already on Bluesky (−), surfaced first elsewhere (+, spreading from another platform), has a digit (+).

Top-50 instead of top-20 candidates (1,698 labeled rows) did not help: the null runs rose too (0.69 for all features on one seed). A second null seed alone moved the all-features null AUC from 0.57 to 0.64, which is why the gate uses 5 seeds.

## Scores for the trend API

`python -m trends score` (`make trends-score SNAPSHOT=20261102`) scores the candidates whose label is not known
yet (the last 12 weeks and week "now": 359 detections of 345 names on 20261102, 27 detected this week) with the
saved model and writes `outputs/trends/<snapshot>/trends.json` (schema `trends.v1`), which
[src/trend_api](../trend_api/README.md) serves.

| Part | Content |
|---|---|
| `meta` | as-of week, data / features / model versions, W&B run, gate and evaluation numbers, label definition, how to read the score |
| `items` | one per (name, source, detected week), ranked by `lasting_score`, with burst z, sources in the last 4 weeks and the 3 strongest reasons: each feature's contribution to the logistic-regression log-odds (standardized value × weight), described by the row's own value ("spread here from another source", "name is an acronym") |
| `series` | weekly documents per source for the last 16 weeks (counts only) |

The score ranks names; it is not a calibrated probability (balanced class weights). The command refuses a model
that failed its gate (`--allow-failed-gate` overrides) or was trained on another features version, and exits
with status 4, so a pipeline does not publish untested scores.

### Name categories from a local LLM (ablation, not used)

`python -m trends categorize` (`make trends-categorize`) asks a small local open model what kind of thing each
candidate name is: model, method, dataset/benchmark, tool, organization, hardware, generic term, other.

| Step | Detail |
|---|---|
| LLM | Qwen3-4B-Instruct-2507 (July 2025) through Hugging Face `transformers`, local (Apple GPU / CUDA / CPU). Released before the data window (November 2025), so it cannot know which names later became popular |
| Context | up to 5 of the earliest arXiv / Hacker News / GitHub / Hugging Face items mentioning the name, all from weeks before its first candidate week; no Bluesky text |
| Answer | the probability of each category letter as the first answer token (one forward pass, no sampling: reproducible) |
| Output | `outputs/trends/<snapshot>/categories/categories.parquet` (name, category, probabilities; no text), cached per name; `category_card.json`; `contexts.jsonl.gz` for spot checks |
| Memory | only the last position's logits, batches of 4, PyTorch capped at 40% of memory on Apple GPUs. The first version (all positions, batches of 16) filled a 36 GB Mac |
| Feature set | `cross_name_cat` = `cross_name` + one-hot `cat_*`: `make trends-train SNAPSHOT=20261102 ARGS="--feature-set cross_name_cat --categories outputs/trends/20261102/categories --out outputs/trends/20261102/model-cat"` |

**Categories on 20261102** (2,542 names: the real candidates plus those of the 5 null versions): method 660,
model 560, generic 512, tool 435, dataset 213, other 76, organization 59, hardware 27. On 8 hand-picked names
(ELBO, ANOVA, GRPO, Qwen3-VL, ComfyUI, SWE-bench, H100, Anthropic) all were right; on a random 40 about 3 in 4
were right (wrong: AIME25 as a method, TimesFM as a dataset, GPT-5 as other, NLI as a dataset). The model is
nearly always certain (median top probability 1.0), so the probabilities carry no more than the label.

**Rule fixed before the run**: keep the categories only if the real ROC-AUC rises and the gap over the null
runs does not shrink.

| Features | Real ROC-AUC [95% CI] | Null ROC-AUC (5 seeds) | Gap in null sd | Gate |
|---|---|---|---|---|
| `cross_name` (default) | **0.656** [0.58–0.73] | 0.525 ± 0.064 | 2.0 | passed |
| `cross_name_cat` | 0.624 [0.54–0.71] | 0.540 ± 0.101 | 0.8 | failed |

So the categories are **not used**. Why they do not help: the category mostly repeats the source (389 of 468
Hugging Face candidates are "model", which `src_huggingface` already says), and within a source the lasting
rates of the categories are close (arXiv: generic 14%, method 16%, dataset 17% of 125–172 candidates; the
higher "model" rate on arXiv rests on 26 candidates). Generic terms do not fade more than named methods. Eight
more columns on 1,120 labeled rows mainly let the model fit small groups (the largest new weight is
`cat_hardware`, 10 candidates, none lasting), which raised the null runs. The module stays for later data
versions with more labeled candidates.

## Automatic retraining

`vertex/retrain.py` trains on each new data version without anyone starting it. It lists
`gs://vantagex-ac215-data/trends/frozen/`, takes the newest complete version (its `manifest.json` exists), and submits
the Vertex AI pipeline (`vertex/submit.py`, the same code as `make trends-pipeline`) unless the marker
`trends/retrain/<snapshot>.json` says that version was submitted before. The pipeline publishes `trends.json` only
after `train` passes its gate, so a model that fails leaves the served scores as they were.

```bash
make trends-retrain ARGS=--dry-run                       # which version would be submitted; submits and writes nothing
make trends-retrain                                      # submit it now (needs WANDB_ENTITY and the image of this commit)
make trends-retrain ARGS="--snapshot 20261206 --force"   # run a version again
```

In the cloud this is the Cloud Run Job `trends-retrain`, started every day at 12:17 UTC by Cloud Scheduler (after the
Sunday freeze); deploy script `deploy/trends/deploy-retrain.sh`, **not deployed yet**. Flow, design choices, limits and
the evidence to capture: [docs/ms5/auto_retraining.md](../../docs/ms5/auto_retraining.md).
