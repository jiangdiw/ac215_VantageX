"""Bluesky adapter tests. Offline: fixtures shaped like app.bsky.feed.getAuthorFeed items."""
import json
import unittest
from datetime import datetime, timezone

import bluesky as bsky

OBSERVED = datetime(2026, 10, 29, tzinfo=timezone.utc)
AUTHOR = {"did": "did:plc:abc123", "handle": "researcher.bsky.social", "displayName": "Researcher"}


def item(text="LLM evals are hard", embed=None, reason=None, reply=None, facets=None, langs=None,
         created="2026-07-01T10:00:00.000Z"):
    """A getAuthorFeed-style feed item for one fixed post; optional args add embed, reason, reply, facets and langs."""
    record = {"$type": "app.bsky.feed.post", "text": text, "createdAt": created}
    if facets:
        record["facets"] = facets
    if reply:
        record["reply"] = reply
    if langs:
        record["langs"] = langs
    post = {
        "uri": "at://did:plc:abc123/app.bsky.feed.post/3kxyz",
        "cid": "bafyreiabc",
        "author": AUTHOR,
        "record": record,
        "indexedAt": "2026-07-01T10:00:05.123Z",
        "likeCount": 12, "repostCount": 3, "replyCount": 2, "quoteCount": 1, "bookmarkCount": 4,
    }
    if embed:
        post["embed"] = embed
    out = {"post": post}
    if reason:
        out["reason"] = reason
    return out


PROFILE = {"did": AUTHOR["did"], "followersCount": 1200, "followsCount": 300, "postsCount": 4500}


class AdapterTests(unittest.TestCase):
    """Unit tests for the Bluesky adapter: API feed items to post.v2 records."""

    def adapt(self, it, profile=PROFILE):
        """Call bsky.adapt on `it` with fixed observed time, endpoint, window and cap; returns the post.v2 record."""
        return bsky.adapt(it, observed_at=OBSERVED, endpoint="https://public.api.bsky.app/x",
                          window_start="2026-06-28", window_end="2026-10-29", cap=200, profile=profile)

    def test_core_fields(self):
        """Unit test: core post fields are copied from the API item into the record.

        Input: one post in English with a fixed URI, CID, author DID and handle, and a created time
        of 2026-07-01 10:00 UTC.

        Checks: the URI, CID, DID, handle, language list, ISO created time and indexed-time year all
        match the input.

        Why: these fields identify each post and set its date. A wrong mapping here would break
        deduplication and date filtering in every later step, without raising an error.
        """
        rec = self.adapt(item(langs=["en"]))
        self.assertEqual(rec.uri, "at://did:plc:abc123/app.bsky.feed.post/3kxyz")
        self.assertEqual(rec.cid, "bafyreiabc")
        self.assertEqual(rec.did, AUTHOR["did"])
        self.assertEqual(rec.handle, "researcher.bsky.social")
        self.assertEqual(rec.langs, ["en"])
        self.assertEqual(rec.created_at.isoformat(), "2026-07-01T10:00:00+00:00")
        self.assertEqual(rec.indexed_at.year, 2026)

    def test_metrics_map_to_bluesky_names(self):
        """Unit test: Bluesky's count fields become our metric fields with the same values.

        Input: a post with likeCount 12, repostCount 3, replyCount 2, quoteCount 1 and bookmarkCount
        4.

        Checks: the metrics object holds 12, 3, 2, 1 and 4 in the matching fields, in that order.

        Why: the engagement label is computed from these numbers. Two swapped fields would still
        produce plausible labels, so only a test like this would catch it.
        """
        m = self.adapt(item()).metrics
        self.assertEqual((m.like_count, m.repost_count, m.reply_count, m.quote_count, m.bookmark_count),
                         (12, 3, 2, 1, 4))

    def test_author_counts_from_profile(self):
        """Unit test: follower, following and post counts come from the author's profile.

        Input: a post whose author DID matches a profile with 1200 followers, 300 follows and 4500
        posts.

        Checks: all three counts are copied onto the record's author block.

        Why: author size is stored with each post so that later analysis can compare a post with its
        author's usual reach.
        """
        a = self.adapt(item()).author
        self.assertEqual((a.followers_count, a.follows_count, a.posts_count), (1200, 300, 4500))

    def test_profile_for_other_author_is_ignored(self):
        """Unit test: a profile for a different account is never applied to the post's author.

        Input: the same post, but with a profile whose DID is 'did:plc:someoneelse'.

        Checks: followers_count on the author is None, so no counts were borrowed from another
        account.

        Why: when many posts are adapted with one profile lookup, a mismatch would otherwise give
        one author another author's counts.
        """
        other = dict(PROFILE, did="did:plc:someoneelse")
        self.assertIsNone(self.adapt(item(), profile=other).author.followers_count)

    def test_tags_and_links_from_facets(self):
        """Unit test: hashtags and links are read from rich-text facets, not from the plain text.

        Input: a post with two facets. One is a hashtag 'llm' over bytes 0 to 3. The other is a link
        to https://arxiv.org/abs/1 over bytes 4 to 9.

        Checks: tags equal ['llm'] and links equal the arXiv URL.

        Why: Bluesky stores tags and links as byte ranges on the text, so they never appear as plain
        strings. Without reading facets, tags and links would be missing from the data.
        """
        facets = [
            {"index": {"byteStart": 0, "byteEnd": 3}, "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": "llm"}]},
            {"index": {"byteStart": 4, "byteEnd": 9}, "features": [{"$type": "app.bsky.richtext.facet#link", "uri": "https://arxiv.org/abs/1"}]},
        ]
        rec = self.adapt(item(facets=facets))
        self.assertEqual(rec.tags, ["llm"])
        self.assertEqual(rec.links, ["https://arxiv.org/abs/1"])

    def test_external_card_adds_link(self):
        """Unit test: a link card attached to a post is recorded as a link.

        Input: a post with an external embed for https://github.com/x/y (title 'repo').

        Checks: embed_type is 'external' and the card URL is in links.

        Why: a link card is not written into the post text, so without this check the link would be
        lost from the collected data.
        """
        embed = {"$type": "app.bsky.embed.external#view", "external": {"uri": "https://github.com/x/y", "title": "repo"}}
        rec = self.adapt(item(embed=embed))
        self.assertEqual(rec.embed_type, "external")
        self.assertIn("https://github.com/x/y", rec.links)

    def test_quote_post_gets_quoted_uri(self):
        """Unit test: a quote post keeps the URI of the post it quotes.

        Input: a post whose embed is a quote record with URI at://did:plc:zzz/app.bsky.feed.post/9.

        Checks: embed_type is 'record' and quoted_uri equals that URI.

        Why: the quoted post is the context of the quote. Storing its URI lets later steps find it
        again.
        """
        embed = {"$type": "app.bsky.embed.record#view",
                 "record": {"$type": "app.bsky.embed.record#viewRecord", "uri": "at://did:plc:zzz/app.bsky.feed.post/9"}}
        rec = self.adapt(item(embed=embed))
        self.assertEqual(rec.embed_type, "record")
        self.assertEqual(rec.quoted_uri, "at://did:plc:zzz/app.bsky.feed.post/9")

    def test_images_embed_has_no_quote(self):
        """Unit test: an image embed is classified as images and never produces a quoted URI.

        Input: a post with an images embed that contains no images.

        Checks: embed_type is 'images' and quoted_uri is None.

        Why: image embeds and quote embeds are both embed types. If they were mixed up, image posts
        would look like quotes.
        """
        embed = {"$type": "app.bsky.embed.images#view", "images": []}
        rec = self.adapt(item(embed=embed))
        self.assertEqual(rec.embed_type, "images")
        self.assertIsNone(rec.quoted_uri)

    def test_parse_ts_accepts_nanosecond_fractions(self):
        """Unit test: parse_ts reads timestamps with 9 fractional digits, which Bluesky sometimes returns.

        Input: '2026-10-29T12:00:00.123456789Z' (nanoseconds), '2026-10-29T12:00:00Z' (no fraction) and None.
        Expected: the nanosecond value is cut to microseconds (.123456, UTC), the plain value parses to 12:00 UTC,
        and None returns None.
        Why: Python's fromisoformat accepts at most 6 fractional digits. Without the cut, one such post would raise an
        error and stop the crawl. This is the second half of the bug fixed in b738023.
        """
        from datetime import timezone as tz
        ns = bsky.parse_ts("2026-10-29T12:00:00.123456789Z")
        self.assertEqual(ns, datetime(2026, 10, 29, 12, 0, 0, 123456, tzinfo=tz.utc))
        self.assertEqual(bsky.parse_ts("2026-10-29T12:00:00Z"), datetime(2026, 10, 29, 12, tzinfo=tz.utc))
        self.assertIsNone(bsky.parse_ts(None))

    def test_no_embed(self):
        """Unit test: a post with no embed gets embed_type 'none'.

        Input: a plain post with no embed field.

        Checks: embed_type is 'none'.

        Why: downstream code reads embed_type for every post, so the field must always be set rather
        than missing.
        """
        self.assertEqual(self.adapt(item()).embed_type, "none")

    def test_filters(self):
        """Unit test: is_repost and is_reply recognise reposts and replies and let ordinary posts through.

        Input: a repost (reason type reasonRepost), a reply (a record with a reply field), and a
        plain post.

        Checks: the repost is flagged as a repost, the reply as a reply, and the plain post as
        neither.

        Why: the crawler drops reposts and replies with these two functions, so they decide what
        enters the dataset.
        """
        self.assertTrue(bsky.is_repost(item(reason={"$type": "app.bsky.feed.defs#reasonRepost"})))
        self.assertTrue(bsky.is_reply(item(reply={"root": {}, "parent": {}})))
        self.assertFalse(bsky.is_repost(item()))
        self.assertFalse(bsky.is_reply(item()))


class FlatViewTests(unittest.TestCase):
    """Unit tests for the flat ingest row and the JSON round trip of post records."""

    def test_flat_row_keys_match_ingest_columns(self):
        """Unit test: the flat row for ingest has every column that ingest reads, with the right values.

        Input: an English post with 3 reposts, converted by to_pipeline_record.

        Checks: each of the 20 column names ingest reads is present (id, author, author_id,
        author_followers, created_at, observed_at, text, lang, likes, reposts, replies, quotes,
        bookmarks, views, is_reply, is_retweet, is_quote, has_media, has_link, source). reposts is
        3, views is None because X-only, lang is 'en', source is 'bluesky', and the row can be
        dumped to JSON.

        Why: ingest reads posts_flat.jsonl by these exact names. A renamed or missing column would
        break ingest for every post.
        """
        rec = bsky.adapt(item(langs=["en"]), observed_at=OBSERVED, endpoint="e",
                         window_start="2026-06-28", window_end="2026-10-29", cap=200, profile=PROFILE)
        row = bsky.to_pipeline_record(rec)
        for key in ("id", "author", "author_id", "author_followers", "created_at", "observed_at", "text",
                    "lang", "likes", "reposts", "replies", "quotes", "bookmarks", "views", "is_reply",
                    "is_retweet", "is_quote", "has_media", "has_link", "source"):
            self.assertIn(key, row)
        self.assertEqual(row["reposts"], 3)
        self.assertIsNone(row["views"])
        self.assertEqual(row["lang"], "en")
        self.assertEqual(row["source"], "bluesky")
        json.dumps(row)  # must be JSON-serializable

    def test_record_round_trips_through_json(self):
        """Unit test: a post record survives a JSON round trip unchanged.

        Input: a plain post record.

        Checks: dumping it with model_dump_json and parsing it back with
        PostRecordV2.model_validate_json gives an equal object.

        Why: the crawl writes records as JSON and later steps read them back. A field that does not
        survive this trip would be lost without any error.
        """
        rec = bsky.adapt(item(), observed_at=OBSERVED, endpoint="e",
                         window_start="2026-06-28", window_end="2026-10-29", cap=200, profile=PROFILE)
        again = bsky.PostRecordV2.model_validate_json(rec.model_dump_json())
        self.assertEqual(again, rec)


if __name__ == "__main__":
    unittest.main()


class SchemaFileTests(unittest.TestCase):
    """Unit tests: the committed JSON Schema files must match the Python models (no drift), and the v2 models stay strict."""

    def test_committed_schemas_match_models(self):
        """Unit test: the committed JSON Schema files match the schemas generated from the Python models.

        Method: write fresh schemas for post.v2 and account.v2 to a temporary folder with
        write_json_schema, then compare each one with the file under schemas/.

        Checks: the two JSON documents are equal. A failure means a model was changed without
        regenerating the files.

        Fix on failure: run `python bluesky.py` in src/crawl and commit the updated schema files.

        Why: the schema files are the public contract for the data. CLAUDE.md requires them to match
        the models.
        """
        import json
        import tempfile
        from pathlib import Path

        import bluesky as bsky_mod

        with tempfile.TemporaryDirectory() as tmp:
            written = bsky_mod.write_json_schema(Path(tmp))
            committed = Path(bsky_mod.__file__).resolve().parent / "schemas"
            for path in written:
                fresh = json.loads(path.read_text(encoding="utf-8"))
                on_disk = json.loads((committed / path.name).read_text(encoding="utf-8"))
                self.assertEqual(fresh, on_disk, f"{path.name} is out of date: rerun `python bluesky.py`")

    def test_account_v2_round_trip(self):
        """Unit test: an account record with annotations survives a JSON round trip unchanged.

        Input: an account with handle, DID, a list name ('bluesky_50') and an annotation block
        (subfield, role, method, annotator and time).

        Checks: to_json followed by AccountRecordV2.model_validate_json gives an equal object.

        Why: annotations are written by a separate labelling step and read back later. This checks
        that the fields and their controlled values are kept intact.
        """
        rec = bsky.AccountRecordV2.model_validate({
            "handle": "researcher.bsky.social", "did": "did:plc:abc123", "lists": ["bluesky_50"],
            "annotations": {"subfield": "llm_nlp", "subfield_source": "bio", "role": "professor",
                            "role_source": "bio", "method": "llm_bio_reading", "annotator": "test",
                            "annotated_at": "2026-10-29T00:00:00Z"},
        })
        self.assertEqual(bsky.AccountRecordV2.model_validate_json(rec.to_json()), rec)

    def test_post_v2_rejects_unknown_field(self):
        """Unit test: post.v2 rejects a field that it does not define.

        Input: a valid serialised post with an extra field 'views': 5, which exists only on X.

        Checks: PostRecordV2.model_validate raises ValidationError.

        Why: the schema is strict, so source-specific fields cannot leak into the canonical data.
        Downstream code is written against the canonical schema only.
        """
        from pydantic import ValidationError
        rec = bsky.adapt(item(), observed_at=OBSERVED, endpoint="e", window_start="2026-06-28",
                         window_end="2026-10-29", cap=200, profile=PROFILE)
        data = json.loads(rec.model_dump_json())
        data["views"] = 5  # X-only field; must not be accepted by post.v2
        with self.assertRaises(ValidationError):
            bsky.PostRecordV2.model_validate(data)
