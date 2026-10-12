# Data versions used by each container

| Container | Data file | Version / snapshot ID |
|---|---|---|
| ingest | `data/sample/sample_posts.jsonl` (synthetic) | `sample-v0` (SHA-256 is written to `outputs/ingest_report.json` on every run) |
| retrieve | reads the Chroma collection built by `ingest` | same `data_version` stored in each vector's metadata |

TODO (MS2): replace with DVC-tracked crawl snapshots (`dvc add data/raw`), remote in a GCS bucket.
