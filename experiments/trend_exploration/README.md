# Trend detection exploration: what works, what doesn't, how reliable

*Yixuan Li · 2026-10-27 to 10-29 · free data and local compute only, $0 cost*

MS3 exploration for the trend direction, kept here as a reference for the data collection and modeling work (WS1 and later).
`team_showcase/SHOWCASE.md` is a short version for the team.

No raw data, embeddings or crawled text are committed (see [Reproducing](#9-reproducing)). Result files contain only counts, extracted terms, scores and figures.

---

## 0. One-page summary

**Question**: can we automatically find AI trends from public data (arXiv, Hugging Face, GitHub, Hacker News), and how early?

| Goal | Result | Reliability |
|---|---|---|
| **A. What is rising now** | ⚠️ **Descriptive only.** A z-score ranking faithfully shows which topics grew in recent weeks, and topics tied to big events reach the top 5. Whether a top-ranked topic **keeps rising afterwards is no better than random** (same for all 8 clustering methods). | Medium to high: tested with a future-only label and a shuffled-date null (2.7). **An earlier "about 5× random" claim was an evaluation artifact and has been corrected.** |
| **B. Catch something new soon after it appears** | ✅ **Works.** With no keywords given, o1 and DeepSeek-R1 are flagged 0–2 weeks after they appear. | Medium: the mechanism is clear, but only 2 events succeeded and 3 were missed. |
| **B'. Will a newly surfaced name keep rising?** | ⚠️ **Weak signal.** Of the model's top 10% candidates, 43% kept rising vs an 18% base rate; passes the null test. | Low to medium: wide interval (ROC-AUC 0.61, 95% CI 0.50–0.72). |
| **C. Predict the next hot topic before it appears** | ❌ **Not possible.** Before an event, the relevant signal is essentially zero. | High: theory and data agree. |

**Key findings**
1. The best unit for early detection is a **new name** (o1, GRPO, MCP), not a clustered topic.
2. **Cross-platform signal** (does the name also appear on another platform) is the only consistently useful predictive feature. arXiv alone falls back to random.
3. **GitHub leads papers by about 5 weeks**, but it moves at the same time as the event itself, not before.
4. **The take-off label in the MS3 plan ("doubles within 2 weeks") is flawed**: a model scores higher on fully random data than on real data.
5. We tried 6 ways of using embeddings; **none beat new-name detection at our data scale**, and 3 failed the null test.
6. **The choice of clustering (KMeans 25–200, UMAP + HDBSCAN) does not affect prediction**: all are at random level. It only affects description: coarse topics concentrate big events, fine topics split them.
7. **Evaluation is easy to get wrong**: when the label window overlaps the ranking window, shuffled dates still give a 4–8× "lift". Every result should be compared with the shuffled-date result, not with a random pick.

**Suggested MS3 framing**: an "early trend radar". New-name detection raises the first alarm; a trained model scores "will it last or is it a spike" (satisfies the Vertex training and W&B logging requirements); embeddings place items under topics for display and explanation.

---

## 1. Data

All from official free APIs, public metadata only; no paper full text or code downloaded. Terms checked per platform (section 7).

| Data | Range | Size | Use |
|---|---|---|---|
| arXiv cs.CL metadata (title, abstract, categories, dates) | 2023-07 to 2025-06 | 40,499 papers | main data |
| Qwen3-Embedding-0.6B vectors of the above | same | 40,499 × 1024 | topics, concepts, density |
| all-mpnet-base-v2 vectors of the above | same | 40,499 × 768 | BERTrend replication |
| Hacker News story titles (score ≥ 10) | 2023-07 to 2025-06 | 112,562 (AI subset used for detection) | cross-platform, "public discussion" reference |
| HF Daily Papers | 2024-12 to 2025-04 | 151 days | timing vs arXiv |
| GitHub new-repo counts (by keyword, weekly) | 2024-12 to 2025-04 | 22 weeks | timing vs arXiv |
| Sample of new AI GitHub repos | 2024-09-02 to 09-08 | 2,752 repos | repo metadata coverage |
| arXiv cs.LG | stopped after 16 weeks (rate limit) | — | not used |

**Test events**: 6 known take-off events were fixed before looking at any result (DPO, Mamba, KAN, o1, MCP, DeepSeek-R1/GRPO; `early_hotspots/events.json`). They are used only for checking; the detectors never see the list.

---

## 2. Experiments and results

### 2.1 Single-keyword backtest: GRPO (`grpo_backtest/`)

**Method**: weekly counts of GRPO, R1 and "reasoning + RL" mentions; which of arXiv, HF Daily Papers and new GitHub repos rises first.

![github vs arxiv](team_showcase/figures/3_github_first.png)

| Concept | GitHub | arXiv | HF Daily Papers |
|---|---|---|---|
| GRPO | **2025-01-20** (R1 release week) | 02-24 | 03-03 |
| DeepSeek-R1 | **release week** | 01-20 | 01-27 |

- ✅ **GitHub leads papers by about 5 weeks**: new GRPO repos went from 9–18 per week in December to 43 → 59 → 96 → 110 after R1.
- ❌ **HF Daily Papers is not faster than arXiv**: it curates arXiv papers and inherits the same lag.
- ❌ **arXiv lags the event by about 6 weeks**: GRPO was proposed in Feb 2024, then had 0–2 papers per week for a year until R1.
- ⚠️ **Limits**: the keyword was chosen in hindsight; GitHub search only sees repos as they are **now**, which can make the signal look earlier; one event only.

### 2.2 Topic clustering and "what is rising now" (`topic_trends/`)

**Method**: cluster 14.5k cs.CL papers into 50 topics with Qwen vectors (fit only on papers before Feb 2025, to avoid looking ahead), then rank topics weekly by z-score.

![trend](team_showcase/figures/1_trend.png)

- ✅ **Clusters are readable**: all 50 topics have a clear meaning. 38% of GRPO/R1 papers fall in the "reasoning / chain-of-thought" topic, whose share grew from about 3% to about 7%.
- ⚠️ **The ranking describes the present but does not predict**: the reasoning topic was in the top 5 for 8 of the 14 weeks after R1. An earlier evaluation reported "17–20% of top-5 flags confirmed rising vs 3.5% random", **but its label window (t−4 to t+3 weeks) overlapped the ranking window (t−4 to t−1), which inflated the result**. With a future-only label there is no difference from random (2.7).
- ⚠️ **Window size**: 1-week windows are too noisy (7–15% precision); "2 weeks vs 8" and "4 weeks vs 8" cannot be told apart on current data. The first reacts sooner, the second is steadier.

![rising now](team_showcase/figures/2_rising_now.png)

### 2.3 Predicting topic take-off in advance (`topic_trends/`)

**Method**: train on the MS3 plan's label ("next 2 weeks ≥ 2× previous 4 weeks") with a **null test**: replace vectors with random numbers so topics are random groups that cannot have any trend.

| Label | Positives | Real ROC-AUC | Random-topic ROC-AUC |
|---|---|---|---|
| Plan label (2-week doubling) | 28 | 0.75 | **0.92** |
| Robust version | 9 | 0.59 | — |
| Sustained version (6 weeks ≥ 1.5× previous 12) | 34 | feature AUC ≈ 0.56 | — |

![label problem](team_showcase/figures/4_label_problem.png)

- ❌ **The plan label scores higher on random data**: it rewards "bounce back after a quiet month" (mean reversion), not trends. It also never labels the reasoning topic, which rose slowly over two months.
- ⚠️ **The sustained label points the right way**: the reasoning topic's growth turned up about 5 weeks before R1, but that is one case, and 10 training weeks are not enough for a reliable model.

### 2.4 Keyword-free new-name detection (`early_hotspots/`)

**Method**: each week, extract "name-like" terms from all text (contains digits, all-caps acronyms, hyphenated proper names), compute a z-score per name, keep the top 20. **No keywords are needed in advance.**

z-score: documents containing the name in the last 2 weeks vs the number expected from its share in the previous 8 weeks, `(obs − exp) / sqrt(max(exp, 1))`. Example: two weeks after R1, `deepseek-r1` had 7 documents vs 0.77 expected, z = 6.2 (top 20); `gpt-4o` had 40 vs 32, z = 1.4 (not ranked).

![event timing](early_hotspots/results_names/event_timing.png)

| Event | HN | arXiv |
|---|---|---|
| o1 | **same week** | 2 weeks later |
| DeepSeek-R1 | **1 week later** | 2 weeks later |
| MCP | 16 weeks later (exactly when it went viral) | missed |
| Mamba, KAN | missed | missed |

Share of weekly top-20 terms that keep rising over the next 8 weeks (compare with shuffled dates, not with random terms):

| | arXiv real | arXiv shuffled | HN real | HN shuffled |
|---|---|---|---|---|
| Name-like terms only | **25%** | 14% | **19%** | 10% |
| All terms | 35% | 30% | 21% | 27% |

- Names mode is about 1.8× its shuffled version: **a real signal**.
- All-terms mode is about the same as shuffled; its high-looking share is mostly statistical mean reversion, **not signal**.
- ✅ **New things are caught as soon as they appear**; 2 weeks is the speed limit of a 2-week window.
- ❌ **Nothing is visible before an event**: relevant names appear fewer than 5 times before every event.
- ❌ **Mamba and KAN were missed**: they were mostly in cs.LG, and we only have cs.CL.
- ⚠️ **Spelling variants of the same thing are split** (llama3, llama-3, llama3-8b), a major source of errors.

### 2.5 Will a newly surfaced name keep rising? (`early_hotspots/`)

**Method**: a candidate is a name's first entry into the top 20; 364 candidates. Label: in weeks 4–11 after surfacing it keeps at least half of its surfacing level and is at least 2× its pre-surfacing level. Rolling-origin validation (each quarter trains only on earlier data) and a shuffled-date null.

| | ROC-AUC [95% CI] | Shuffled dates |
|---|---|---|
| Random | 0.45 | 0.44 |
| Detector's own z-score | 0.46 | 0.40 |
| Logistic regression | **0.61 [0.50–0.72]** | 0.49 |
| Logistic regression (top 50, 383 candidates) | **0.63 [0.52–0.74]** | 0.47 |

| Model rank | Share that kept rising |
|---|---|
| Top 10% (21) | **43%** |
| Top 20% | 31% |
| Base rate | 18% |

- ✅ **Passes the null test**: 0.61–0.63 real vs about 0.5 shuffled.
- ✅ **The biggest spike is not the most lasting**: burst strength alone is at random level.
- ⚠️ **The signal comes from cross-platform and title features**: arXiv-only drops to 0.51.
- ⚠️ The first, looser label ("interest did not fade") **failed the null**: common words naturally keep appearing. Only the stricter label passed.
- Of the model's top 12, hits include deepseek, r1, deepseek-r1, dpo, math500; misses are mostly spelling variants of one model (llama3, qwen2.5) or shared-task names (wmt24), which merging and filtering could fix.

### 2.6 Six ways to use embeddings (`early_hotspots/`)

| Approach | Idea | Result |
|---|---|---|
| 50 coarse topics | cluster first, then count | ✅ good for "what is rising now" (2.2), but new things drown in big topics |
| 300 fine concepts | finer cells | ❌ 0.70, but **0.76 shuffled**; fails the null: cells too small, the label measures noise |
| Merge synonym names by context vectors | handle spelling variants | ❌ 0.48, random. Too little context when a name first appears; only 13 merges |
| Novelty (far from the past = new) | no clustering | ❌ event papers are **less novel** (15–26th percentile); the most novel are odd one-offs (beer classification, cricket analysis) |
| Local density growth (neighbourhood suddenly crowded) | no clustering | ⚠️ right direction: R1 papers go from the 24th percentile before the event to the 81–84th after, but it **takes weeks to become clear**, slower than names |
| BERTrend replication (online clustering + popularity decay) | published method | ❌ big topics stay on the list before and after events, no timing; model 0.61, **0.72 shuffled**; fails the null |

**Why embeddings lose to names for early detection**
- Hot new things grow in **already crowded regions** (GRPO is close to many past reasoning papers), so "far from the past" misses them and "a few more papers in a cell" is invisible.
- A name is a label the new thing carries itself; going from "almost never" to "suddenly present" is a very sharp change.
- Embeddings are still useful: they **show the big picture** (2.2), **confirm after a few weeks that a region is heating up** (density growth), attach new names to topics for explanation, and could retrieve related papers that don't use the name (untested, section 6).

### 2.7 Clustering comparison (`topic_trends/cluster_compare.py`)

**Question**: the 50 topics were an arbitrary choice. Would another K, or UMAP + HDBSCAN (no fixed number of clusters), do better?

**Method**: on 24 months of cs.CL, fit only on papers before 2024-07 and assign later papers to the nearest centroid. 8 settings: KMeans K = 25, 50, 100, 200; UMAP (5 dims) + HDBSCAN with min cluster size 15, 30, 60, 120. 3 seeds each plus a shuffled-date null. 49 evaluation weeks, **future-only** label: share in the 8 weeks after ranking ≥ 1.5× the previous 12 weeks.

| Method | Topics | Papers per topic per week (median) | Noise | Top-5 hit rate / random (3 seeds) | Shuffled | o1 topic in top 5 (8 weeks before / after) | R1 topic in top 5 (before / after) |
|---|---|---|---|---|---|---|---|
| KMeans 25 | 25 | 13.7 | 0% | 1.1 ± 0.4× | — | 12% / **88%** | 25% / **75%** |
| KMeans 50 | 50 | 6.8 | 0% | 0.9 ± 0.4× | 0× | 0% / 38% | 25% / 50% |
| KMeans 100 | 100 | 3.4 | 0% | 0.8 ± 0.9× | 0.2× | 0% / 62% | 0% / 0% |
| KMeans 200 | 200 | 1.6 | 0% | 0.9 ± 0.1× | 0.9× | 0% / 12% | 12% / 0% |
| HDBSCAN 15 | 272 | 0.9 | 27% | 0.3 ± 0.2× | 0× | 0% / 12% | 0% / 0% |
| HDBSCAN 30 | 138 | 2.0 | 24% | 0.5 ± 0.4× | 0× | 0% / 38% | 12% / 12% |
| HDBSCAN 60 | 73 | 4.0 | 19% | 0.8 ± 0.1× | 1.5× | 0% / **75%** | 25% / 38% |
| HDBSCAN 120 | 44 | 6.8 | 24% | 0.9 ± 0.4× | 1.5× | 0% / **75%** | 25% / 50% |

**Conclusions**
1. **No clustering predicts that top-ranked topics keep rising**: hit rates are at random level (about 1×).
2. **Clustering only affects description**: coarse topics (KMeans 25, HDBSCAN 60/120) concentrate o1 and R1 papers and reach the top 5 in 75–88% of post-event weeks; fine ones (KMeans 200, HDBSCAN 15) split the event until it is invisible.
3. **HDBSCAN topics are more stable** (ARI across seeds 0.72–0.88 vs KMeans 0.50–0.66), but 19–27% of papers are labeled noise (here force-assigned to the nearest topic).
4. **"No fixed number" does not really hold**: HDBSCAN's min cluster size sets topic granularity just like K, giving 44 to 272 topics.
5. **Evaluation lesson**: the original label overlapped the ranking window and still showed a 4–8× "lift" with shuffled dates. The same bias affected the earlier result in 2.2, now corrected.

**For MS3**: use topic clustering for display ("which broad areas are heating up"), about 40–70 coarse topics, KMeans or HDBSCAN; don't use it as a predictor.

### 2.8 Related work

- **Term burst detection is the classic baseline** (Kleinberg 2002), still used in scientometrics. Our z-score is a simplified version of the same idea.
- **BERTrend (2024, arXiv:2411.05930)** is the closest embedding method, but the paper has **only qualitative evaluation**. Our replication is a quantitative check; on our data it did not beat name detection.
- **"Far from the past = new"** (first story detection, Petrović 2010) suits news events; our results suggest it does not suit papers.
- **Large-scale prediction work** (Krenn et al. 2023, Nature Machine Intelligence) found hand-designed network features beat end-to-end learning, and its "concepts" are themselves terms extracted from text.
- The literature agrees on **combining several signals**, consistent with cross-platform features being the most useful here.

---

## 3. Summary table

| ✅ Works | ⚠️ Partly works | ❌ Does not work |
|---|---|---|
| New-name burst detection (0–2 weeks after appearance) | "Will it keep rising" model (AUC 0.61–0.63) | Predicting the next hot topic in advance |
| Topic clustering for the big picture | Local density growth (right direction, slow) | The plan's "2-week doubling" label |
| Topic ranking to describe which areas grew recently | GitHub as an early signal (fast, but backtest bias) | 300 fine concepts |
| Cross-platform features | 2v8 vs 4v8 windows (indistinguishable; also affected by overlapping labels) | Merging names by context vectors |
| Null tests (caught 6 false results) | | Novelty detection |
| | | BERTrend default settings |
| | | Topic ranking to predict continued rise (any clustering) |
| | | All-terms burst ranking (same as shuffled) |
| | | HF Daily Papers as an early signal |

---

## 4. Reliability

### 4.1 What was done carefully
- **No looking ahead**: features use only data before t; clustering is fit on the training period; evaluation uses rolling time splits, never random shuffles.
- **Null tests**: every new label or unit was checked against shuffled dates or random vectors. They **caught 6 good-looking false results** (plan label 0.75, loose label, fine concepts 0.70, BERTrend 0.61, the topic ranking's "5× random", the all-terms burst 35%).
- **Event list fixed in advance**: events were not chosen after seeing results.
- **Honest reporting**: negative results and failed methods are kept.

### 4.2 Main uncertainties
1. **Small sample**: "will it keep rising" has about 200 out-of-time candidates and 40 positives; the CI 0.50–0.72 touches random.
2. **Few successes**: early detection worked on only o1 and R1, both launch-style events.
3. **Incomplete coverage**: cs.CL only (no cs.LG), HN titles only, GitHub only keyword counts and a one-week sample.
4. **Many variants tried**: picking the best of many labels, units and parameters risks overfitting; null tests reduce but don't remove this.
5. **Labels are hand-defined**: thresholds for "keeps rising" (weeks 4–11, 50%, 2×) have no external standard.
6. **GitHub backtest bias**: search sees repos as they are now; deleted repos are invisible.
7. **Little tuning**: K, windows and thresholds were mostly tried at one or two values.

### 4.3 Confidence per claim
| Claim | Confidence | Why |
|---|---|---|
| Prediction before an event is not possible | **High** | theory (the name doesn't exist yet) and data (< 5 mentions before events) agree |
| The plan label is flawed | **High** | directly refuted by the null test; mechanism (mean reversion) is clear |
| New names are caught 0–2 weeks after appearance | **Medium** | clear mechanism, only 2 successful events |
| GitHub leads papers by about 5 weeks | **Medium** | sharp jump and matching timing, but backtest bias and one event |
| Topic ranking does not predict continued rise | **Medium to high** | 8 clusterings × 3 seeds at random level, with shuffled-date null |
| "Will it keep rising" has a weak signal | **Low to medium** | passes the null, but the CI lower bound touches random |
| Cross-platform features matter most | **Low to medium** | removing them drops to random; small sample |
| Embedding methods lose to names | **Medium, at this data scale only** | consistent across 6 methods; the BERTrend paper used about 9× our data |

---

## 5. Recommendations for MS3

**Framing**: an early trend radar. Don't promise "predict the next hit"; promise "find it soon after signs appear, and judge whether it will last".

1. **Detection** (no training): weekly list of newly surfacing names and warming topics.
2. **Model** (trained on Vertex, logged to W&B): score each candidate for "lasting vs spike". Main features: cross-platform spread.
3. **Display**: embeddings attach names to topics; the frontend shows "new trends worth watching this week" with a confidence.
4. **Evaluation**: time-based splits; precision@k; lead time; **a null test for every model**.

**For data collection (WS1)**
- **Pull 18–24 months of history** and add **cs.LG** (Mamba and KAN live there); all free.
- **GitHub is the fastest source and must be snapshotted daily**: the search API only shows repos as they are now, so history can't be recovered later. Read dependency files and imports per repo (83% of repos have a README, 80% have code files) to spot "a new library suddenly adopted by many". One token only; repo-level data only.
- **HN is useful**: it marks when the tech community starts discussing something, and feeds the cross-platform features.
- **HF Daily Papers is low priority**: it is not faster than arXiv.
- **Merge spelling variants**: simple rules first (case, hyphens, size suffixes), then co-occurrence and context.

**Labels**: drop "2-week doubling"; use something like "stays up after surfacing and is clearly above the pre-surfacing level".

---

## 6. Not done yet, worth doing

| Direction | Expected value | Cost |
|---|---|---|
| GitHub daily snapshots + dependency / import burst detection | High: the most likely truly leading signal | free, needs WS1 |
| Merge name spellings (rules + co-occurrence) | Medium: fewer false flags | free, local |
| Use each new name as a query, retrieve related papers by embedding and count them together (RAG-style) | Medium: fixes split signals | free, local |
| Add cs.LG and longer history | Medium: more samples and events | free, mind arXiv rate limits |
| Replace the simple z-score with Kleinberg's algorithm | Low to medium: better grounded | free |
| Unbiased GitHub backtest with GH Archive | Medium | **BigQuery is billable**, needs approval first |

---

## 7. Compliance and cost

- **arXiv**: metadata is CC0; 1 request per 3 seconds. The cs.LG pull still hit 429 rate limits and was stopped, not retried.
- **Hugging Face**: public API, allowed by `robots.txt`, metadata only.
- **GitHub**: terms allow research use of public, non-personal information; one token only, no token pooling; repo-level data only.
- **Hacker News**: official public Algolia API.
- **Cost**: $0. No BigQuery or paid APIs. All raw data stayed local; nothing was uploaded to GCS or committed.

---

## 8. Folder index

| Folder | Contents |
|---|---|
| `grpo_backtest/` | GRPO keyword backtest: weekly arXiv, HF and GitHub counts and comparison plots |
| `topic_trends/` | Qwen embeddings, 50-topic clustering, topic ranking, labels and models, window test, clustering comparison |
| `early_hotspots/` | New-name burst detection, HN, "will it keep rising" model, 6 embedding approaches, BERTrend replication |
| `team_showcase/` | Short summary for the team, 4 figures, interactive topic bubble chart (`interactive/topics_4d.html`) |

## 9. Reproducing

Raw pulls (`*/data/`, `grpo_backtest/hf_raw/`), embeddings (`*.npy`), parquet tables, cluster assignments (`*.npz`), logs and the 11 MB `papers_3d.html` are not committed. Re-create them with the pull scripts, which only call free public APIs:

```bash
cd experiments/trend_exploration/topic_trends
uv sync                                  # Python env shared by all four folders
uv run python pull_arxiv_24m.py          # arXiv cs.CL metadata (rate-limited, ~1 request / 3 s)
uv run python parse_arxiv.py
uv run python ../early_hotspots/pull_hn.py
uv run python ../early_hotspots/embed_24m.py   # Qwen3-Embedding-0.6B, local (MPS/CPU)
```

Scripts resolve paths relative to their own folder, and the four folders must stay siblings. GitHub scripts use the `gh` CLI with your own login.
These are exploration scripts, not production code: no tests, minimal error handling.
