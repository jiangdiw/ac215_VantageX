"""Bluesky adapter tests. Offline: fixtures shaped like app.bsky.feed.getAuthorFeed items."""
import json
import unittest
from datetime import datetime, timezone

import bluesky as bsky

OBSERVED = datetime(2026, 10, 29, tzinfo=timezone.utc)
AUTHOR = {"did": "did:plc:abc123", "handle": "researcher.bsky.social", "displayName": "Researcher"}


def item(text="LLM evals are hard", embed=None, reason=None, reply=None, facets=None, langs=None,
         created="2026-07-01T10:00:00.000Z"):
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
    def adapt(self, it, profile=PROFILE):
        return bsky.adapt(it, observed_at=OBSERVED, endpoint="https://public.api.bsky.app/x",
                          window_start="2026-06-28", window_end="2026-10-29", cap=200, profile=profile)

    def test_core_fields(self):
        rec = self.adapt(item(langs=["en"]))
        self.assertEqual(rec.uri, "at://did:plc:abc123/app.bsky.feed.post/3kxyz")
        self.assertEqual(rec.cid, "bafyreiabc")
        self.assertEqual(rec.did, AUTHOR["did"])
        self.assertEqual(rec.handle, "researcher.bsky.social")
        self.assertEqual(rec.langs, ["en"])
        self.assertEqual(rec.created_at.isoformat(), "2026-07-01T10:00:00+00:00")
        self.assertEqual(rec.indexed_at.year, 2026)

    def test_metrics_map_to_bluesky_names(self):
        m = self.adapt(item()).metrics
        self.assertEqual((m.like_count, m.repost_count, m.reply_count, m.quote_count, m.bookmark_count),
                         (12, 3, 2, 1, 4))

    def test_author_counts_from_profile(self):
        a = self.adapt(item()).author
        self.assertEqual((a.followers_count, a.follows_count, a.posts_count), (1200, 300, 4500))

    def test_profile_for_other_author_is_ignored(self):
        other = dict(PROFILE, did="did:plc:someoneelse")
        self.assertIsNone(self.adapt(item(), profile=other).author.followers_count)

    def test_tags_and_links_from_facets(self):
        facets = [
            {"index": {"byteStart": 0, "byteEnd": 3}, "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": "llm"}]},
            {"index": {"byteStart": 4, "byteEnd": 9}, "features": [{"$type": "app.bsky.richtext.facet#link", "uri": "https://arxiv.org/abs/1"}]},
        ]
        rec = self.adapt(item(facets=facets))
        self.assertEqual(rec.tags, ["llm"])
        self.assertEqual(rec.links, ["https://arxiv.org/abs/1"])

    def test_external_card_adds_link(self):
        embed = {"$type": "app.bsky.embed.external#view", "external": {"uri": "https://github.com/x/y", "title": "repo"}}
        rec = self.adapt(item(embed=embed))
        self.assertEqual(rec.embed_type, "external")
        self.assertIn("https://github.com/x/y", rec.links)

    def test_quote_post_gets_quoted_uri(self):
        embed = {"$type": "app.bsky.embed.record#view",
                 "record": {"$type": "app.bsky.embed.record#viewRecord", "uri": "at://did:plc:zzz/app.bsky.feed.post/9"}}
        rec = self.adapt(item(embed=embed))
        self.assertEqual(rec.embed_type, "record")
        self.assertEqual(rec.quoted_uri, "at://did:plc:zzz/app.bsky.feed.post/9")

    def test_images_embed_has_no_quote(self):
        embed = {"$type": "app.bsky.embed.images#view", "images": []}
        rec = self.adapt(item(embed=embed))
        self.assertEqual(rec.embed_type, "images")
        self.assertIsNone(rec.quoted_uri)

    def test_no_embed(self):
        self.assertEqual(self.adapt(item()).embed_type, "none")

    def test_filters(self):
        self.assertTrue(bsky.is_repost(item(reason={"$type": "app.bsky.feed.defs#reasonRepost"})))
        self.assertTrue(bsky.is_reply(item(reply={"root": {}, "parent": {}})))
        self.assertFalse(bsky.is_repost(item()))
        self.assertFalse(bsky.is_reply(item()))


class FlatViewTests(unittest.TestCase):
    def test_flat_row_keys_match_ingest_columns(self):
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
        rec = bsky.adapt(item(), observed_at=OBSERVED, endpoint="e",
                         window_start="2026-06-28", window_end="2026-10-29", cap=200, profile=PROFILE)
        again = bsky.PostRecordV2.model_validate_json(rec.model_dump_json())
        self.assertEqual(again, rec)


if __name__ == "__main__":
    unittest.main()


class SchemaFileTests(unittest.TestCase):
    """The committed JSON Schema files must match the Python models (no drift)."""

    def test_committed_schemas_match_models(self):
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
        rec = bsky.AccountRecordV2.model_validate({
            "handle": "researcher.bsky.social", "did": "did:plc:abc123", "lists": ["bluesky_50"],
            "annotations": {"subfield": "llm_nlp", "subfield_source": "bio", "role": "professor",
                            "role_source": "bio", "method": "llm_bio_reading", "annotator": "test",
                            "annotated_at": "2026-10-29T00:00:00Z"},
        })
        self.assertEqual(bsky.AccountRecordV2.model_validate_json(rec.to_json()), rec)

    def test_post_v2_rejects_unknown_field(self):
        from pydantic import ValidationError
        rec = bsky.adapt(item(), observed_at=OBSERVED, endpoint="e", window_start="2026-06-28",
                         window_end="2026-10-29", cap=200, profile=PROFILE)
        data = json.loads(rec.model_dump_json())
        data["views"] = 5  # X-only field; must not be accepted by post.v2
        with self.assertRaises(ValidationError):
            bsky.PostRecordV2.model_validate(data)
