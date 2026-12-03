"""Tests for check_snapshot.py: the sanity statistics and the deleted-post check.

Both run offline. The deleted-post check gets its responses from a fake get_json, and the sanity check reads a
small posts_flat.jsonl written to a temporary folder.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bluesky_crawl as bc
import check_snapshot as cs


def uri(n):
    """A fake Bluesky post URI (at://...) ending in `n`."""
    return f"at://did:plc:abc/app.bsky.feed.post/{n}"


def getposts_response(uris):
    """A getPosts response that returns the given URIs (as the API would for posts that still exist)."""
    return {"posts": [{"uri": u} for u in uris]}


class DeletedCheckTests(unittest.TestCase):
    """Isolation tests of deleted_check, with get_json replaced by a fake getPosts server."""

    def test_requests_are_sent_in_batches_of_25(self):
        """Isolation test: the URIs are sent to getPosts in batches of at most BATCH (25) per request.

        Input: 60 URIs, and a fake server that returns every URI it is asked for.
        Expected: three requests with 25, 25 and 10 URIs, and the report counts 60 checked and 0 missing.
        Why: getPosts takes a list of URIs in the query string, so the batch size keeps each request short.
        """
        uris = [uri(n) for n in range(60)]
        calls = []

        def fake_get_json(path, params):
            """Fake getPosts server: records the request and returns every URI it was asked for."""
            calls.append((path, params))
            return getposts_response([v for k, v in params])

        with mock.patch.object(bc, "get_json", side_effect=fake_get_json), mock.patch.object(cs.time, "sleep"):
            report = cs.deleted_check(uris)
        self.assertEqual([len(p) for _, p in calls], [25, 25, 10])
        self.assertEqual((report["checked"], report["missing_count"]), (60, 0))

    def test_reports_the_uris_that_no_longer_come_back(self):
        """Isolation test: URIs that getPosts does not return are reported as missing, in their original order.

        Input: four stored URIs, and a server that returns only the first and third.
        Expected: missing_count is 2 and missing_uris lists the second and fourth URIs.
        Why: these are posts that were deleted, hidden or taken down after the crawl. Bluesky requires them to be removed
        from our data, so the list must be exact.
        """
        uris = [uri(1), uri(2), uri(3), uri(4)]
        with mock.patch.object(bc, "get_json", return_value=getposts_response([uri(1), uri(3)])), \
                mock.patch.object(cs.time, "sleep"):
            report = cs.deleted_check(uris)
        self.assertEqual(report["missing_uris"], [uri(2), uri(4)])
        self.assertEqual((report["checked"], report["missing_count"]), (4, 2))

    def test_request_uses_the_getposts_endpoint_and_uris_parameter(self):
        """Isolation test: each request goes to app.bsky.feed.getPosts with one 'uris' parameter per URI.

        Input: two URIs.
        Expected: the path is /xrpc/app.bsky.feed.getPosts and the parameters are [('uris', uri1), ('uris', uri2)].
        Why: a wrong endpoint or a single comma-joined parameter would make the API return nothing, and every post
        would be reported as deleted.
        """
        with mock.patch.object(bc, "get_json", return_value=getposts_response([uri(1), uri(2)])) as get, \
                mock.patch.object(cs.time, "sleep"):
            cs.deleted_check([uri(1), uri(2)])
        path, params = get.call_args[0]
        self.assertEqual(path, "/xrpc/app.bsky.feed.getPosts")
        self.assertEqual(params, [("uris", uri(1)), ("uris", uri(2))])

    def test_empty_list_makes_no_requests(self):
        """Isolation test: with no stored URIs, nothing is requested and the report is empty.

        Input: an empty list.
        Expected: get_json is never called, and the report shows 0 checked and 0 missing.
        Why: an empty snapshot should not cause an error or a wasted request.
        """
        with mock.patch.object(bc, "get_json") as get:
            report = cs.deleted_check([])
        get.assert_not_called()
        self.assertEqual((report["checked"], report["missing_count"]), (0, 0))


class SanityTests(unittest.TestCase):
    """Unit tests of the sanity statistics on a small posts_flat.jsonl in a temporary folder."""

    def test_counts_match_the_rows(self):
        """Unit test: the sanity report counts empty text, missing language, zero engagement, duplicates and the date range.

        Input: a small posts_flat.jsonl with three rows:
        row 1, author x, English, with likes, a quote and a link, created 2026-10-01;
        row 2, author x, blank text, no language, with media, no engagement, created 2026-10-05;
        row 3, author y, English, no engagement, duplicate id of row 1, and no created_at.
        Expected: posts 3, unique_ids 2, empty_text 1, no_language 1, zero_engagement 2, with_media 1,
        with_link 1, quotes 1, authors 2, posts_per_author min 1 and max 2, first_post 2026-10-01 and
        last_post 2026-10-05 (the row without a date is ignored).
        Why: this is the summary a person reads before pushing a snapshot. Each count must match the data.
        """
        rows = [
            {"id": "a1", "author": "x", "text": "hi", "lang": "en", "likes": 2, "reposts": 0, "replies": 0,
             "quotes": 0, "has_media": False, "has_link": True, "is_quote": True,
             "created_at": "2026-10-01T00:00:00+00:00"},
            {"id": "a2", "author": "x", "text": "  ", "lang": None, "likes": 0, "reposts": 0, "replies": 0,
             "quotes": 0, "has_media": True, "has_link": False, "is_quote": False,
             "created_at": "2026-10-05T00:00:00+00:00"},
            {"id": "a1", "author": "y", "text": "ok", "lang": "en", "likes": 0, "reposts": 0, "replies": 0,
             "quotes": 0, "has_media": False, "has_link": False, "is_quote": False, "created_at": ""},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            can = Path(tmp)
            (can / "posts_flat.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            s = cs.sanity(can)
        self.assertEqual(
            (s["posts"], s["unique_ids"], s["empty_text"], s["no_language"], s["zero_engagement"]),
            (3, 2, 1, 1, 2))
        self.assertEqual((s["with_media"], s["with_link"], s["quotes"]), (1, 1, 1))
        self.assertEqual((s["authors"], s["posts_per_author_min"], s["posts_per_author_max"]), (2, 1, 2))
        self.assertEqual((s["first_post"], s["last_post"]), ("2026-10-01T00:00:00+00:00", "2026-10-05T00:00:00+00:00"))


if __name__ == "__main__":
    unittest.main()
