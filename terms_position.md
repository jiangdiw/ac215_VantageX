# X Data: Terms, Position and Migration Plan

VantageX (AC215). Last updated November 9, 2026. Not legal advice; the teaching staff's decision is final. Sources are listed at the end.

After our TF raised the terms question on October 7, we reviewed X's and Apify's terms in detail, shared our analysis and a mitigation plan, kept the pilot small and private, and paused all X collection while the staff decided. On October 19 the teaching staff asked us to move to permitted sources. Our source-independent pipeline lets us switch to Bluesky and the other sources suggested with limited rework.

**Update, October 29, 2026.** The switch to Bluesky is done. X data has been removed from the repo, from the data bucket (14 objects from the pilot and smoke snapshots, kept in GCS soft delete for about 7 days), from the VM's Chroma index, and from local copies, and the X account lists are removed from git. The Bluesky snapshot `20261029-bluesky-api` (50 accounts, 1,839 posts) is loaded on the VM and serves retrieval. Still open: the Cloud SQL `retrieval_run` and `draft_run` pilot rows, the Apify run datasets, and whether git history is rewritten to remove the old pilot files, which needs the team's decision. Removal to be performed.

**Update, November 2, 2026.** Deletion is complete except for the two open items below. On the VM, a leftover copy of the pilot posts (`/var/lib/vantagex/{data,outputs}/20261012-pilot-backfill`) was deleted; the Chroma database file was compacted and the peer collection rebuilt from its own Bluesky records, so no deleted X records or vectors remain on disk (Bluesky records verified unchanged). In Cloud SQL, the 24 `retrieval_run` and 12 `draft_run` pilot rows were deleted; daily backups that contain them expire by November 10. The bucket's soft-deleted X objects are purged on November 5. Still open: the Apify run datasets (to be deleted by the account owner), and git history, which keeps handles, post IDs and links but no post text. The `milestone2` branch is the MS2 submission and stays unchanged.

**Update, November 9, 2026.** Javier authorized deleting everything related to X, including the git history, and the deletion is complete. All Apify runs and storages were deleted; the GCS soft-delete purge was verified; the three Cloud SQL backups that still held the pilot rows were deleted by hand, because GCP billing was briefly off and they would not have expired on November 10; and the history of `main`, `milestone2` and `milestone3` was rewritten and force-pushed without the X account lists, the X retrieval example, the MS2 demo video (it showed X post text) and the per-post engagement numbers in the MS2 slides. Details: [docs/x_data_deletion.md](docs/x_data_deletion.md).

## 1. X and Apify terms, and our position

On October 12 we reviewed X's Terms of Service (new version effective October 9), X's Developer Agreement and Developer Policy, Apify's platform terms, and the terms for the actor we used, xquik/x-tweet-scraper. We cross-checked them against the team's draft position and reached the same conclusions.

| Document | Provision | Implication |
|---|---|---|
| X Terms of Service, Section 4 | Scraping "in any form, for any purpose without our prior written consent" is prohibited. Copying, derivative works and display of X content must go through X's interfaces. The only exception is the HackerOne security program. | No research exception. Collecting through a third-party provider does not change this. |
| X Terms of Service, Sections 5 and 6 | $15,000 per 1,000,000 posts for accessing more than 1,000,000 posts in 24 hours. Texas law and courts. | Our pilot (30 accounts, 3,264 posts) was about 300 times below this threshold. |
| X Developer Agreement (April 27) and Developer Policy | Apply to API users. Only Post and User IDs may be redistributed; deletions on X must be mirrored within 24 hours; no training of "a foundation or frontier model"; off-X identity matching needs consent. | Not directly applicable, but the clearest standard X publishes for research data, so we adopted it as our own. |
| X robots.txt | `Disallow: /` for crawlers not named; AI crawlers blocked. | Consistent with the Terms of Service. |
| Apify terms, Standard Actor Contract, xquik | Community actors are not reviewed by Apify; the customer is responsible for lawful use and is the controller of any personal data. xquik is not affiliated with X Corp. | We could not rely on the provider for compliance and had to assess it ourselves. |

X's terms prohibit scraping without written consent and have no research exception. Keeping the data private and never redistributing it lowers the risk considerably, but it does not make the collection compliant, and Apify and xquik place legal responsibility on the user. We therefore did not claim compliance. We assessed the risk as low, set clear limits, stopped further collection, and asked the teaching staff for a decision. US case law (hiQ v. LinkedIn, Meta v. Bright Data, X Corp v. Bright Data) has generally been lenient on collecting public data, but it depends on contract wording and does not cover redistribution.

## 2. How we planned to manage it (October 13)

1. Limited use: Raw post text is used only to train and evaluate the ranker and for internal retrieval, for this course only. No commercial use, no tracking of individuals, no linking accounts to outside identities, and no collection through our own X accounts.
2. Private storage, only IDs leave it: Raw text stays in a private GCS bucket open only to the five team members. Anything shared (GitHub, slides, the demo, a staff package) contains only post IDs, links and derived data such as labels and embeddings, following X's rule that only IDs may be redistributed.
3. Deletion: Posts deleted or made private on X are removed from the index and training data, and all raw text is deleted within 30 days after the course.
4. Fallback: If the staff did not accept raw-text storage, we would hold data only temporarily (collect, train, delete) and keep IDs, embeddings and labels, from which a frozen-embedding ranker can be reproduced.

We also reviewed the code against this plan and identified three items to close. All three are resolved by the migration in Section 6:

- The Ideas page displayed the full text of retrieved peer posts; the plan calls for IDs and links only.
- Raw and shareable data were stored in the same bucket (`gs://vantagex-ac215-data`).
- Deletion sync was not yet implemented.

## 3. What was in the repo on October 13

The MS2 infrastructure was committed on October 12 and merged into `main` as PR #1 on October 13.

| Area | Contents |
|---|---|
| Data | DVC with a GCS remote; Apify runner; source-independent `post.v1` schema with one adapter per source; snapshot crawl CLI; pilot snapshot `20261012-pilot-backfill` (30 accounts, 3,264 posts, cost $0.51); `account.v1` annotations. |
| ML API (VM `vantagex-ml`) | FastAPI service with a peer index (Chroma) and grounded drafting with Claude; the user's own sources are stored as text in Cloud SQL and sent to the service per request. |
| Web app (Cloud Run) | Next.js app with sign-in (Better Auth, Cloud SQL), retrieval page, draft generation, stored runs, and a demo mode on synthetic data. |
| Docs | Infrastructure inventory, data workflow, GCP setup, UI spec, and a live retrieval example (`docs/ms2/retrieval_example.md`). |

PR #2 (merged October 17) added a crawl container (`src/crawl/Dockerfile`, compose profile `crawl`, not part of `make run`).

## 4. Update from Staff (October 19)

- The staff asked us to move away from X data, including manually collected posts, because X's terms prohibit scraping without written consent. Option A (a ranker trained on X data) is therefore replaced by Option B2 for MS3.
- MS2: submit current work, keep X data out of the repo, slides, demo and logs, and use a small permitted sample (e.g., Bluesky) for the documented retrieval example if possible.
- Deletion: remove X data from the bucket, vector index and database once migrated, ideally right after the MS2 evaluation, rather than after the course.
- User evaluation: an internal evaluation is a reasonable start; adding blind ratings from 5 to 10 people outside the team would strengthen it.
- We will be scheduling a meeting with Pavlos to agree on the new data source and modeling direction.

## 5. Handling the pilot data for MS2

### 5.1 Proposal for MS2 (to confirm with Javier)

So that the teaching staff can run the pipeline end to end and we can demonstrate the system as built, we propose to keep the current files in place for the MS2 submission (October 20) and evaluation (October 27), and to complete the migration and deletion right after the evaluation.

The current exposure is small and limited to the team:

- The GitHub repository is private. Access is limited to the five team members and our TF.
- No post text is committed to git. The repo holds only account handles, post IDs, links, engagement counts and DVC pointers.
- Post text exists only in the private GCS bucket (five members, public access blocked) and in the VM index behind sign-in.
- The pilot is 30 public accounts and 3,264 posts, collected once on October 12. No further collection has taken place or is planned.
- No X content appears in the slides or in any public location.

Right after the evaluation we will:

1. Narrow the scope to permitted sources and rebuild retrieval on Bluesky data (Section 6).
2. Delete all X data from every location listed in 5.2.
3. Report completion to Javier with the date and who confirmed each step.

Because this differs from Javier's MS2 guidance in Section 4, it needs his confirmation. If he prefers, the fallback is the cleanup in 5.2 before October 20, which keeps the pipeline runnable on the synthetic sample data.

### 5.2 Items to clean up

Items in `main` (commit 98943bb) that reference the X pilot, and how to handle each one at migration (or before October 20 if Javier prefers).

| Item | X-derived content | Handling |
|---|---|---|
| `docs/ms2/retrieval_example.md` | 5 handles, post IDs, links, like counts | Replace with a Bluesky example. Safe to remove; no code reads it, but it is a graded MS2 item. |
| `data/accounts/smoke.txt` | Test handles | Safe to remove. |
| `data/accounts/pilot_v1.txt` | 30 handles | Remove together with the Makefile default `ACCOUNTS ?= data/accounts/pilot_v1.txt`. |
| `data/accounts/pilot_v1.accounts.jsonl` | Handles, user IDs, public affiliations | Remove after updating `src/crawl/tests/test_accounts.py` to skip when no files exist, so `make test-crawl` still passes. |
| `data/raw.dvc`, `data/canonical.dvc` | Pointers to the pilot snapshot (no content) | Replace with pointers to the Bluesky snapshot via `make data-push`. |
| `data/DATA_VERSION.md` | Pilot snapshot entry | Update to the Bluesky snapshot; MS2 grades this record. |
| `deploy/api.env.yaml`, `docs/data_workflow.md`, `src/crawl/crawl.py` docstring, compose `crawl` comment | Snapshot name, `pilot_v1` examples | Update with the Bluesky snapshot; no runtime effect. |
| Ideas page on the deployed app | Peer posts with full text, behind sign-in | Rebuild the VM index on Bluesky data, or unset `BACKEND_URL` so the app uses its synthetic demo data. |
| VM Chroma index; Cloud SQL `retrieval_run` | Pilot vectors and stored retrieval results | Rebuilt on Bluesky data; old data deleted after the evaluation. |

Unaffected: `docker compose up` / `make run` (synthetic `data/sample/`), all test fixtures (synthetic), and all container builds. Earlier versions remain in the private repo's git history; we will ask Javier whether a history rewrite is needed.

Deletion after the evaluation covers the GCS bucket and DVC remote (`dvc gc --cloud`; GCS soft delete keeps objects about 7 days), the VM Chroma index, Cloud SQL tables, Apify run datasets, W&B artifacts, and `data/raw/`, `data/canonical/` and `.dvc/cache` on each member's machine.

## 6. Next step: switch to Bluesky, and feasibility of each source

| Source | Access and limits | Terms | Data | Role |
|---|---|---|---|---|
| Bluesky | Public AppView API (`public.api.bsky.app`), no key, "generous" limits; firehose or Jetstream for real time | ToS (updated August 14, 2025) has no clause on automated collection or third-party AI use. Developer guidelines require a way to delete content users ask to delete, reasonable security and public contact info. Bluesky's proposed AI and bulk-dataset opt-out signal is not binding, but we should honor it. | Post text, author, time, like, repost, reply and quote counts | Replaces X posts for retrieval, drafting and engagement labels. |
| arXiv | API, 1 request per 3 seconds, one connection | Metadata is CC0. Full text and PDFs may not be redistributed. No implied endorsement. | Titles, abstracts, categories, dates | Trend signal: papers per topic. |
| Hugging Face Hub | API, 500 requests per 5 min anonymous, 1,000 with a free account | Hub terms not yet reviewed; repo licenses vary, but we only need metadata. | Downloads, likes, trending models and datasets | Trend signal. |
| GitHub | REST API or GH Archive | Acceptable Use Policy, Section 7: public, non-personal information may be used for research if resulting publications are open access; no spam or selling personal data; no excessive bulk activity. | Stars, forks, new repos | Trend signal. |
| Hacker News | Firebase API, "no rate limit" | API docs state no data license; YC's site terms not yet reviewed. | Stories, comments, scores | Early discussion signal. |

Switching is feasible because the `post.v1` schema and per-source adapters were designed to accept new sources. Bluesky is the only source with post-level engagement comparable to X, so it keeps the drafting and ranking use case; the other four supply trend signals for Option B2. Bluesky engagement is lower and the ML community smaller than on X (over 300,000 academic users and about 40 million total users as of October 2025), so labels will be noisier and the account list should be larger than 30.

Changes needed:

1. `src/crawl/adapters/bluesky.py` mapping posts into `post.v1`. Like, repost, reply and quote counts map to existing fields; there is no view count; post IDs are AT URIs, not numbers.
2. Post links: `src/api/app/index.py` builds x.com URLs for numeric IDs only, and `retrieval-panel.tsx` says "View on X".
3. A Bluesky account list and annotations in `data/accounts/`.
4. Crawl directly from the public API; Apify is no longer needed.
5. Before each index build, re-fetch stored posts and drop deleted ones, which meets Bluesky's deletion rule.
6. New snapshot, `make data-push`, `load-snapshot.sh`, then regenerate the retrieval example and `DATA_VERSION.md`.

First step after the MS2 evaluation (or before October 20 if Javier prefers): a small Bluesky sample snapshot, used to rebuild the index and regenerate `retrieval_example.md` and `DATA_VERSION.md`.

## Sources

Retrieved October 12 (X and Apify; x.com pages fetched with curl after WebFetch returned HTTP 402) and October 19 (other sources).

| Source | URL |
|---|---|
| X Terms of Service | https://x.com/en/tos ; https://legal.x.com/content/dam/legal-twitter/site-assets/x-terms-of-service-2026-10-09/en/x-terms-of-service-2026-10-09.pdf |
| X Developer Agreement and Policy | https://docs.x.com/developer-terms/agreement ; https://docs.x.com/developer-terms/policy |
| X robots.txt | https://x.com/robots.txt |
| Apify terms | https://docs.apify.com/legal/general-terms-and-conditions ; https://docs.apify.com/legal/acceptable-use-policy ; https://docs.apify.com/legal/actor-terms-and-conditions ; https://docs.apify.com/legal/standard-actor-contract ; https://docs.apify.com/legal/store-publishing-terms-and-conditions |
| xquik actor | https://apify.com/xquik/x-tweet-scraper |
| Case law | https://en.wikipedia.org/wiki/HiQ_Labs_v._LinkedIn ; https://www.fbm.com/post/102kqw7/ ; https://news.bloomberglaw.com/ip-law/musks-x-settles-data-scraping-dispute-against-israeli-data-firm |
| Bluesky | https://bsky.network/docs/developer-guidelines ; https://docs.bsky.app/docs/advanced-guides/rate-limits ; https://tostracker.app/document/bluesky ; https://techcrunch.com/2025/03/15/bluesky-users-debate-plans-around-user-data-and-ai-training/ ; https://arxiv.org/pdf/2601.04253 |
| arXiv | https://info.arxiv.org/help/api/tou.html |
| Hugging Face | https://huggingface.co/docs/hub/rate-limits |
| GitHub | https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies |
| Hacker News | https://github.com/HackerNews/API |
