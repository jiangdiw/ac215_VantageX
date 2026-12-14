# collect: trend data from five platforms

Collects public data from **arXiv, Hacker News, GitHub, Hugging Face and Bluesky**, refreshes it every day, and freezes it once a week into a new immutable **data version**. The trend model, clustering and the app read the frozen versions only; they never touch the raw files.

Everything runs unattended on Google Cloud (Cloud Run Jobs + Cloud Scheduler) and writes to the team bucket. Standard library only (Python 3.10+); `google-cloud-storage` is needed only for `gs://` stores.

```
 arXiv / Hacker News / GitHub / Hugging Face / Bluesky
            │   python -m collect backfill   (once: last 12 months)
            │   python -m collect daily      (every day, Cloud Run Job)
            v
 gs://vantagex-ac215-data/trends/raw/…        raw files, one per (source, query, time window)
            │   python -m collect freeze     (every Monday, Cloud Run Job)
            v
 gs://vantagex-ac215-data/trends/frozen/<date>/   deduplicated data version + manifest   <── teammates read this
            │   make trends-push             (optional: pin a version in git with DVC)
            v
 data/trends-<date>.dvc  (git)  +  gs://vantagex-ac215-data/dvc_store (DVC remote)
```

## Status

| | |
|---|---|
| Backfill | Done: 2025-11-01 → 2026-11-01 for all five sources |
| First data version | `20261102`: arXiv 109,168 · Hacker News 11,702 · GitHub 94,891 · Hugging Face 124,616 · Bluesky 947,480 items; pinned in git as `data/trends-20261102.dvc` |
| Daily collection | Automatic, Cloud Run Job `collect-daily`, 05:17 UTC |
| Weekly data version | Automatic, Cloud Run Job `collect-freeze`, Mondays 09:47 UTC (through the Sunday just ended, so the newest week is complete) |
| Health check | Automatic, Cloud Run Job `collect-check`, 11:23 UTC; the execution fails when something is stale |
| Not done | Trend model and clustering (teammates), alerting on failed checks (the failure only shows in the Cloud Run console), a queryable database such as BigQuery (optional) |

## Where the data lives

| What | Where | Who uses it |
|---|---|---|
| Frozen data versions (use these) | `gs://vantagex-ac215-data/trends/frozen/<snapshot>/`, newest named in `frozen/LATEST.json` | model, analysis |
| Frozen version pinned in git | `data/trends-<snapshot>.dvc` → `data/trends/<snapshot>/` after `dvc pull` (DVC remote `gs://vantagex-ac215-data/dvc_store`) | anyone, when a run must name its exact data |
| Raw collected files (many duplicates) | `gs://vantagex-ac215-data/trends/raw/<source>/{backfill,daily}/…` | only `freeze` |
| Run records | `gs://vantagex-ac215-data/trends/runs/<date>/<run_id>.json` | `check`, debugging |
| Local copy | `data/trends_store/` on Diwen's laptop (backup, no longer updated) | nobody |

The data is plain gzipped JSON lines. It is **not** in ChromaDB or Cloud SQL (Chroma only serves the post-retrieval feature built from `src/crawl`).

## Use the data (teammates)

```bash
git pull
dvc pull data/trends-20261102.dvc                 # → data/trends/20261102/
gcloud storage cat gs://vantagex-ac215-data/trends/frozen/LATEST.json   # name of the newest weekly version
gcloud storage cp -r gs://vantagex-ac215-data/trends/frozen/<snapshot> data/trends/     # a weekly version without DVC
```

```python
import pandas as pd
repos = pd.read_json("data/trends/20261102/github.jsonl.gz", lines=True)
history = pd.read_json("data/trends/20261102/github.history.jsonl.gz", lines=True)   # stars over time
```

Each version folder holds, per source, `<source>.jsonl.gz` (one row per item), `<source>.history.jsonl.gz` (metric values per observation day, only for items seen on more than one day), and one `manifest.json` (sha256, counts, coverage, items by month, parent snapshot, new items since parent).

One row (`item.v1`, all times UTC):

| Field | Meaning |
|---|---|
| `source`, `kind`, `item_id` | `github`/`repo`/`owner/name`, `arxiv`/`paper`/`2610.01234`, `bluesky`/`post`/at-URI, … ; `source:kind:item_id` is unique within a version |
| `title`, `text`, `url`, `tags` | public text and links (no author names or profiles) |
| `created_at` | when the item was created |
| `metrics` | numbers only: `stars`, `forks`, `likes`, `downloads`, `points`, `comments`, `reposts`, … as of the last observation |
| `extra` | source-specific details (language, pipeline tag, trending rank, …) |
| `queries` | which search term / topic / category found it |
| `first_observed_at`, `last_observed_at`, `n_observation_days` | when our collector saw it |
| `lang` | Bluesky and GitHub rows in filtered versions only: detected language (`en`, or `unknown` when the text is too short to tell) |

## What is collected

| Source | Scope | Daily refresh looks back |
|---|---|---|
| arXiv | papers in cs.CL, cs.LG, cs.AI (title, abstract, categories; official Atom API) | 3 days |
| Hacker News | stories with ≥10 points matching an AI word list (Algolia API) | 7 days (refreshes points and comments) |
| GitHub | repos with one of 16 AI topics, ≥2 stars, no forks (REST search) | 30 days (refreshes stars) |
| Hugging Face | models, datasets, spaces (backfill: ≥3 likes or ≥300 downloads), Daily Papers; daily also today's trending list and everything created in the last 3 days | 3 days |
| Bluesky | public top-level posts matching 17 AI search terms, ≤300 per term per day, newest first; text, time, counts, language only | 2 days |

All scope settings (topics, terms, thresholds, lookbacks) are in [`collect/config.py`](collect/config.py). Bluesky terms: LLM, large language model, GPT, Claude, Gemini, Llama, DeepSeek, Qwen, AI agent, agentic, RAG, fine-tuning, diffusion model, reinforcement learning, MCP, open weights, AI research.

## Cleaning (English only, on topic)

`freeze` applies the rules in [`collect/clean.py`](collect/clean.py) (`clean.v1`, standard library only) when it writes a new version:

- **Language (Bluesky and GitHub).** Text that is not English is left out. Detection counts common words of English, Spanish, Portuguese, French, German and Italian, and measures non-Latin scripts (Japanese, Chinese, Korean, Russian, …). Text too short to tell (links only, hashtags, one-word repos) is kept with `lang: "unknown"`; set `KEEP_UNKNOWN_LANGUAGE = False` in `config.py` to drop it too. The author-declared `extra.langs` is used only when the text is inconclusive, because authors often declare the wrong language.
- **Meaning (Bluesky).** A post that was found only through an ambiguous term (Llama, RAG, MCP, Gemini, Claude, GPT) must also contain a context word (`AMBIGUOUS_TERMS` in `config.py`: "weights", "Anthropic", "retrieval", …). "The llama at the zoo" or "Jean-Claude Van Damme" is left out.
- arXiv, Hacker News and Hugging Face are not filtered.

Raw files and already frozen versions are never changed. The manifest records `cleaning` (rule version, settings) and, per source, `excluded` counts by reason. History rows of excluded items are left out too. On the data of `20261102`: Bluesky 24 % non-English, 14 % off topic, 2 % unknown kept; GitHub 5 % non-English. Spot checks of random samples showed the dropped rows are almost all genuinely non-English or unrelated; some kept "unknown" rows are short non-English posts.

Because every version contains all history, the cleaning applies to the whole history each time, so a cleaned version has fewer rows than `20261102` even for old dates and is not directly comparable with it (compare cleaned with cleaned). Use `freeze --no-clean` for an unfiltered version. The version name is the freeze date (or `--snapshot`), never tied to the cleaning.

## Known limits (read before modelling)

- **Bluesky volume is capped.** Gemini, Claude, LLM, GPT, AI research, AI agent and agentic hit the 300-per-day cap on most days, so their daily counts are not volumes. Qwen, DeepSeek, fine-tuning, open weights and diffusion model almost never hit it.
- **Bluesky noise in `20261102`.** That version is unfiltered: `llama`, `rag` and `mcp` match unrelated posts (Spanish "llama", cloth rags) and about a quarter of Bluesky posts are not English. Versions frozen after the cleaning step was added (see *Cleaning* below) leave those rows out.
- **Back-dated timestamps.** About 160 Bluesky posts have `created_at` years in the past (as early as 1970). Filter on `created_at`. Hugging Face has ~330 older items from trending lists and Daily Papers.
- **Metric history starts when daily collection starts** (2026-11-01). GitHub stars and Hugging Face likes are only known as of the observation time.
- **One known gap:** Bluesky, term "diffusion model", 2026-10-10 12:45–13:30 UTC (server returned 502 every time).
- **arXiv's newest paper lags** the collection date by a day or two; the daily job re-fetches the last 3 days, so later versions fill it in.
- No X/Twitter data is collected or stored.

## Operations

### What is deployed (project `vantagex-ac-215`, region `us-central1`)

| Resource | Name |
|---|---|
| Image | `us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/collect:latest` |
| Cloud Run Jobs | `collect-daily` (1 GiB), `collect-freeze` (4 GiB), `collect-check`, `collect-backfill` (manual, 24 h limit) |
| Cloud Scheduler | `collect-daily-trigger` `17 5 * * *`, `collect-freeze-trigger` `47 9 * * 1`, `collect-check-trigger` `23 11 * * *` (UTC) |
| Service accounts | `vantagex-collect` (runs the jobs; object admin on `gs://vantagex-ac215-data` limited to the `trends/` prefix, reads its three secrets), `vantagex-collect-scheduler` (may only start the jobs) |
| Secrets (Secret Manager, `us-central1`) | `vantagex-github-token`, `vantagex-bsky-identifier`, `vantagex-bsky-app-password` |
| Data | `gs://vantagex-ac215-data/trends/` |

Everything is created by [`deploy/collect/deploy.sh`](../../deploy/collect/deploy.sh) (`build`, `infra`, `jobs`, `schedule`). After a code change: `COLLECT_CONTACT=<email> bash deploy/collect/deploy.sh build && … jobs`.

### Check that it is healthy

```bash
gcloud run jobs executions list --job collect-daily --region us-central1 --limit 3
gcloud run jobs execute collect-check --region us-central1 --wait      # fails if a source is stale, a run had errors, or the newest version is >8 days old
```

`check` also lists missing backfill windows with `--backfill-since 2025-11-01 --backfill-until 2026-11-01`, and reports partly unavailable windows as `partial_chunks`.

### Run it yourself (local, Docker)

Needs `.env` with `COLLECT_CONTACT`, `GITHUB_TOKEN`, `BSKY_IDENTIFIER`, `BSKY_APP_PASSWORD` (a Bluesky *app password*; the GitHub token needs public read-only access). Do not run the local daily job while the cloud one is active; they would write to two different stores. To work against the cloud store from a container, set `COLLECT_STORE=gs://vantagex-ac215-data/trends` and provide Google credentials.

```bash
make collect-daily                                           # recent window, all sources
make collect-backfill ARGS="--source arxiv --since 2025-11-01 --until 2026-11-01"   # re-running skips finished windows
make collect-freeze ARGS="--snapshot 20261108"              # new immutable version
make collect-check
make trends-push SNAPSHOT=20261108 FROM=cloud                # pin a cloud-made version in git (dvc add + push)
```

Then add the row printed by `freeze` to `data/DATA_VERSION.md` and commit `data/trends-<snapshot>.dvc`.

Change the scope (new Bluesky term, new GitHub topic) in `collect/config.py`, rebuild, and run a backfill with the original `--since/--until`: windows that exist are skipped, only the new ones are fetched. Removing a term does not remove its files; a freeze still includes them.

### Things that will need attention

- **GitHub token expiry.** When the fine-grained token expires the GitHub chunks fail and `collect-check` goes red. Add a new version: `… | gcloud secrets versions add vantagex-github-token --data-file=-`.
- **Rate limits.** arXiv answers 429 under sustained load (the collector backs off for minutes and retries); Bluesky occasionally returns 502 for particular time slices (it halves the slice, and records slices that stay unavailable in the run record). Re-running a backfill retries only failed windows.
- **Freeze memory.** Bluesky is processed in 8 hash buckets (`FREEZE_SHARDS`) so the job fits in 4 GiB. Raise the number if memory grows.

## Code layout

| File | Role |
|---|---|
| `collect/cli.py`, `__main__.py` | commands `backfill`, `daily`, `freeze`, `export`, `check` |
| `collect/sources/{arxiv,hackernews,github,huggingface,bluesky}.py` | one module per platform: build windows (`plan`), call the API, parse into `item.v1` |
| `collect/runner.py` | runs the windows, skips finished ones, records errors and a run manifest |
| `collect/freeze.py` | merges raw files into a deduplicated, checksummed, immutable version (applies `clean.py`) |
| `collect/clean.py` | English-only and on-topic rules used by `freeze` |
| `collect/check.py` | freshness, error and completeness report |
| `collect/common.py`, `storage.py`, `config.py` | schema and time helpers, HTTP with retries, local/GCS store, all settings |
| `tests/` | 59 offline tests (fake HTTP): `make test-collect` |
| `Dockerfile`, `pyproject.toml` | container (`python -m collect`), no third-party runtime dependencies |

The storage layout and every command are idempotent: windows have fixed file names, so a re-run overwrites nothing new, and a version name that exists is never overwritten.

## Governance

- Public data only, through official APIs; the User-Agent carries a contact address, requests are rate-limited (`MIN_INTERVAL_SECONDS`), and 429/5xx are retried with backoff. arXiv content is metadata only.
- Bluesky: text, time, counts and language only. No handles, names or avatars. The post id is the AT-URI (it contains the author's DID); if we ever publish something derived from posts, add a step that drops deleted posts.
- Tokens only come from environment variables or Secret Manager; nothing secret is in the image or in git.
