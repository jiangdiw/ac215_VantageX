# crawl

Collects X posts through Apify and turns them into canonical `post.v1` records.

| File | What |
|---|---|
| `apify_runner.py` | Run an Apify actor with a spending cap; save raw items (JSONL) + run metadata |
| `schema.py` | Canonical record (`PostRecord`) and the flat pipeline view (`to_pipeline_record`) |
| `adapters/` | One module per data source: raw item -> `PostRecord` (`xquik.py` today) |
| `crawl.py` | Snapshot crawl CLI (`make crawl`); see [docs/data_workflow.md](../../docs/data_workflow.md) |
| `schemas/*.schema.json` | JSON Schemas for `post.v1` and `account.v1`, generated from `schema.py` (`python schema.py`) |
| `tests/` | Schema and adapter tests on synthetic fixtures |

## Data layers

1. **Raw**: actor output exactly as returned, plus `run.json` (actor, input, run id, cost). Never edited.
2. **Canonical** (`post.v1`): one `PostRecord` per post, independent of the data source.
3. **Pipeline view**: flat dict from `to_pipeline_record`, read by cleaning / labels / RAG.

Switching data source = add an adapter. Layers 2 and 3 do not change.

## `PostRecord` layout

Mirrors the X API v2 response, with names from the
[X API v2 data dictionary](https://docs.x.com/x-api/fundamentals/data-dictionary).

| Section | Content |
|---|---|
| `schema_version` | `"post.v1"` |
| `data` | v2 Post object: `id`, `text`, `created_at`, `author_id`, `conversation_id`, `in_reply_to_user_id`, `lang`, `public_metrics` (`like_count`, `retweet_count`, `reply_count`, `quote_count`, `bookmark_count`, `impression_count`), `referenced_tweets`, `entities`, `attachments`, `note_tweet`, `edit_history_tweet_ids`, `edit_controls`, ... |
| `includes` | v2 expansions: `users` (author snapshot with `public_metrics.followers_count` etc.), `media`, `places`, `polls`, `tweets` (quoted / retweeted posts) |
| `extensions` | Fields scrapers return that v2 does not: `is_note_tweet`, `retweeted_at`, `previous_public_metrics` (before last edit), `community_note`, `card`, ... |
| `collection` | `source`, `adapter_version`, `observed_at` (when metrics were read), `source_run_id`, `source_query` |
| `vendor_extra` | Raw top-level keys the adapter did not map (also on `User` and `Media`) |

Only ids are required; anything a source does not provide is `None` / empty, never guessed.
Canonical models reject unknown fields, so a typo cannot silently create a new field.

## Pipeline view (`to_pipeline_record`)

| Field | Derived from |
|---|---|
| `id`, `author`, `author_id`, `author_followers` | `data.id`, author `username`, `data.author_id`, author `followers_count` |
| `created_at`, `observed_at` | `data.created_at`, `collection.observed_at` (ISO 8601, UTC) |
| `text`, `lang` | `data.note_tweet.text` if present else `data.text`; `data.lang` |
| `likes`, `reposts`, `replies`, `quotes`, `bookmarks`, `views` | `data.public_metrics` |
| `is_reply`, `is_retweet`, `is_quote` | `data.referenced_tweets` types (`replied_to`, `retweeted`, `quoted`) |
| `in_reply_to_self`, `conversation_id` | reply to the author's own post (thread continuation); `data.conversation_id` |
| `has_media`, `media_type` | attached media types: `none` / `image` / `video` (GIFs count as video) |
| `has_link` | any URL entity pointing outside x.com / twitter.com |
| `source` | `collection.source` |

## Account annotations (`account.v1`)

Subfield, role and affiliation are account-level labels we infer, not data X returns, so they are not stored on posts.
`AccountRecord` in `schema.py` holds them (controlled vocabularies + provenance + screening metrics), one record per account in
`data/accounts/<list>.accounts.jsonl`. `account_fields(row, load_accounts(path))` joins them onto a pipeline row as
`author_subfield`, `author_role`, `author_affiliation`. Definitions: [docs/account_annotations.md](../../docs/account_annotations.md).

## Adding a data source

Create `adapters/<name>.py` with `SOURCE`, `ADAPTER_VERSION` and
`adapt(item, *, observed_at, run_id=None, query=None) -> PostRecord`, register it in
`adapters/__init__.py`, and add tests with synthetic fixtures (never real post text).

## Tests

```bash
make test-crawl        # or: cd src/crawl && uv run python -m unittest discover -s tests -t .
```
