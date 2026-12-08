import os
import unittest
from datetime import date
from unittest import mock

from collect import common, config
from collect.runner import AbortSource
from collect.sources import arxiv, bluesky, github, hackernews, huggingface
from tests.helpers import HttpTestCase, ok

NS = ('xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/" '
      'xmlns:arxiv="http://arxiv.org/schemas/atom"')


def atom(ids, total, error=False):
    """Build an arXiv Atom feed (bytes) with one entry per id and the given totalResults, or arXiv's error entry."""
    entries = "".join(
        f'<entry><id>http://arxiv.org/abs/{i}v2</id><title> Title\n {i} </title><summary>Sum {i}</summary>'
        f'<published>2026-10-01T12:00:00Z</published><updated>2026-10-02T12:00:00Z</updated>'
        f'<category term="cs.CL"/><category term="cs.LG"/><arxiv:primary_category term="cs.CL"/></entry>'
        for i in ids)
    if error:
        entries = '<entry><id>http://arxiv.org/api/errors</id><summary>bad query</summary></entry>'
    return f'<feed {NS}><opensearch:totalResults>{total}</opensearch:totalResults>{entries}</feed>'.encode()


class ArxivTests(HttpTestCase):
    """Unit (parsing, planning) and Isolation (pagination over fake HTTP) tests of the arXiv collector."""
    def test_parse_feed(self):
        """Unit test: parse_feed strips the version suffix (v2) from the id, collapses title whitespace and sorts the category tags.
        Why: the id without version is the dedupe key; keeping "v2" would split one paper into several items.
        """
        items, total = arxiv.parse_feed(atom(["2610.00001"], 1), "obs", "cs.CL")
        self.assertEqual(total, 1)
        self.assertEqual((items[0]["item_id"], items[0]["title"], items[0]["tags"]), ("2610.00001", "Title 2610.00001", ["cs.CL", "cs.LG"]))

    def test_error_entry_raises(self):
        """Unit test: parse_feed raises RuntimeError for an Atom feed whose only entry is arXiv's /api/errors entry.
        Why: arXiv reports bad queries as a normal feed entry; without this the error would be stored as a paper.
        """
        with self.assertRaises(RuntimeError):
            arxiv.parse_feed(atom([], 0, error=True), "obs")

    def test_pagination(self):
        """Isolation test: fetch_window reads 450 results in 3 pages of 200 from a fake arXiv API.
        The query spans 20261001 to 202610072359 (end day exclusive).
        Why: guards against losing pages and against an off-by-one day that double-counts papers in adjacent windows.
        """
        def handler(url, params, *_):
            """Fake arXiv API: 450 results served in pages of PAGE_SIZE, starting at params['start']."""
            start = params["start"]
            n = min(arxiv.PAGE_SIZE, 450 - start)
            return ok(atom([f"2610.{start + k:05d}" for k in range(n)], 450))
        fake = self.serve(handler)
        items, meta = arxiv.fetch_window("cs.CL", date(2026, 10, 1), date(2026, 10, 8))
        self.assertEqual((len(items), meta["requests"]), (450, 3))
        self.assertIn("20261001", fake.calls[0][1]["search_query"])
        self.assertIn("202610072359", fake.calls[0][1]["search_query"])  # end day is exclusive

    def test_empty_page_before_total_is_an_error(self):
        """Isolation test: fetch_window raises RuntimeError on an empty page while fewer than totalResults items were read.
        Why: arXiv sometimes returns empty pages; failing the chunk makes it retry instead of saving partial data.
        """
        self.serve(lambda *a: ok(atom([], 450)))
        with self.assertRaises(RuntimeError):
            arxiv.fetch_window("cs.CL", date(2026, 10, 1), date(2026, 10, 8))

    def test_plan(self):
        """Unit test: arxiv.plan makes 2 weekly windows per category for a 14-day backfill and one window per category for daily.
        Why: checks the chunk layout that decides how many requests and files a run produces.
        """
        self.assertEqual(len(arxiv.plan("backfill", date(2026, 1, 1), date(2026, 1, 15))), 2 * len(config.ARXIV_CATEGORIES))
        self.assertEqual(len(arxiv.plan("daily", date(2026, 1, 1), date(2026, 1, 4))), len(config.ARXIV_CATEGORIES))


class HackerNewsTests(HttpTestCase):
    """Isolation (AI filter, range splitting over fake HTTP) and Unit (planning) tests of the Hacker News collector (Algolia API)."""
    def test_filters_non_ai_and_splits_big_ranges(self):
        """Isolation test: fetch_window splits a day with 1500 hits into half-days and keeps only the AI story of each half.
        1500 hits is over Algolia's 1000-hit limit.
        Why: Algolia silently truncates at 1000 hits, and non-AI stories ("Gardening tips") must not enter the data.
        """
        def handler(url, params, *_):
            """Fake Algolia API: reports 1500 hits for ranges over 12 h; smaller ranges get one AI and one non-AI story."""
            parts = params["numericFilters"].split(",")
            a = int(parts[0].split(">=")[1]); b = int(parts[1].split("<")[1])
            hits = [] if b - a > 43200 else [
                {"objectID": f"{a}1", "title": "Show HN: my LLM tool", "url": "http://x", "created_at_i": a + 5, "points": 50, "num_comments": 3},
                {"objectID": f"{a}2", "title": "Gardening tips", "url": "http://y", "created_at_i": a + 6, "points": 99, "num_comments": 1}]
            return ok({"nbHits": 1500 if b - a > 43200 else 2, "hits": hits})
        self.serve(handler)
        items, stats = hackernews.fetch_window(date(2026, 10, 1), date(2026, 10, 2))
        self.assertEqual(len(items), 2)  # one AI story in each half-day
        self.assertEqual((stats["candidates"], stats["kept"]), (4, 2))
        self.assertEqual(items[0]["metrics"], {"points": 50, "comments": 3})
        self.assertEqual(items[0]["extra"]["discussion_url"].split("=")[0], "https://news.ycombinator.com/item?id")

    def test_plan_is_daily(self):
        """Unit test: hackernews.plan makes one chunk per day (7 chunks for 7 days).
        Why: one-day chunks keep each request under Algolia's hit limit and make reruns cheap.
        """
        self.assertEqual(len(hackernews.plan("daily", date(2026, 10, 1), date(2026, 10, 8))), 7)


class GitHubTests(HttpTestCase):
    """Isolation (window splitting, pagination, query over fake HTTP) and Unit (pacing) tests of the GitHub collector."""

    @staticmethod
    def repo(n):
        """Build a fake GitHub search result repo `o/r<n>` with n stars."""
        return {"full_name": f"o/r{n}", "html_url": f"https://github.com/o/r{n}", "description": "d",
                "created_at": "2026-10-01T00:00:00Z", "pushed_at": "2026-10-02T00:00:00Z", "topics": ["llm"],
                "stargazers_count": n, "forks_count": 1, "open_issues_count": 0, "language": "Python"}

    def test_splits_when_over_1000_and_paginates(self):
        """Isolation test: fetch_window splits a window reporting over 1000 repos until each part fits, and pages each part.
        Each part is paged as 100 + 50 repos.
        Why: the search API returns at most 1000 results per query, so big windows would lose repos.
        """
        def handler(url, params, *_):
            """Fake GitHub search: 1500 hits for windows of 3+ days; smaller windows page 100 then 50 repos."""
            rng = params["q"].split("created:")[1]
            a, b = rng.split("..")
            from datetime import datetime
            span = (datetime.fromisoformat(b.replace("Z", "")) - datetime.fromisoformat(a.replace("Z", ""))).days
            if span >= 3:
                return ok({"total_count": 1500, "items": [self.repo(1)]})
            page = params["page"]
            rows = [self.repo(100 * page + k) for k in range(100 if page == 1 else 50)]
            return ok({"total_count": 150, "incomplete_results": False, "items": rows})
        self.serve(handler)
        os.environ["GITHUB_TOKEN"] = "t"
        items, meta = github.fetch_window("llm", date(2026, 10, 1), date(2026, 10, 8))
        self.assertGreater(meta["requests"], 4)
        self.assertEqual(len(items) % 150, 0)
        self.assertEqual(items[0]["metrics"]["forks"], 1)
        self.assertTrue(meta["authenticated"])

    def test_query_has_topic_and_exclusive_end(self):
        """Isolation test: the search query sent to a fake GitHub API contains topic:rag and an end-exclusive created range.
        The range is created:2026-10-01T00:00:00Z..2026-10-07T23:59:59Z.
        Why: the end day must be exclusive so adjacent weekly windows do not overlap.
        """
        fake = self.serve(lambda *a: ok({"total_count": 0, "items": []}))
        github.fetch_window("rag", date(2026, 10, 1), date(2026, 10, 8))
        q = fake.calls[0][1]["q"]
        self.assertIn("topic:rag", q)
        self.assertIn("created:2026-10-01T00:00:00Z..2026-10-07T23:59:59Z", q)

    def test_slower_without_token(self):
        """Unit test: github._interval is over 5 s without GITHUB_TOKEN and under 3 s with one.
        Why: the anonymous search limit is 10 requests/min (30 with a token); going faster gets the job blocked.
        """
        self.assertGreater(github._interval(), 5)
        os.environ["GITHUB_TOKEN"] = "t"
        self.assertLess(github._interval(), 3)


class HuggingFaceTests(HttpTestCase):
    """Isolation (listing walk, filters, expand fallback, trending, Daily Papers over fake HTTP) and Unit (planning) tests of Hugging Face."""

    @staticmethod
    def row(i, created, likes=5, downloads=0):
        """Build a fake Hugging Face listing row `org/m<i>` with the given creation time, likes and downloads."""
        return {"id": f"org/m{i}", "createdAt": created, "likes": likes, "downloads": downloads, "tags": ["x"], "pipeline_tag": "text-generation"}

    def handler(self, url, params, *_):
        """Fake Hub listing: first page (with params) has m1, m2 and a next link; the second page has m3 and old m4."""
        if params:  # first page
            return ok([self.row(1, "2026-10-30T10:00:00Z"), self.row(2, "2026-10-29T10:00:00Z", likes=0, downloads=0)],
                      {"link": '<https://huggingface.co/api/models?cursor=abc>; rel="next"'})
        return ok([self.row(3, "2026-10-28T10:00:00Z", likes=0, downloads=900), self.row(4, "2026-10-01T10:00:00Z")])

    def test_walks_pages_until_start_and_filters_notable(self):
        """Isolation test: fetch_new follows the next-page link, stops at an item older than start, and keeps only items with traction.
        Traction means likes or downloads.
        Why: backfill must stop early instead of walking the whole Hub, and skip the many zero-traction uploads.
        """
        self.serve(self.handler)
        items, stats = huggingface.fetch_new("models", date(2026, 10, 20), date(2026, 11, 1), notable_only=True, cap=None)
        self.assertEqual([i["item_id"] for i in items], ["org/m1", "org/m3"])  # m2 has no traction, m4 is too old
        self.assertEqual(stats["requests"], 2)
        self.assertEqual(items[0]["url"], "https://huggingface.co/org/m1")

    def test_daily_keeps_everything_new_and_respects_cap(self):
        """Isolation test: with notable_only=False fetch_new keeps every new item, but cap=2 stops after 2 items and sets the capped flag.
        The flag is stats["capped"].
        Why: daily runs keep all new items but must stay bounded, and capping must be visible in the run report.
        """
        self.serve(self.handler)
        items, stats = huggingface.fetch_new("models", date(2026, 10, 20), date(2026, 11, 1), notable_only=False, cap=2)
        self.assertEqual(len(items), 2)
        self.assertTrue(stats["capped"])

    def test_falls_back_when_expand_rejected(self):
        """Isolation test: if the listing rejects expand[] with HTTP 400, fetch_new retries without it.
        Datasets get kind "dataset" and a /datasets/ URL.
        Why: the Hub API may reject expand; the collector should degrade gracefully instead of failing the chunk.
        """
        def handler(url, params, *_):
            """Fake Hub listing: HTTP 400 when expand[] is requested, otherwise one row."""
            if "expand[]" in params:
                return common.HttpError(400, url)
            return ok([self.row(1, "2026-10-30T10:00:00Z")])
        self.serve(handler)
        items, stats = huggingface.fetch_new("datasets", date(2026, 10, 20), date(2026, 11, 1), notable_only=False, cap=None)
        self.assertEqual((len(items), stats["expand"]), (1, False))
        self.assertEqual(items[0]["kind"], "dataset")
        self.assertTrue(items[0]["url"].startswith("https://huggingface.co/datasets/"))

    def test_trending_has_rank(self):
        """Isolation test: fetch_trending stores each item's 1-based position as extra.trending_rank.
        Why: the trending position is the signal for that listing and is not otherwise kept in the item.
        """
        self.serve(lambda *a: ok([self.row(i, "2026-10-30T10:00:00Z") for i in range(5)]))
        items, _ = huggingface.fetch_trending("spaces")
        self.assertEqual([i["extra"]["trending_rank"] for i in items][:3], [1, 2, 3])

    def test_daily_papers(self):
        """Isolation test: fetch_papers turns a Daily Papers entry into an item with upvotes and comments.
        An entry without a paper id is skipped.
        Why: malformed feed entries must be skipped instead of crashing the chunk.
        """
        self.serve(lambda *a: ok([{"paper": {"id": "2610.00001", "title": "P", "summary": "S", "publishedAt": "2026-10-30T01:00:00.000Z", "upvotes": 12}, "numComments": 2},
                                  {"nothing": 1}]))
        items, _ = huggingface.fetch_papers(date(2026, 10, 30))
        self.assertEqual((len(items), items[0]["metrics"]), (1, {"upvotes": 12, "comments": 2}))

    def test_plan_shapes(self):
        """Unit test: huggingface.plan gives the expected number of chunks for backfill and daily runs.
        Backfill plans 3 kind chunks + 1 papers chunk per day (13 for 10 days); daily plans trending + new per kind + papers (9).
        Why: checks the chunk layout that decides what a run fetches.
        """
        back = huggingface.plan("backfill", date(2026, 1, 1), date(2026, 1, 11))
        self.assertEqual(len(back), 3 + 10)  # three kinds + one papers chunk per day
        daily = huggingface.plan("daily", date(2026, 10, 30), date(2026, 11, 2))
        self.assertEqual(len(daily), 3 * 2 + 3)


class BlueskyTests(HttpTestCase):
    """Unit (parsing, privacy, planning) and Isolation (paging, caps, 5xx splitting, login over fake HTTP) tests of the Bluesky collector."""

    @staticmethod
    def post(n, reply=False):
        """Build a raw Bluesky search post number n (optionally a reply) by author 'someone.bsky.social'."""
        rec = {"text": f"post {n} about LLMs", "createdAt": "2026-10-30T10:00:00.000Z", "langs": ["en"]}
        if reply:
            rec["reply"] = {"parent": {}}
        return {"uri": f"at://did:plc:abc/app.bsky.feed.post/r{n}", "record": rec, "likeCount": n, "repostCount": 0,
                "replyCount": 0, "quoteCount": 1, "author": {"handle": "someone.bsky.social", "displayName": "Someone"}}

    def test_parse_skips_replies_and_drops_author(self):
        """Unit test: parse_posts skips and counts replies and does not store the author's identity.

        Input: two raw posts, post 1 (plain) and post 2 (a reply), both by 'someone.bsky.social'
        with display name 'Someone'.

        Checks: one item is kept, stats['replies_skipped'] is 1, the string 'someone' does not
        appear anywhere in the kept item, and its URL is
        https://bsky.app/profile/did:plc:abc/post/r1.

        Why: replies are out of scope, and the collected data must not carry author identity.
        """
        stats = {}
        items = bluesky.parse_posts([self.post(1), self.post(2, reply=True)], "obs", "LLM", stats)
        self.assertEqual(len(items), 1)
        self.assertEqual(stats["replies_skipped"], 1)
        blob = str(items[0])
        self.assertNotIn("someone", blob)
        self.assertEqual(items[0]["url"], "https://bsky.app/profile/did:plc:abc/post/r1")

    def test_follows_cursor(self):
        """Isolation test: fetch_window follows the cursor until the fake server has no more pages.

        Setup: the fake server returns posts 1 and 2 with cursor 'c2' on the first request, and post
        3 with no cursor when asked for 'c2'.

        Checks: three items are returned from two requests. The first request sends
        since=2026-10-30T00:00:00Z and until=2026-10-31T00:00:00Z, and goes to the public Bluesky
        host.

        Why: if the cursor were ignored, a busy day would be silently cut short after the first
        page.
        """
        def handler(url, params, *_):
            """Fake Bluesky search: posts 1 and 2 with cursor 'c2', then post 3 and no cursor."""
            if params.get("cursor") == "c2":
                return ok({"posts": [self.post(3)]})
            return ok({"posts": [self.post(1), self.post(2)], "cursor": "c2"})
        fake = self.serve(handler)
        items, stats = bluesky.fetch_window("LLM", date(2026, 10, 30), date(2026, 10, 31))
        self.assertEqual((len(items), stats["requests"]), (3, 2))
        self.assertEqual(fake.calls[0][1]["since"], "2026-10-30T00:00:00Z")
        self.assertEqual(fake.calls[0][1]["until"], "2026-10-31T00:00:00Z")
        self.assertTrue(fake.calls[0][0].startswith(bluesky.PUBLIC_HOST))

    def test_cap(self):
        """Isolation test: the per-window cap stops paging and marks the window as capped.

        Setup: the fake server always returns five posts plus a cursor, and BSKY_CAP_PER_WINDOW is
        patched to 3.

        Checks: exactly three items are kept and stats['capped'] is True.

        Why: one busy day must not pull an unbounded number of posts. Marking the window as capped
        records that the day was truncated.
        """
        self.serve(lambda *a: ok({"posts": [self.post(i) for i in range(5)], "cursor": "more"}))
        with mock.patch.object(config, "BSKY_CAP_PER_WINDOW", 3):
            items, stats = bluesky.fetch_window("LLM", date(2026, 10, 30), date(2026, 10, 31))
        self.assertEqual((len(items), stats["capped"]), (3, True))

    def test_halves_the_window_when_server_keeps_failing(self):
        """Isolation test: fetch_window splits a window that always fails with a server error in half.

        Setup: the fake server returns HTTP 502 for the whole day, from 2026-10-30 00:00 to
        2026-10-31 00:00, and returns one post for any smaller request.

        Checks: stats['split_after_server_error'] is True, two items are kept, the last two requests
        start at 00:00 and at 12:00, and no unavailable slices are recorded.

        Why: Bluesky sometimes fails on large requests. Splitting recovers the data instead of
        losing the whole day.
        """
        def handler(url, params, *_):
            """Fake Bluesky search: HTTP 502 for the whole-day window, one post for any smaller window."""
            if params["since"] == "2026-10-30T00:00:00Z" and params["until"] == "2026-10-31T00:00:00Z":
                return common.HttpError(502, url)  # the whole-day request always fails
            return ok({"posts": [self.post(int(params["since"][11:13]) + 1)]})
        fake = self.serve(handler)
        items, stats = bluesky.fetch_window("LLM", date(2026, 10, 30), date(2026, 10, 31))
        self.assertTrue(stats["split_after_server_error"])
        self.assertEqual(len(items), 2)
        self.assertEqual([c[1]["since"][11:13] for c in fake.calls[-2:]], ["00", "12"])
        self.assertNotIn("unavailable_slices", stats)

    def test_broken_sliver_is_recorded_not_fatal(self):
        """Isolation test: a slice that still fails after splitting is recorded, and the rest of the day is kept.

        Setup: the fake server fails the whole day and the slice that starts at 12:00, and returns a
        post for every other request.

        Checks: unavailable_slices has exactly one entry, which starts with
        '2026-10-30T12:00:00Z..', and at least one item is kept.

        Why: one bad slice must not abort the whole source. The recorded range tells us exactly what
        to retry.
        """
        def handler(url, params, *_):
            """Fake Bluesky search: HTTP 502 for the whole day and for the slice starting 12:00, one post otherwise."""
            hour = int(params["since"][11:13])
            whole_day = params["until"] == "2026-10-31T00:00:00Z" and hour == 0
            if whole_day or params["since"] == "2026-10-30T12:00:00Z":  # a broken sliver starting at 12:00
                return common.HttpError(502, url)
            return ok({"posts": [self.post(hour * 100 + int(params["since"][14:16]) + 1)]})
        self.serve(handler)
        items, stats = bluesky.fetch_window("LLM", date(2026, 10, 30), date(2026, 10, 31))
        self.assertEqual(len(stats["unavailable_slices"]), 1)
        self.assertTrue(stats["unavailable_slices"][0].startswith("2026-10-30T12:00:00Z.."))
        self.assertGreaterEqual(len(items), 1)  # the rest of the day is kept

    def test_client_errors_are_not_split(self):
        """Isolation test: fetch_window raises a 400 client error directly instead of retrying it by splitting.

        Setup: the fake server returns 400 for every request.

        Checks: fetch_window raises common.HttpError.

        Why: a 400 means the request itself is wrong. Splitting it would repeat the same bad request
        many times.
        """
        self.serve(lambda url, *a: common.HttpError(400, url))
        with self.assertRaises(common.HttpError):
            bluesky.fetch_window("LLM", date(2026, 10, 30), date(2026, 10, 31))

    def test_unauthenticated_403_aborts_with_hint(self):
        """Isolation test: a 403 without login aborts the source with a message that says what to do.

        Setup: the fake server returns 403 for every request.

        Checks: AbortSource is raised, and its message contains 'BSKY_APP_PASSWORD'.

        Why: Bluesky search needs a logged-in session. Without this hint the user would only see a
        bare 403.
        """
        self.serve(lambda url, *a: common.HttpError(403, url))
        with self.assertRaises(AbortSource) as ctx:
            bluesky.fetch_window("LLM", date(2026, 10, 30), date(2026, 10, 31))
        self.assertIn("BSKY_APP_PASSWORD", str(ctx.exception))

    def test_logs_in_and_refreshes_expired_token(self):
        """Isolation test: the collector logs in with the app password and logs in again when the token expires.

        Setup: BSKY_IDENTIFIER and BSKY_APP_PASSWORD are set. createSession issues token t1 first
        and t2 second. Requests made with t1 return a 400 ExpiredToken error; requests made with t2
        return a post.

        Checks: one item is kept, the requests used 'Bearer t1' and then 'Bearer t2', and
        createSession was called with the handle.

        Why: a long collection run can outlive its token. Without a refresh, the run would fail
        halfway through.
        """
        os.environ.update(BSKY_IDENTIFIER="me.bsky.social", BSKY_APP_PASSWORD="app-pass")
        tokens = iter(["t1", "t2"])
        seen = []
        def handler(url, params, headers, method, body):
            """Fake Bluesky API: createSession issues t1 then t2; searches with t1 get 400 (expired), with t2 one post."""
            if url.endswith("createSession"):
                self.assertEqual(body["identifier"], "me.bsky.social")
                return ok({"accessJwt": next(tokens)})
            seen.append(headers["Authorization"])
            if headers["Authorization"] == "Bearer t1":
                return common.HttpError(400, url)  # ExpiredToken
            return ok({"posts": [self.post(1)]})
        self.serve(handler)
        items, _ = bluesky.fetch_window("LLM", date(2026, 10, 30), date(2026, 10, 31))
        self.assertEqual((len(items), seen), (1, ["Bearer t1", "Bearer t2"]))

    def test_plan_is_query_times_day(self):
        """Unit test: bluesky.plan has one request per query per day.

        Input: the date range 2026-10-30 to 2026-11-01, which is two days.

        Checks: the number of planned requests equals 2 times the number of BSKY_QUERIES.

        Why: the plan decides how many API calls a run makes. A wrong count would mean missing or
        duplicated days.
        """
        self.assertEqual(len(bluesky.plan("daily", date(2026, 10, 30), date(2026, 11, 1))), 2 * len(config.BSKY_QUERIES))


if __name__ == "__main__":
    unittest.main()
