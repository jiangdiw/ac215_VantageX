# trends: features and labels for the trend model

Turns one frozen trend data version (from [`src/collect`](../collect/README.md)) into the training table of the trend model: one row per **name that just surfaced**, its features, and a **lasting vs spike** label. MS3 workstream 2. The model itself (workstream 3) reads this table.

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
| Label `y` (lasting) | on the source where the name surfaced at week t, with L = weekly average in t+4..t+11, B = in t-2..t-1, P = in t-10..t-3: `y = 1` if L ≥ 0.5·B and L ≥ 2·P and L ≥ 1. The first month after the burst is skipped so the burst's own tail does not count |
| Unlabeled rows | candidates of the last 12 weeks (their future is not known yet) and week "now" (`week_idx = 52`): these are what the model scores |

### Features (`trends.features.FEATURE_COLUMNS`)

| Group | Columns |
|---|---|
| Burst | `z`, `log_obs_recent` (t-2..t-1), `log_obs_base` (t-10..t-3), `share_recent_per_mille`, `accel`, `brand_new_here`, `brand_new_anywhere`, `age_weeks` |
| Cross-platform | `n_sources_cross` (sources with the name in t-4..t-1), `n_sources_ever`, `first_seen_here`, `code_not_social` (on GitHub/Hugging Face, not on Bluesky), `log_cross_<source>` for all five sources |
| Where it surfaced | `src_arxiv`, `src_hackernews`, `src_github`, `src_huggingface` |
| The name | `has_digit`, `name_length`, `is_acronym` |

Stars, likes, downloads and points are **not** features: the data version stores them as of the last observation (November 2026), which would leak the future into earlier weeks.

## Run

```bash
dvc pull data/trends-20261102.dvc               # once
make trends-features SNAPSHOT=20261102           # ~3 minutes: features + features-null
make test-trends                                 # synthetic tests, incl. "features never read the future"
```

Settings (`trends/config.py`) can be overridden, e.g. `make trends-features SNAPSHOT=20261102 ARGS="--top-k 50"`. Every setting, the data version, the cleaning applied, row counts per filter step and the git commit are written to `data_card.json`.

## First run: data version 20261102

| | |
|---|---|
| Weeks | 2025-11-03 .. 2026-10-26 (52) |
| Cleaning | clean.v1 applied here: Bluesky 225,776 non-English and 131,415 off-topic posts left out, GitHub 4,908 non-English repos |
| Names | 5,424 with ≥ 10 documents in one candidate source |
| Candidates | 1,480 (arXiv 587, GitHub 407, Hugging Face 468, Hacker News 18); first week 2026-01-12 |
| Labeled | 1,120 (up to 2026-08-10), 24% lasting (arXiv 24%, GitHub 40%, Hugging Face 8%) |
| Null version | 1,201 candidates, 26% lasting: the label alone is not a signal, so the model has to beat the null test |

Single features already point the expected way (rank AUC on the labeled rows): cross-platform spread 0.65, GitHub activity 0.68, while the burst score is 0.28, meaning the biggest spikes are the least lasting, as in the exploration.

Known noise: Hugging Face template clones (`MyAwesomeModel-TestRepo`) and long fine-tune names still become candidates, and generic acronyms not on the list remain. A planned name-category feature (model, method, dataset, benchmark, event, company; from a small local LLM) should help.
