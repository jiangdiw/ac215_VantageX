# Data versions

Real data is versioned with DVC (remote: `gs://vantagex-ac215-data/dvc_store`); see [docs/data_workflow.md](../docs/data_workflow.md).
Each crawl creates an immutable snapshot `data/{raw,canonical}/<snapshot>/`; its `manifest.json` records parameters, counts, cost and file hashes.

## Snapshots

| Snapshot | Accounts | Window | Posts | Notes |
|---|---|---|---|---|
| `20261012-pilot-backfill` | 30 (`data/accounts/pilot_v1.txt`) | 2026-04-12 → 2026-10-11 | 3264 | per account ≤300, newest first, replies excluded (search never returns retweets), cost $0.5064 |

## What each container reads

| Container | Data file | Version |
|---|---|---|
| ingest | `data/sample/sample_posts.jsonl` (synthetic) | `sample-v0` (SHA-256 written to `outputs/ingest_report.json` on every run) |
| retrieve | the Chroma collection built by `ingest` | same `data_version` stored in each vector's metadata |

To switch ingest to a real snapshot: `DATA_PATH=/data/canonical/<snapshot>/posts_flat.jsonl`, `DATA_VERSION=<snapshot>`.
