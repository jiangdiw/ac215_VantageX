# Data versions

Real data is versioned with DVC (remote: `gs://vantagex-ac215-data/dvc_store`); see [docs/data_workflow.md](../docs/data_workflow.md).
Each crawl creates an immutable snapshot `data/{raw,canonical}/<snapshot>/`, pushed with its own pointers `data/{raw,canonical}-<snapshot>.dvc`; its `manifest.json` records parameters, counts, cost and file hashes.

## Snapshots

| Snapshot | Accounts | Window | Posts | Notes |
|---|---|---|---|---|
| `20261029-bluesky-api` | 50 (`data/accounts/bluesky_50.txt`) | 2026-06-28 → 2026-10-28 | 1839 | Bluesky public API, per account ≤200, reposts and replies skipped; 1615 kept after cleaning, 1398 labeled; loaded on VM `vantagex-ml` |
| `20261012-pilot-backfill` (removed) | 30 X accounts | 2026-04-12 → 2026-10-11 | 3264 | X data, removed from the bucket, VM index, local copies and git on 2026-10-29, from the VM disk and Cloud SQL on 2026-11-02, and from Apify, the Cloud SQL backups and the git history on 2026-11-09 |

## What each container reads

| Container | Data file | Version |
|---|---|---|
| ingest (local) | `data/sample/sample_posts.jsonl` (synthetic) | `sample-v0` (SHA-256 written to `outputs/ingest_report.json` on every run) |
| ingest (VM) | `/data/<snapshot>/posts_flat.jsonl` | the snapshot name, e.g. `20261029-bluesky-api` |
| retrieve | the Chroma collection built by `ingest` | same `data_version` stored in each vector's metadata |

To load a snapshot onto the VM: `deploy/vm/load-snapshot.sh <snapshot>`, which sets `DATA_VERSION=<snapshot>` for ingest.
