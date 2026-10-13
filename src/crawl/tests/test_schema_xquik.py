"""Tests for the canonical post schema and the xquik adapter (synthetic fixtures only).

Run from src/crawl:  uv run python -m unittest discover -s tests -t .
"""
import copy
import json
import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from adapters import xquik
from schema import JSON_SCHEMA_PATH, Post, PostRecord, to_pipeline_record

OBSERVED = datetime(2026, 10, 12, 23, 0, tzinfo=timezone.utc)

AUTHOR = {
    "id": "100", "username": "test_researcher", "name": "Test Researcher", "followers": 12345,
    "following": 321, "statusesCount": 4000, "favouritesCount": 9000, "mediaCount": 50,
    "description": "PhD student, ML", "location": "Boston", "createdAt": "Tue Oct 04 00:17:51 +0000 2016",
    "isBlueVerified": True, "verified": False, "pinnedTweetIds": ["900"], "profilePicture": "https://img/p.jpg",
    "parodyCommentaryFanLabel": "None", "profileImageShape": "Circle",
}
OTHER = {"id": "200", "username": "other_person", "name": "Other", "followers": 500}

BASE = {
    "id": "1000", "type": "tweet", "url": "https://x.com/test_researcher/status/1000",
    "text": "New paper on #RLHF with @other_person https://t.co/abc https://t.co/img",
    "createdAt": "Sun Oct 11 01:34:30 +0000 2026", "lang": "en", "author": AUTHOR,
    "conversationId": "1000", "likeCount": 40, "retweetCount": 5, "replyCount": 3, "quoteCount": 1,
    "bookmarkCount": 7, "viewCount": 2500, "isReply": False, "isRetweet": False, "isQuoteStatus": False,
    "isPinned": False, "isNoteTweet": False, "displayTextRange": [0, 70],
    "edit": {"editableUntilMsecs": "1791424581000", "editTweetIds": ["1000"]},
    "source": '<a href="https://mobile.twitter.com" rel="nofollow">Twitter Web App</a>',
    "entities": {
        "hashtags": [{"indices": [13, 18], "text": "RLHF"}],
        "user_mentions": [{"id_str": "200", "indices": [24, 37], "name": "Other", "screen_name": "other_person"}],
        "urls": [{"url": "https://t.co/abc", "expanded_url": "https://arxiv.org/abs/2601.00001",
                  "display_url": "arxiv.org/abs/2601.00001", "indices": [38, 54]}],
    },
    "media": [{"mediaKey": "3_555", "type": "photo", "mediaUrl": "https://pbs.twimg.com/media/x.jpg",
               "height": 800, "width": 1200, "altText": "a plot", "url": "https://t.co/img", "indices": [55, 70]}],
}


def adapt(item):
    return xquik.adapt(item, observed_at=OBSERVED, run_id="run-1")


class TestXquikAdapter(unittest.TestCase):
    def test_original_post_maps_to_x_api_v2_fields(self):
        rec = adapt(BASE)
        d = rec.data
        self.assertEqual(d.id, "1000")
        self.assertEqual(d.author_id, "100")
        self.assertEqual(d.created_at, datetime(2026, 10, 11, 1, 34, 30, tzinfo=timezone.utc))
        self.assertEqual(d.source, "Twitter Web App")
        self.assertEqual(d.public_metrics.like_count, 40)
        self.assertEqual(d.public_metrics.impression_count, 2500)
        self.assertEqual(d.entities.hashtags[0].tag, "RLHF")
        self.assertEqual(d.entities.mentions[0].username, "other_person")
        self.assertEqual(d.entities.urls[0].expanded_url, "https://arxiv.org/abs/2601.00001")
        self.assertEqual(d.attachments.media_keys, ["3_555"])
        self.assertEqual(d.edit_history_tweet_ids, ["1000"])
        self.assertEqual(d.media_metadata, [{"media_key": "3_555", "alt_text": "a plot"}])
        self.assertEqual(rec.author.public_metrics.followers_count, 12345)
        self.assertEqual(rec.author.pinned_tweet_id, "900")
        self.assertFalse(rec.author.parody)
        self.assertEqual(rec.includes.media[0].url, "https://pbs.twimg.com/media/x.jpg")
        self.assertEqual(rec.collection.source, xquik.SOURCE)
        self.assertEqual(rec.vendor_extra, {"type": "tweet"})

    def test_pipeline_record_flags(self):
        row = to_pipeline_record(adapt(BASE))
        self.assertEqual(row["author"], "test_researcher")
        self.assertEqual(row["author_followers"], 12345)
        self.assertEqual(row["media_type"], "image")
        self.assertTrue(row["has_media"])
        self.assertTrue(row["has_link"])
        self.assertFalse(row["is_reply"] or row["is_retweet"] or row["is_quote"])
        self.assertEqual(row["observed_at"], OBSERVED.isoformat())

    def test_self_reply_is_thread_continuation(self):
        item = {**BASE, "id": "1001", "isReply": True, "inReplyToId": "1000", "inReplyToUserId": "100",
                "inReplyToUsername": "test_researcher"}
        rec = adapt(item)
        self.assertIn(("replied_to", "1000"), [(r.type, r.id) for r in rec.data.referenced_tweets])
        row = to_pipeline_record(rec)
        self.assertTrue(row["is_reply"])
        self.assertTrue(row["in_reply_to_self"])

    def test_quote_includes_quoted_post_and_its_author(self):
        quoted = {"id": "2000", "text": "original claim", "createdAt": "Sat Oct 10 10:00:00 +0000 2026",
                  "author": OTHER, "likeCount": 99}
        item = {**BASE, "id": "1002", "isQuoteStatus": True, "quotedTweetId": "2000", "quoted_tweet": quoted,
                "media": [], "entities": {"urls": [{"url": "https://t.co/q",
                                                    "expanded_url": "https://twitter.com/other_person/status/2000"}]}}
        rec = adapt(item)
        row = to_pipeline_record(rec)
        self.assertTrue(row["is_quote"])
        self.assertFalse(row["has_link"])  # link to another X post is not an external link
        self.assertEqual([t.id for t in rec.includes.tweets], ["2000"])
        self.assertEqual({u.id for u in rec.includes.users}, {"100", "200"})
        self.assertEqual(rec.includes.tweets[0].public_metrics.like_count, 99)

    def test_retweet_points_to_original(self):
        original = {"id": "3000", "text": "their post", "createdAt": "Fri Oct 09 09:00:00 +0000 2026", "author": OTHER}
        item = {**BASE, "id": "1003", "text": "RT @other_person: their post", "isRetweet": True,
                "retweeted_tweet": original, "retweetedAt": "2026-10-11T02:00:00.000Z"}
        rec = adapt(item)
        self.assertTrue(to_pipeline_record(rec)["is_retweet"])
        self.assertEqual(rec.data.referenced_tweets[0].id, "3000")
        self.assertEqual(rec.extensions.retweeted_at, datetime(2026, 10, 11, 2, 0, tzinfo=timezone.utc))

    def test_long_post_edits_and_previous_metrics(self):
        long_text = "x" * 600
        item = {**BASE, "id": "1004", "text": long_text, "isNoteTweet": True,
                "noteTweet": {"id": "n1", "noteId": "1004", "text": long_text, "isExpandable": True},
                "previousCounts": {"likeCount": 3, "retweetCount": 0, "replyCount": 0, "quoteCount": 0, "bookmarkCount": 0},
                "edit": {"editTweetIds": ["999", "1004"], "initialTweetId": "999"}}
        rec = adapt(item)
        self.assertEqual(to_pipeline_record(rec)["text"], long_text)
        self.assertEqual(rec.data.edit_history_tweet_ids, ["999", "1004"])
        self.assertEqual(rec.extensions.previous_public_metrics.like_count, 3)
        self.assertTrue(rec.extensions.is_note_tweet)

    def test_poll_card(self):
        card = {"name": "poll2choice_text_only", "bindingValues": {
            "choice1_label": "Yes", "choice1_count": "10", "choice2_label": "No", "choice2_count": "4",
            "duration_minutes": "1440", "end_datetime_utc": "2026-07-17T23:05:48Z", "counts_are_final": True}}
        rec = adapt({**BASE, "id": "1005", "card": card})
        poll = rec.includes.polls[0]
        self.assertEqual([(o.label, o.votes) for o in poll.options], [("Yes", 10), ("No", 4)])
        self.assertEqual(poll.voting_status, "closed")
        self.assertEqual(rec.extensions.card, card)

    def test_unmapped_keys_are_kept(self):
        item = copy.deepcopy(BASE)
        item["someNewField"] = {"a": 1}
        item["author"]["someNewUserField"] = 5
        rec = adapt(item)
        self.assertEqual(rec.vendor_extra["someNewField"], {"a": 1})
        self.assertEqual(rec.author.vendor_extra["someNewUserField"], 5)

    def test_json_round_trip(self):
        rec = adapt(BASE)
        again = PostRecord.model_validate_json(rec.to_json())
        self.assertEqual(again, rec)


class TestSchema(unittest.TestCase):
    def test_canonical_models_reject_unknown_fields(self):
        with self.assertRaises(ValidationError):
            Post(id="1", likes=3)

    def test_json_schema_file_is_current(self):
        committed = json.loads(JSON_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(committed, PostRecord.model_json_schema(), "run `python schema.py` to regenerate")


if __name__ == "__main__":
    unittest.main()
