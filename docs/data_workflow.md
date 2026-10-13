# Data workflow: crawl -> DVC -> GCS

How X posts get from Apify into the private GCS bucket, and how every team member gets the same data version.
Verified end to end on 2026-10-12: crawl, `dvc push`, then `dvc pull` into a fresh clone returned byte-identical files.

```
make crawl     Apify (xquik) -> data/raw/<snapshot>/ + data/canonical/<snapshot>/   (local disk)
make data-push dvc add + dvc push -> gs://vantagex-ac215-data/dvc_store              (cloud)
git commit     data/raw.dvc, data/canonical.dvc (small pointer files, no data)
make data-pull dvc pull: any teammate gets the files referenced by the checked-out commit
```

Raw and canonical data never go into git (`data/.gitignore`). Git only stores the `.dvc` pointers (content hashes).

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
Only the person running crawls needs `APIFY_TOKEN` in `.env` (copy `.env.example`).

## Get the data (everyone)

```bash
git pull
make data-pull          # = dvc pull
```

## Crawl a new snapshot (crawl operator)

1. Put the accounts in `data/accounts/<list>.txt`, one handle per line (`#` comments allowed). Commit the list.
2. Optional cheap setup check (2 accounts, about $0.003):
   ```bash
   make crawl SNAPSHOT=<name>-smoke SINCE=2026-10-01 UNTIL=2026-10-12 ACCOUNTS=data/accounts/smoke.txt PER_ACCOUNT=10
   ```
   Delete `data/raw/<name>-smoke` and `data/canonical/<name>-smoke` afterwards unless you want them versioned.
3. Crawl:
   ```bash
   make crawl SNAPSHOT=20261012-pilot-backfill SINCE=2026-04-12 UNTIL=2026-10-12 \
       ACCOUNTS=data/accounts/pilot_v1.txt PER_ACCOUNT=300
   ```
   One search per account (`from:<handle> since until -filter:replies`; retweets are never returned),
   newest first, at most `PER_ACCOUNT` posts each. Each actor run has a spending cap; cost is in the manifest.
4. Check `data/canonical/<snapshot>/manifest.json`: posts per account, `accounts_without_posts`, `cost_usd`.
5. Upload and commit the pointers:
   ```bash
   make data-push
   git add data/raw.dvc data/canonical.dvc data/.gitignore data/DATA_VERSION.md
   git commit -m "data: add snapshot <snapshot>"
   ```
6. Record the snapshot in `data/DATA_VERSION.md` (in the same commit).

## Snapshot layout

```
data/
├── accounts/<list>.txt                    account lists (in git)
├── raw/<snapshot>/run-NN.items.jsonl      actor output, unchanged            (DVC)
├── raw/<snapshot>/run-NN.run.json         run id, input, cost, run time      (DVC)
├── canonical/<snapshot>/posts.jsonl       post.v1 records, one per post      (DVC)
├── canonical/<snapshot>/posts_flat.jsonl  flat rows that ingest reads         (DVC)
└── canonical/<snapshot>/manifest.json     params, counts, cost, file hashes  (DVC)
```

- Snapshot names: `YYYYMMDD-<purpose>`, e.g. `20261012-pilot-backfill`. `crawl.py` refuses to overwrite an existing snapshot.
- `posts.jsonl` follows the canonical schema in [src/crawl/README.md](../src/crawl/README.md) (`post.v1`).
- Ingest reads `posts_flat.jsonl`: set `DATA_PATH` to `/data/canonical/<snapshot>/posts_flat.jsonl` and `DATA_VERSION` to the snapshot name.

## Rules

- Raw post text stays in the private bucket; never commit it, paste it into issues, or share it outside the team.
- Snapshots are immutable. To fix something, crawl a new snapshot.
- Every crawl has a spending cap (expected cost + 50%). Apify plan: Starter, $19 credit per month.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `dvc: command not found` | `uv tool update-shell`, then open a new terminal |
| `403` / permission denied on push or pull | Accept the GCP project invite; re-run `gcloud auth application-default login` with the Harvard account |
| `APIFY_TOKEN is not set` | Add it to `.env` at the repo root (only needed for crawling) |
| `snapshot ... already exists` | Use a new `SNAPSHOT` name |
