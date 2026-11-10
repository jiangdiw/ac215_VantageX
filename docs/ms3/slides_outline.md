# MS3 presentation outline (15 minutes + Q&A)

Slides for the TF meeting: what we built, why, what's next. Times are targets; figures and screenshots come from
[README.md](README.md) and [images/](images/). Every member should be able to present any slide.

| # | Slide | Content | Visual | Time |
|---|---|---|---|---|
| 1 | VantageX in one line | Helps AI researchers write posts that land: trend radar + peer-post evidence + grounded drafts. MS3 = make the trend side real and running | product screenshot (web app) | 0:45 |
| 2 | What MS3 asked, what we built | Table: W&B ✓, Vertex AI training ✓, Vertex AI pipeline ✓, Cloud Run API ✓, Cloud Logging ✓, tests ✓; links to the live API and W&B | checklist | 0:45 |
| 3 | Data | 5 platforms, 12-month backfill, daily Cloud Run Jobs, weekly immutable versions; 947k items in `20261102`; cleaning (non-English, off-topic, fake dates) | collect architecture box | 1:00 |
| 4 | The question the model answers | "A name just surfaced (GRPO, Qwen3-VL, ComfyUI). Will it keep getting attention, or is it a spike?" Why not "predict the next hit": exploration showed it is not predictable, and the old label scored higher on random data | timeline sketch: burst at t, label window t+4..t+11 | 1:30 |
| 5 | Keeping it honest | Features only before t; 12-week embargo; no stars/likes (stored as of Nov 2026); null test = same pipeline on date-shuffled data (5 seeds); gate = AUC ≥ 0.55, p < 0.025, ≥ 2 sd above null | diagram of rolling-origin blocks | 1:30 |
| 6 | Results | LR 0.656 [0.58–0.73] vs null 0.525; burst-size and growth baselines 0.39 / 0.35, worse than random. Burst features learn regression to the mean (0.58 on shuffled data) → dropped. LLM category ablation: 0.624, failed the gate | results table + W&B runs table | 2:00 |
| 7 | What the model learned | Weights: spreading from another platform +, HN / HF mentions +, surfacing on Hugging Face −, Bluesky buzz −, generic acronyms −. Example: Qwen3.8 with its three reasons (live API response) | `api_curl_response` screenshot | 1:00 |
| 8 | Vertex AI: training and pipeline | Custom job (e2-standard-8, no GPU, image = git commit, data = immutable version) reproduced the laptop result exactly. Pipeline: features ×6 in parallel → train → gate → score → publish; gate failure stops before publishing | pipeline graph screenshot | 2:00 |
| 9 | Serving and monitoring | Batch scores → `serving/latest/trends.json` → Cloud Run API (`/trends`, `/trends/{name}`, `/meta`, `/docs`), reloads new files without redeploy; one JSON log line per request with trace link, errors in Error Reporting, Cloud Run metrics | Cloud Logging screenshots | 1:30 |
| 10 | Security and what broke | Least-privilege accounts (only `trends/`; API reads only `trends/serving/`); W&B key in Secret Manager. Two failures and fixes: `/gcs` mount needs bucket-wide rights → Storage API; pipeline_root check → separate metadata bucket | before/after table | 1:00 |
| 11 | Limits and next steps | One data version; weak signal (top-5 precision 13% vs 10% base rate); name noise; next: weekly schedule after the freeze, trend lists in the web app (MS4), more versions to tighten intervals | — | 1:00 |

## Likely questions (and where the answer is)

| Question | Short answer | Source |
|---|---|---|
| Why rerun on Vertex if the laptop worked? | Required, and it proves reproducibility: fixed image + immutable data gave the same numbers; the pipeline makes weekly updates automatic | README §4–5 |
| Why logistic regression? | Best held-out AUC (not significantly above GB), stable on 1,120 rows, weights explain each score | README §2, Design decisions |
| What is the null test? | Same pipeline on data with document weeks shuffled within each source; a real signal must beat it by 2 sd | src/trends/README.md |
| Why batch scoring, not online inference? | Inputs change weekly; serving a file is fast, cheap, no model in the API image | README Design decisions |
| Is the score a probability? | No, a ranking score (balanced class weights); `/meta` gives precision vs base rate | API `/meta` |
| Why no GPU / multi-GPU? | ~1k rows, logistic regression trains in seconds | README §4 |
| How do you know features don't see the future? | Test `test_features_never_read_the_future`; embargo in folds; label window after t | src/trends/tests |
| What happens if the new model is worse? | `train` exits 3, pipeline stops, the API keeps serving the last published file | pipeline.py |
| Where are the logs? | Cloud Run → vantagex-trend-api → Logs, or the Logs Explorer query in README §8 | README §8 |
