# X data deletion record

What was deleted of the X (Twitter) pilot data, where, and how it was verified. In November 2026 our TF, Javier
Machin, authorized deleting everything related to X, including the git history. Background:
[terms_position.md](../terms_position.md).

## Removed

| Where | What | When | Verification |
|---|---|---|---|
| GCS bucket `vantagex-ac215-data` (DVC remote) | 14 objects of the pilot and smoke snapshots | Deleted Oct 29; purged from soft delete Nov 5 | Nov 9: no soft-deleted objects; the pilot snapshot objects are neither live nor soft-deleted |
| VM `vantagex-ml` | Chroma peer index rebuilt on Bluesky; leftover pilot copy in `/var/lib/vantagex/{data,outputs}/20261012-pilot-backfill` deleted and the Chroma file compacted | Oct 29, Nov 2 | Bluesky records unchanged |
| Cloud SQL `vantagex-db` | 24 `retrieval_run` and 12 `draft_run` pilot rows | Nov 2 | — |
| Cloud SQL backups | The 3 automated backups taken before the rows were deleted (IDs `1793433600000`, `1793520000000`, `1793606400000`; Oct 31, Nov 1, Nov 2). Deleted by hand: GCP billing was off from about Nov 6 to Nov 9, the suspended instance took no new backups, so they would not have rotated out on Nov 10 | Nov 9 | The 3 IDs report `DELETED`; the 4 remaining backups are from Nov 3 to Nov 6 |
| Apify | 25 runs from Oct 12 (five X scraper actors, including `xquik/x-tweet-scraper` for the pilot) with their logs, 25 datasets (11,818 items, each checked to be an X post), 25 key-value stores and 16 request queues | Nov 9 | Runs, storages, tasks, schedules and webhooks all list 0; the old IDs return 404 |
| Git history | See below | Nov 9 | See below |
| Local copies | `data/raw/`, `data/canonical/` and `.dvc/cache` of the pilot | Oct 29 | Cas's machine checked Nov 9 |

Checked and free of X data: the 17 Cloud Build source uploads (Oct 13 to 29), Compute Engine (no snapshots or
images), and W&B (not used).

## Git history

On Nov 9 the history of `main`, `milestone2` and `milestone3` was rewritten with `git filter-repo` and force-pushed.
Only these paths changed, in every commit that had them:

| Path | X content | Change |
|---|---|---|
| `data/accounts/pilot_v1.txt`, `data/accounts/smoke.txt` | 31 X handles | Deleted |
| `data/accounts/pilot_v1.accounts.jsonl` | Handles, X user IDs, affiliations | Deleted |
| `docs/ms2/demo/vantagex_ms2_demo.mp4` | Screen recording of the app showing X post text, masked handles and engagement counts | Deleted |
| `docs/ms2/retrieval_example.md` (X version only) | 5 handles, post IDs, links, like counts | Replaced with a two-line note |
| `docs/ms2/VantageX_MS2_Presentation.pptx` | Per-post like, repost, reply, quote and view counts (slides 7 and 10) | Those cells replaced with "removed" |

| Branch | Before | After | Content at the tip |
|---|---|---|---|
| `main` | `a3ff973` | `7abac2e` | Unchanged |
| `milestone3` | `695115a` | `e1888b0` | Unchanged |
| `milestone2` | `a342c80` | `04929ca` | The five paths above |

- 69 commits became 67: the two that only added or removed the X account lists dropped out. Every other commit keeps
  its author, committer, dates and message, and no other file changed.
- After the push, a fresh clone of GitHub has no X handle, X user or post ID, or X post link in any commit, apart from
  the synthetic test fixtures (for example `x.com/alice_ml/status/102`).
- The `main_protect` ruleset was removed to allow the push and has to be recreated.
- GitHub still keeps the old commits behind the closed pull requests #1 to #7. The repository is private, so no
  GitHub Support request was made. If the repository is ever made public, first ask GitHub Support to dereference
  those pull requests, or recreate the repository from the clean branches.
- Every member re-clones; old branches must not be pushed again. The MS2 hash on Canvas (`a342c80`) is now `04929ca`.
