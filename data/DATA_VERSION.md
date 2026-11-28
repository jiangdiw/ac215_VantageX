# Data versions

Real data is versioned with DVC (remote: `gs://vantagex-ac215-data/dvc_store`); see [docs/data_workflow.md](../docs/data_workflow.md).
Each crawl creates an immutable snapshot `data/{raw,canonical}/<snapshot>/`, pushed with its own pointers `data/{raw,canonical}-<snapshot>.dvc`; its `manifest.json` records parameters, counts, cost and file hashes.

## Snapshots

| Snapshot | Accounts | Window | Posts | Notes |
|---|---|---|---|---|
| `20261029-bluesky-api` | 50 (`data/accounts/bluesky_50.txt`) | 2026-06-28 → 2026-10-28 | 1839 | Bluesky public API, per account ≤200, reposts and replies skipped; 1615 kept after cleaning, 1398 labeled; loaded on VM `vantagex-ml` |
| `20261128-bluesky-api` | 60 (`data/accounts/researchers_v4.txt`; 54 with posts in the window) | 2026-05-28 → 2026-11-27 | 3667 | Bluesky public API, no per-account cap, reposts and replies skipped, 0 errors; pushed to DVC/GCS; not yet loaded on VM (next: `RESET=1 deploy/vm/load-snapshot.sh`) |
| `20261012-pilot-backfill` (removed) | 30 X accounts | 2026-04-12 → 2026-10-11 | 3264 | X data, removed from the bucket, VM index, local copies and git on 2026-10-29, from the VM disk and Cloud SQL on 2026-11-02, and from Apify, the Cloud SQL backups and the git history on 2026-11-09 |

## What each container reads

| Container | Data file | Version |
|---|---|---|
| ingest (local) | `data/sample/sample_posts.jsonl` (synthetic) | `sample-v0` (SHA-256 written to `outputs/ingest_report.json` on every run) |
| ingest (VM) | `/data/<snapshot>/posts_flat.jsonl` | the snapshot name, e.g. `20261029-bluesky-api` |
| retrieve | the Chroma collection built by `ingest` | same `data_version` stored in each vector's metadata |

To load a snapshot onto the VM: `deploy/vm/load-snapshot.sh <snapshot>`, which sets `DATA_VERSION=<snapshot>` for ingest.

## Trend data (arXiv, Hacker News, GitHub, Hugging Face, Bluesky)

Collected by `src/collect` (see [its README](../src/collect/README.md)); each weekly freeze is one immutable version `data/trends/<snapshot>/` tracked by `data/trends-<snapshot>.dvc`. Add one row per freeze (`python -m collect freeze` prints it).

| Snapshot | Cutoff | Parent | Items per source |
|---|---|---|---|
| `20261102` | 2026-11-02 | - | arxiv 109,168, hackernews 11,702, github 94,891, huggingface 124,616, bluesky 947,480 |

Versions frozen after the cleaning step was added leave out non-English Bluesky/GitHub rows and Bluesky posts that matched an ambiguous term in another sense (see `src/collect/README.md`, *Cleaning*; the manifest lists `excluded` counts). `20261102` is unfiltered, so compare cleaned versions with cleaned ones.

Notes for `20261102` (first version, 12-month backfill 2025-11-01 → 2026-11-01 plus daily runs up to 2026-11-02):
- Bluesky keeps at most 300 posts per search term per day, newest first. Gemini, Claude, LLM, GPT, AI research, AI agent and agentic hit that cap on most days, so their per-day counts are not volumes. One 45-minute slice (2026-10-10 12:45–13:30 UTC, term "diffusion model") was unavailable from the server.
- About 160 Bluesky posts carry back-dated `created_at` values (years before 2025); filter on `created_at` when building time series. Hugging Face has ~330 older items (trending lists, daily papers).
- GitHub and Hugging Face metrics are values at observation time; metric history exists only from the first daily snapshot (2026-11-01) on, see `*.history.jsonl.gz`.
- arXiv's newest paper in this version is dated 2026-10-29; the daily job re-fetches the last 3 days, so later versions fill the recent days in.
