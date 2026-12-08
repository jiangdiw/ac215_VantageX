"""Tests for fetch_posts in bluesky_crawl.py: paging, filtering and the per-account cap.

No network: get_json is replaced by a fake that returns prepared pages in order, and time.sleep is
replaced so the tests do not wait between requests.
"""
import io
import json
import unittest
from datetime import datetime, timezone
from unittest import mock

import bluesky_crawl as bc

SINCE = datetime(2026, 10, 28, tzinfo=timezone.utc)
UNTIL = datetime(2026, 10, 31, tzinfo=timezone.utc)
REPOST = {"$type": "app.bsky.feed.defs#reasonRepost"}


def feed_item(created, text="a post about LLM evals", repost=False, reply=None, no_time=False):
    """One item of an app.bsky.feed.getAuthorFeed response, with a createdAt of `created` (ISO string).

    repost=True adds the reasonRepost marker; reply sets a reply field on the record; no_time drops createdAt.
    """
    record = {"$type": "app.bsky.feed.post", "text": text}
    if not no_time:
        record["createdAt"] = created
    if reply:
        record["reply"] = {"parent": {}}
    item = {"post": {"uri": f"at://did:plc:abc/app.bsky.feed.post/{abs(hash((created, text, repost)))}",
                     "record": record}}
    if repost:
        item["reason"] = REPOST
    return item


def run(pages, cap=100, pages_out=None):
    """Call fetch_posts with the given list of pages. Returns (kept items, number of requests, raw page log)."""
    responses = list(pages)
    calls = []

    def fake_get_json(path, params):
        """Fake get_json: records the request and returns the next canned page."""
        calls.append((path, dict(params)))
        return responses.pop(0)

    out = pages_out if pages_out is not None else io.StringIO()
    with mock.patch.object(bc, "get_json", side_effect=fake_get_json), mock.patch.object(bc.time, "sleep"):
        kept = bc.fetch_posts("researcher.bsky.social", SINCE, UNTIL, cap, out)
    return kept, len(calls), out


class PagingTests(unittest.TestCase):
    """Isolation tests of fetch_posts paging, with get_json replaced by a fake."""

    def test_old_repost_does_not_stop_paging(self):
        """Isolation test: a repost older than the window must not end the crawl, because the next page still has posts in the window.

        Input: page 1 holds a repost whose createdAt (2026-05-01, before SINCE) is the original post's date,
        followed by an original post inside the window, and has a cursor. Page 2 holds one more original post
        inside the window and no cursor.
        Expected: both original posts are kept, and two requests are made.
        Why: this is the bug fixed in b738023. Before the fix the old repost ended the crawl, and every post on
        page 2 was lost (one account lost all 23 of its posts this way).
        """
        page1 = {"feed": [feed_item("2026-05-01T09:00:00.000Z", repost=True),
                          feed_item("2026-10-30T09:00:00.000Z", text="first original")],
                 "cursor": "c2"}
        page2 = {"feed": [feed_item("2026-10-29T09:00:00.000Z", text="second original")]}
        kept, requests, _ = run([page1, page2])
        self.assertEqual(sorted(i["post"]["record"]["text"] for i in kept), ["first original", "second original"])
        self.assertEqual(requests, 2)

    def test_stops_at_the_first_post_older_than_the_window(self):
        """Isolation test: once an original post is older than SINCE, paging stops and older items are not read.

        Input: page 1 has a post newer than UNTIL (skipped), a post inside the window (kept), and a post older
        than SINCE (stop). It also has a cursor, and page 2 would contain another post inside the window.
        Expected: only the in-window post is kept and only one request is made.
        Why: without a stop, every crawl would read the whole account history back to the first post.
        """
        page1 = {"feed": [feed_item("2026-11-01T09:00:00.000Z", text="too new"),
                          feed_item("2026-10-29T09:00:00.000Z", text="in window"),
                          feed_item("2026-10-20T09:00:00.000Z", text="too old"),
                          ],
                 "cursor": "c2"}
        page2 = {"feed": [feed_item("2026-10-29T08:00:00.000Z", text="never read")]}
        kept, requests, _ = run([page1, page2])
        self.assertEqual([i["post"]["record"]["text"] for i in kept], ["in window"])
        self.assertEqual(requests, 1)

    def test_stops_when_there_is_no_cursor(self):
        """Isolation test: a page without a cursor is the last page, so no second request is made.

        Input: one page with one in-window post and no cursor.
        Expected: one post is kept and one request is made.
        Why: without this check the crawl would request empty pages forever.
        """
        kept, requests, _ = run([{"feed": [feed_item("2026-10-29T09:00:00.000Z")]}])
        self.assertEqual(len(kept), 1)
        self.assertEqual(requests, 1)

    def test_max_pages_limit_ends_the_crawl(self):
        """Isolation test: the crawl stops after MAX_PAGES_PER_ACCOUNT pages even when the server keeps returning cursors.

        Input: a server that returns an in-window post and a cursor on every request, with the limit patched to 2.
        Expected: exactly two requests, and two posts kept.
        Why: this is the safety limit for an account with an unusually long feed or a server that loops.
        """
        pages = [{"feed": [feed_item("2026-10-29T09:00:00.000Z", text=f"post {n}")], "cursor": f"c{n}"}
                 for n in range(5)]
        with mock.patch.object(bc, "MAX_PAGES_PER_ACCOUNT", 2):
            kept, requests, _ = run(pages)
        self.assertEqual(requests, 2)
        self.assertEqual(len(kept), 2)


class FilterTests(unittest.TestCase):
    """Isolation tests of which items fetch_posts keeps, with get_json replaced by a fake."""

    def test_replies_and_reposts_are_not_kept(self):
        """Isolation test: only original posts are kept, so replies and reposts inside the window are dropped.

        Input: one original post, one reply, and one repost, all inside the window.
        Expected: only the original post is kept.
        Why: the crawl covers original posts only, so that the data reflects what each researcher wrote.
        """
        page = {"feed": [feed_item("2026-10-29T09:00:00.000Z", text="original"),
                         feed_item("2026-10-29T10:00:00.000Z", text="a reply", reply=True),
                         feed_item("2026-10-29T11:00:00.000Z", text="a repost", repost=True)]}
        kept, _, _ = run([page])
        self.assertEqual([i["post"]["record"]["text"] for i in kept], ["original"])

    def test_item_without_created_time_is_skipped(self):
        """Isolation test: a post with no createdAt is skipped without ending the crawl.

        Input: a post with no createdAt, followed by an in-window post.
        Expected: only the post with a time is kept.
        Why: a missing timestamp cannot be placed in the window, and it should not stop the crawl either.
        """
        page = {"feed": [feed_item("", no_time=True, text="no time"),
                         feed_item("2026-10-29T09:00:00.000Z", text="with time")]}
        kept, _, _ = run([page])
        self.assertEqual([i["post"]["record"]["text"] for i in kept], ["with time"])


class CapAndLogTests(unittest.TestCase):
    """Isolation tests of the per-account cap and the raw page log, with get_json replaced by a fake."""

    def test_cap_stops_collection_at_the_limit(self):
        """Isolation test: collection stops once `cap` posts are kept, even if more posts are available.

        Input: one page with five in-window posts and a cursor, and cap = 3.
        Expected: exactly three posts are kept, and no second request is made.
        Why: the cap keeps one very active account from filling the snapshot.
        """
        page = {"feed": [feed_item("2026-10-29T09:00:00.000Z", text=f"post {n}") for n in range(5)],
                "cursor": "c2"}
        kept, requests, _ = run([page], cap=3)
        self.assertEqual(len(kept), 3)
        self.assertEqual(requests, 1)

    def test_every_raw_page_is_written_to_the_log(self):
        """Isolation test: each page received from the API is written to the raw log as one JSON line.

        Input: two pages, the first with a cursor.
        Expected: the log has two lines, and each line is the page exactly as returned.
        Why: the raw pages are kept so that the crawl can be checked or replayed later without calling the API again.
        """
        page1 = {"feed": [feed_item("2026-10-30T09:00:00.000Z")], "cursor": "c2"}
        page2 = {"feed": [feed_item("2026-10-29T09:00:00.000Z")]}
        _, _, out = run([page1, page2])
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0]), page1)
        self.assertEqual(json.loads(lines[1]), page2)


if __name__ == "__main__":
    unittest.main()
