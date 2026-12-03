"""Tests for get_json (the real HTTP call with backoff) and read_accounts edge cases in bluesky_crawl.py.

No network and no waiting: urllib.request.urlopen is replaced by a fake that returns prepared responses or raises
prepared errors, and time.sleep is replaced by a recorder.

Run: cd src/crawl && uv run python -m unittest discover -s tests -t .
"""
import contextlib
import email.message
import io
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

import bluesky_crawl as bc


def http_error(code, retry_after=None):
    """Build a urllib HTTPError with the given status code and, optionally, a Retry-After header value."""
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://example.invalid", code, "error", headers, io.BytesIO(b""))


def ok_response(obj):
    """Build a fake urlopen result: a context manager whose read() returns `obj` encoded as JSON bytes."""
    resp = mock.MagicMock()
    resp.read.return_value = json.dumps(obj).encode("utf-8")
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class GetJsonTests(unittest.TestCase):
    """Isolation tests of bluesky_crawl.get_json with urlopen and time.sleep replaced by fakes."""

    def call(self, answers, path="/xrpc/app.bsky.actor.getProfile", params=None):
        """Run get_json against fake urlopen answers (responses or exceptions, in order).

        Returns (result or raised exception, list of Request objects sent, list of sleep durations).
        """
        answers = list(answers)
        requests, sleeps = [], []

        def fake_urlopen(req, timeout=None):
            """Fake urlopen: record the request, then return or raise the next prepared answer."""
            requests.append(req)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        with mock.patch.object(bc.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(bc.time, "sleep", side_effect=sleeps.append), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                result = bc.get_json(path, params if params is not None else {"actor": "alice.bsky.social"})
            except Exception as err:  # returned so each test can assert on it
                result = err
        return result, requests, sleeps

    def test_success_returns_json_and_sends_headers(self):
        """Isolation test: a 200 answer is parsed as JSON and the request carries the crawler's User-Agent and Accept headers.
        Why: the AppView identifies polite crawlers by User-Agent and the rest of the crawl depends on the parsed body.
        """
        result, requests, sleeps = self.call([ok_response({"handle": "alice.bsky.social"})])
        self.assertEqual(result, {"handle": "alice.bsky.social"})
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].get_header("User-agent"), bc.USER_AGENT)
        self.assertEqual(requests[0].get_header("Accept"), "application/json")
        self.assertEqual(sleeps, [])

    def test_params_are_url_encoded(self):
        """Isolation test: get_json URL-encodes its params into the query string after the API path.
        Why: cursors and handles contain characters such as ':' and '+' that would break an unencoded URL.
        """
        params = {"actor": "alice.bsky.social", "cursor": "2026-10-30T00:00:00+00:00", "limit": 100}
        _, requests, _ = self.call([ok_response({})], path="/xrpc/app.bsky.feed.getAuthorFeed", params=params)
        url = requests[0].full_url
        self.assertTrue(url.startswith(f"{bc.PUBLIC_API}/xrpc/app.bsky.feed.getAuthorFeed?"))
        self.assertIn("cursor=2026-10-30T00%3A00%3A00%2B00%3A00", url)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertEqual(query, {"actor": ["alice.bsky.social"], "cursor": ["2026-10-30T00:00:00+00:00"], "limit": ["100"]})

    def test_429_honours_retry_after(self):
        """Isolation test: a 429 with Retry-After: 7 makes get_json wait 7 seconds and then return the next good answer.
        Why: honouring the server's requested pause keeps the crawler from being blocked by the AppView.
        """
        result, requests, sleeps = self.call([http_error(429, "7"), ok_response({"ok": 1})])
        self.assertEqual(result, {"ok": 1})
        self.assertEqual(len(requests), 2)
        self.assertEqual(sleeps, [7.0])

    def test_503_without_retry_after_uses_exponential_backoff(self):
        """Isolation test: repeated 503s without Retry-After wait 2, 4 and 8 seconds (2**(attempt+1)) before succeeding.
        Why: exponential backoff gives an overloaded server time to recover instead of hammering it.
        """
        result, _, sleeps = self.call([http_error(503), http_error(503), http_error(503), ok_response({"ok": 1})])
        self.assertEqual(result, {"ok": 1})
        self.assertEqual(sleeps, [2, 4, 8])

    def test_invalid_retry_after_falls_back_to_exponential(self):
        """Isolation test: a non-numeric Retry-After (an HTTP date) is ignored and the exponential wait of 2 seconds is used.
        Why: Retry-After may legally be a date; failing to parse it must not crash the crawl.
        """
        result, _, sleeps = self.call([http_error(502, "Wed, 21 Oct 2026 07:28:00 GMT"), ok_response({"ok": 1})])
        self.assertEqual(result, {"ok": 1})
        self.assertEqual(sleeps, [2])

    def test_404_raises_immediately(self):
        """Isolation test: a 404 is not retried; get_json raises the HTTPError after one request and no sleep.
        Why: client errors such as a deleted account never succeed on retry, so retrying only wastes time.
        """
        result, requests, sleeps = self.call([http_error(404)])
        self.assertIsInstance(result, urllib.error.HTTPError)
        self.assertEqual(result.code, 404)
        self.assertEqual(len(requests), 1)
        self.assertEqual(sleeps, [])

    def test_url_error_is_retried(self):
        """Isolation test: a network URLError is retried after a 2 second wait and the next good answer is returned.
        Why: transient connection failures are common on long crawls and must not abort the snapshot.
        """
        result, requests, sleeps = self.call([urllib.error.URLError("connection reset"), ok_response({"ok": 1})])
        self.assertEqual(result, {"ok": 1})
        self.assertEqual(len(requests), 2)
        self.assertEqual(sleeps, [2])

    def test_gives_up_after_max_retries_http(self):
        """Isolation test: after MAX_RETRIES 503 answers get_json raises the last HTTPError, having slept between attempts.
        Why: retries must be bounded so a dead server cannot hang the crawl forever.
        """
        result, requests, sleeps = self.call([http_error(503) for _ in range(bc.MAX_RETRIES)])
        self.assertIsInstance(result, urllib.error.HTTPError)
        self.assertEqual(result.code, 503)
        self.assertEqual(len(requests), bc.MAX_RETRIES)
        self.assertEqual(sleeps, [2 ** (a + 1) for a in range(bc.MAX_RETRIES - 1)])

    def test_gives_up_after_max_retries_url_error(self):
        """Isolation test: after MAX_RETRIES URLErrors get_json re-raises the last URLError.
        Why: a permanently unreachable host must surface as an error rather than loop silently.
        """
        errors = [urllib.error.URLError(f"down {i}") for i in range(bc.MAX_RETRIES)]
        result, requests, sleeps = self.call(errors)
        self.assertIs(result, errors[-1])
        self.assertEqual(len(requests), bc.MAX_RETRIES)
        self.assertEqual(len(sleeps), bc.MAX_RETRIES - 1)


class ReadAccountsEdgeTests(unittest.TestCase):
    """Unit tests of the error cases of bluesky_crawl.read_accounts."""

    def write(self, text):
        """Write `text` to a temporary accounts file and return its path (removed after the test)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "accounts.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_invalid_handle_raises(self):
        """Unit test: a line holding an invalid handle (with a space and '!') makes read_accounts raise ValueError.
        Why: a typo in the account list should stop the crawl early instead of sending bad requests.
        """
        path = self.write("alice.bsky.social\nbad handle!\n")
        with self.assertRaisesRegex(ValueError, "not a valid Bluesky handle"):
            bc.read_accounts(path)

    def test_empty_file_raises(self):
        """Unit test: a file with only comments and blank lines makes read_accounts raise ValueError("no handles found").
        Why: crawling zero accounts would silently produce an empty snapshot.
        """
        with self.assertRaisesRegex(ValueError, "no handles found"):
            bc.read_accounts(self.write("# just a comment\n\n   \n"))


if __name__ == "__main__":
    unittest.main()
