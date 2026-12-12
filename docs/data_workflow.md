# Data workflow: crawl -> DVC -> GCS

How Bluesky posts get from the public API into the private GCS bucket, and how every team member gets the same data version.
Verified end to end on 2026-10-29: crawl, `dvc push`, then `dvc pull` into a fresh clone restored all 54 snapshot files.

```
make crawl     Bluesky public API -> data/raw/<snapshot>/ + data/canonical/<snapshot>/   (local disk)
make data-push dvc add + dvc push for ONE snapshot -> gs://vantagex-ac215-data/dvc_store (cloud)
git commit     data/raw-<snapshot>.dvc, data/canonical-<snapshot>.dvc (small pointer files, no data)
make data-pull dvc pull: any teammate gets the files referenced by the checked-out commit
```

Raw and canonical data never go into git (`data/.gitignore`). Git only stores the `.dvc` pointers (content hashes).
Each snapshot has its own pair of pointers, so a snapshot can be pushed, verified and deleted on its own.

## The GCP project and the bucket

| Item | Value |
|---|---|
| Project | `VantageX - AC 215`, ID `vantagex-ac-215`, organization `harvard.edu` (every resource: [infrastructure.md](infrastructure.md)) |
| Bucket | `gs://vantagex-ac215-data` (us multi-region, Standard, uniform access, public access prevention on) |
| DVC remote | `gs://vantagex-ac215-data/dvc_store` (configured in the repo as the default remote `gcs`) |

DVC authenticates with Application Default Credentials. No service account key is ever stored in the repo.

## One-time setup (every member)

```bash
brew install --cask google-cloud-sdk
gcloud auth login                          # Harvard account with access to vantagex-ac-215
gcloud auth application-default login      # credentials DVC uses
gcloud config set project vantagex-ac-215
brew install uv                            # if missing
uv tool install "dvc[gs]"                  # then `uv tool update-shell` if `dvc` is not found
```

Check: `gcloud storage ls gs://vantagex-ac215-data/` lists `dvc_store/`.
The crawl uses the public Bluesky API, so it needs no credentials.

## Get the data (everyone)

```bash
git pull
make data-pull          # = dvc pull
```

## Crawl a new snapshot (crawl operator)

1. Put the accounts in `data/accounts/<list>.txt`, one handle per line (`#` comments allowed). Commit the list. The current list is `data/accounts/researchers_v4.txt` (60 accounts). `bluesky_50.txt` is the list used for `20261029-bluesky-api`.
2. Optional cheap setup check (2 accounts, a few posts each):
   ```bash
   make crawl SNAPSHOT=<name>-smoke SINCE=2026-10-01 UNTIL=2026-10-12 ACCOUNTS=data/accounts/smoke.txt CAP=10
   ```
   Delete `data/raw/<name>-smoke` and `data/canonical/<name>-smoke` afterwards unless you want them versioned.
3. Crawl:
   ```bash
   make crawl SNAPSHOT=20261029-bluesky-api SINCE=2026-06-28 UNTIL=2026-10-29
   ```
   Each account's feed is read newest first (`app.bsky.feed.getAuthorFeed`). Reposts and replies are skipped. `UNTIL` is exclusive, and `CAP` (default 200) limits the posts kept per account. The crawler refuses to overwrite an existing snapshot.
4. Check `data/canonical/<snapshot>/manifest.json`: posts per account, `accounts_capped`, errors. Then run the sanity check:
   ```bash
   docker compose run --rm --entrypoint python crawl check_snapshot.py <snapshot>
   ```
   It writes `data/checks/<snapshot>.json` (counts, empty text, zero engagement, deleted posts).
5. Upload one snapshot and commit its pointers:
   ```bash
   make data-push SNAPSHOT=<snapshot>
   git add data/raw-<snapshot>.dvc data/canonical-<snapshot>.dvc data/.gitignore data/DATA_VERSION.md
   git commit -m "data: add snapshot <snapshot>"
   ```
6. Record the snapshot in `data/DATA_VERSION.md` (in the same commit).

## Snapshot layout

```
data/
├── accounts/<list>.txt                         account lists (in git)
├── raw/<snapshot>/<handle>.pages.jsonl         API pages, unchanged                (DVC)
├── canonical/<snapshot>/posts.jsonl            post.v2 records, one per post       (DVC)
├── canonical/<snapshot>/posts_flat.jsonl       flat rows that ingest reads          (DVC)
├── canonical/<snapshot>/accounts.jsonl         account records, one per handle      (DVC)
├── canonical/<snapshot>/manifest.json          params, counts, errors, file hashes  (DVC)
├── raw-<snapshot>.dvc, canonical-<snapshot>.dvc  pointers (in git)
└── checks/<snapshot>.json                      sanity report (git-ignored)
```

- Snapshot names: `YYYYMMDD-<purpose>`, e.g. `20261029-bluesky-api`.
- `posts.jsonl` follows the canonical schema in [src/crawl/README.md](../src/crawl/README.md) (`post.v2`).
- Ingest reads `posts_flat.jsonl`. `deploy/vm/load-snapshot.sh <snapshot>` copies it to the VM and sets `DATA_VERSION` to the snapshot name. Before that it runs `deploy/vm/peer-stats.sh <snapshot>`, which computes the overview's format card from the same file (`src/ingest/format_stats.py`, aggregates only) and stores it versioned at `gs://vantagex-ac215-data/peers/<snapshot>/format_stats.json`; the ML API serves the file of the snapshot its index holds (`GET /stats/formats`).

## Rules

- Raw post text stays in the private bucket; never commit it, paste it into issues, or share it outside the team.
- Snapshots are immutable. To fix something, crawl a new snapshot.
- Push one snapshot at a time by name. Never push whole `data/raw` or `data/canonical` folders, since that bundles every snapshot together.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `dvc: command not found` | `uv tool update-shell`, then open a new terminal |
| `403` / permission denied on push or pull | Accept the GCP project invite; re-run `gcloud auth application-default login` with the Harvard account |
| `snapshot ... already exists` | Use a new `SNAPSHOT` name |
| `dvc status` says nothing is tracked | Use `dvc pull <pointer files>` by name; the pointers are at the top level of `data/` |
