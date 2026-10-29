# crawl

Collects Bluesky posts through the public AppView API (no login, no paid actor) and turns them into canonical `post.v2` records.
The crawl runs in the `crawl` container (`make crawl`); tests run locally (`make test-crawl`).

| File | What |
|---|---|
| `bluesky_crawl.py` | Snapshot crawl CLI (`backfill`): reads accounts, fetches each feed, writes raw pages and canonical files. See [docs/data_workflow.md](../../docs/data_workflow.md) |
| `bluesky.py` | Canonical record (`PostRecordV2`), account record (`AccountRecordV2`), adapter from feed items, and the flat pipeline view (`to_pipeline_record`) |
| `check_snapshot.py` | Sanity report for a snapshot: counts, empty text, zero engagement, deleted posts (`data/checks/<snapshot>.json`) |
| `schemas/*.schema.json` | JSON Schemas for `post.v2` and `account.v2`, generated from `bluesky.py` by `write_json_schema` |
| `tests/` | Adapter, schema and CLI tests on synthetic fixtures (no network) |

## Data layers

1. **Raw**: the API pages exactly as returned, one file per account (`data/raw/<snapshot>/<handle>.pages.jsonl`). Never edited.
2. **Canonical** (`post.v2`): one `PostRecordV2` per post (`data/canonical/<snapshot>/posts.jsonl`), plus `accounts.jsonl` and `manifest.json`.
3. **Pipeline view**: flat rows from `to_pipeline_record` (`posts_flat.jsonl`), read by cleaning, labels and retrieval.

Downstream code reads only the pipeline view and the canonical fields, never raw API fields.

## Crawl rules

- Accounts come from `data/accounts/<list>.txt`, one handle per line.
- Each feed is read newest first. Posts outside `[SINCE, UNTIL)` are skipped, and reading stops once the window is passed.
- Reposts and replies are skipped. Only original posts are kept.
- `CAP` limits the posts kept per account (default 200). Accounts that hit it are listed in the manifest as `accounts_capped`.
- The crawler refuses to overwrite an existing snapshot name.

## `PostRecordV2` layout

Field names follow the AT Protocol post record. Identity is the DID; handles can change.

| Field | Content |
|---|---|
| `schema_version` | `"post.v2"` |
| `uri`, `cid` | AT-URI of the post (`at://<did>/app.bsky.feed.post/<rkey>`) and its content hash |
| `did`, `handle` | author DID and handle at crawl time |
| `text`, `created_at`, `indexed_at` | post text and timestamps |
| `langs`, `tags`, `links` | language tags, hashtags and external links from the post facets |
| `embed_type`, `quoted_uri` | embed kind (`none`, `images`, `video`, `external`, `record`, `recordWithMedia`) and the quoted post URI if the embed is a quote |
| `metrics` | `like_count`, `repost_count`, `reply_count`, `quote_count`, `bookmark_count` (Bluesky has no view count) |
| `author` | `AuthorInfo`: DID, handle, display name, followers, follows, posts |
| `collection` | `CollectionInfo`: source (`bluesky`), endpoint, `observed_at`, window, cap, adapter version |

Unknown fields are rejected, so a typo cannot silently create a new field.

## Pipeline view (`to_pipeline_record`)

| Field | Derived from |
|---|---|
| `id` | `uri` (AT-URI) |
| `author`, `author_id`, `author_followers` | `author.handle`, `author.did`, `author.followers_count` |
| `created_at`, `observed_at` | `created_at`, `collection.observed_at` (ISO 8601, UTC) |
| `text`, `lang` | `text`; first of `langs` |
| `likes`, `reposts`, `replies`, `quotes`, `bookmarks` | `metrics` |
| `views` | `None` (not available on Bluesky) |
| `is_reply`, `is_retweet`, `in_reply_to_self`, `conversation_id` | `False` / `None` (replies and reposts are filtered out before this step) |
| `is_quote` | `quoted_uri` is set |
| `has_media`, `media_type` | `images` -> `photo`, `video` -> `video`, `recordWithMedia` -> `mixed`, otherwise `none` (`has_media` is `media_type != none`) |
| `has_link` | `links` is not empty |
| `source` | `collection.source` |

## Account annotations (`account.v2`)

`AccountRecordV2` holds one account's list membership, optional annotations (subfield, role, affiliation, provenance) and
screening metrics, keyed by DID. The vocabularies (`Subfield`, `Role`) and the `AccountAnnotations` / `AccountScreening` classes
live in `bluesky.py`. Definitions: [docs/account_annotations.md](../../docs/account_annotations.md).

## Adding a data source

Add a module with an adapter from that source's records to `PostRecordV2`-style fields, keep the pipeline view unchanged, and
write tests on synthetic fixtures only (never real post text).

## Tests

```bash
make test-crawl        # or: cd src/crawl && uv run python -m unittest discover -s tests -t .
```

The tests cover the adapter, metric mapping, facets, quote and external embeds, filters, the flat view, JSON round trips, the
committed schema files, and rejection of unknown fields.
