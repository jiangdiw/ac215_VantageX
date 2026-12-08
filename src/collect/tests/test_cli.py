import contextlib
import io
import tempfile
import unittest
from unittest import mock

from collect import cli, common
from tests.helpers import HttpTestCase, ok


class CliEndToEnd(HttpTestCase):
    """Isolation test of backfill -> daily -> freeze -> export through cli.main with a fake Hacker News, plus a Unit test of the parser."""

    def setUp(self):
        """A fake Hacker News API and a fresh temp store directory for each CLI test."""
        super().setUp()

        def handler(url, params, *_):
            """Fake Hacker News (Algolia) API: one AI story per request, its id taken from the window start."""
            lo = int(params["numericFilters"].split(",")[0].split(">=")[1])
            return ok({"nbHits": 1, "hits": [{"objectID": str(lo), "title": "New LLM release", "url": "http://x",
                                               "created_at_i": lo + 60, "points": 40, "num_comments": 2}]})
        self.fake = self.serve(handler)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def calls(self):
        """Return the (url, params) calls made to the fake Hacker News API so far."""
        return self.fake.calls

    def run_cli(self, *argv):
        """Run cli.main with the temp store plus `argv`, capturing stdout; return (exit code, printed text)."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["--store", self.tmp.name, *argv])
        return code, out.getvalue()

    def test_full_cycle(self):
        """Isolation test: backfill, daily, a repeated backfill, freeze and export all exit 0 via cli.main against a fake HN API.
        The repeated backfill makes no new HTTP calls.
        Why: end-to-end guard that the commands wire together and that re-running a backfill is idempotent.
        """
        with mock.patch.object(common, "utcnow", lambda: common.datetime(2026, 11, 2, 6, tzinfo=common.UTC)):
            code, _ = self.run_cli("backfill", "--source", "hackernews", "--since", "2026-10-28", "--until", "2026-10-31")
            self.assertEqual(code, 0)
            code, _ = self.run_cli("daily", "--source", "hackernews", "--date", "2026-11-01")
            self.assertEqual(code, 0)
            # re-running the backfill does no new work
            before = len(self.calls())
            self.run_cli("backfill", "--source", "hackernews", "--since", "2026-10-28", "--until", "2026-10-31")
            self.assertEqual(len(self.calls()), before)
            code, out = self.run_cli("freeze", "--source", "hackernews", "--cutoff", "2026-11-01")
            self.assertEqual(code, 0)
            self.assertIn("DATA_VERSION.md", out)
            code, out = self.run_cli("export", "--snapshot", "20261101", "--dest", self.tmp.name + "/export")
            self.assertEqual(code, 0)
            self.assertIn("hackernews.jsonl.gz", out)

    def test_parser_defaults(self):
        """Unit test: the `backfill` parser leaves --since unset by default and cli.PLANNERS lists exactly the five sources.
        Why: --since must default at run time (today minus 365 days), and no source may silently go missing.
        """
        args = cli.build_parser().parse_args(["backfill"])
        self.assertIsNone(args.since)
        self.assertEqual(sorted(cli.PLANNERS), ["arxiv", "bluesky", "github", "hackernews", "huggingface"])


if __name__ == "__main__":
    unittest.main()
