# Trend prototype: what our current data can and cannot do

*Prototype run on 2026-10-27, cost $0 (free APIs, local compute).*

**Data:** 14.5k arXiv cs.CL papers (Sep 2024 – Apr 2025), grouped into 50 topics with our MS2 embedding model (Qwen3-Embedding-0.6B), plus weekly GitHub / HF counts.

**Test case:** the "RL for reasoning" wave after DeepSeek-R1 (released 2025-01-20).

| Task | Can we do it now? |
|---|---|
| **A. What is rising right now?** | ⚠️ Describes it, but can't tell what keeps rising |
| **B. Spot a trend early** | ⚠️ Only with GitHub data |
| **C. Predict take-off in advance** | ❌ Not yet |

---

## The trend is real and clustering finds it

![trend](figures/1_trend.png)

Clustering produced a "reasoning / chain-of-thought" topic without any keywords. Its share of new papers rose from ~3% to ~7%, steepest after R1.

## A. What is rising right now? ⚠️ (descriptive only)

![rising now](figures/2_rising_now.png)

- Each week we rank all 50 topics by how unusually many new papers they got (z-score of the last 4 weeks vs the 8 before).
- The reasoning topic is in the **top 5 in 8 of the 14 weeks after R1**.
- **Can:** the ranking faithfully shows which areas grew in recent weeks; after big events the matching topic enters the top 5.
- **Correction (10/29):** the earlier "17–20% of top-5 flags are real rises vs 3.5% random" was an evaluation artifact (the label and the ranking shared weeks). With a future-only label, **whether top-ranked topics keep rising is no better than random**, for all 8 clustering methods tried.
- **Can't:** the rank jumps around week to week, with many one-week spikes such as workshop deadlines.

## B. Spot a trend early? ⚠️ (GitHub only)

![github first](figures/3_github_first.png)

- **Can:** new GitHub repos mentioning GRPO jumped in R1's release week; arXiv papers followed ~5 weeks later. HF Daily Papers is no faster than arXiv.
- **Can't (yet):**
  - We searched for "GRPO" because we already knew it became big. A real detector has to find it without being told the keyword.
  - GitHub search only shows repos as they look today, which may make the signal look earlier than it was.
  - It's one event.
- **Next step (not run yet):** put GitHub repos into the same 50 topics and rank them without keywords, to check whether the reasoning topic surfaces earlier on GitHub than on arXiv.

## C. Predict take-off in advance? ❌

![label problem](figures/4_label_problem.png)

- **Can't:** with the take-off label in our MS3 plan (next 2 weeks ≥ 2× previous 4), a model reaches ROC-AUC 0.75 on real topics. But it reaches **0.92 on random topics** that contain no trends at all. The label rewards a rebound after a quiet month, not a real trend. It also never flags the reasoning topic, which rose over two months.
- **Can (weak hint):** the reasoning topic's growth started picking up in mid-December, about 5 weeks before R1. That is one case, and we have too little history (10 training weeks) to train a reliable model.

## Decisions for the team

1. **Which task for MS3:** A, B, C, or A + a model that decides "will this rise last, or is it a spike?" (which keeps a trained model for Vertex + W&B).
2. **Fix the take-off label**, and check every model against random topics.
3. **Pull 18–24 months of history** (free, < 1 hour).
4. **Add GitHub as a source**, with daily snapshots.

**Try it:** [`interactive/topics_4d.html`](interactive/topics_4d.html). Each bubble is a topic; size = share of papers, colour = growth (red = rising). Drag the time slider.

*Full details and every number: the [exploration README](../README.md), `grpo_backtest/`, and `nowcast_eval.json` / `nowcast_flags_checked.csv` in this folder.*
