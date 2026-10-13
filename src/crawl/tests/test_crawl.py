"""Tests for crawl.py with a fake actor run (no network, synthetic posts)."""
import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import apify_runner
import crawl


def fake_item(post_id, handle, term, created="Sun Oct 11 01:34:30 +0000 2026"):
    return {
        "id": post_id, "text": f"post {post_id}", "createdAt": created, "lang": "en",
        "author": {"id": f"u-{handle}", "username": handle, "followers": 5000},
        "likeCount": 10, "retweetCount": 1, "replyCount": 0, "quoteCount": 0, "bookmarkCount": 0, "viewCount": 100,
        "isReply": False, "isRetweet": False, "isQuoteStatus": False, "searchTerm": term,
    }


def fake_run(actor_id, run_input, **kwargs):
    items = []
    for term in run_input["searchTerms"]:
        handle = term.split()[0][len("from:"):]
        if handle == "silent_account":
            continue
        items += [fake_item(f"{handle}-{i}", handle, term) for i in range(2)]
    if items:
        items.append(dict(items[0]))  # duplicate post across queries
    run = {"id": "run-x", "status": "SUCCEEDED", "finishedAt": "2026-10-12T20:00:00+00:00",
           "usageTotalUsd": 0.001, "stats": {"runTimeSecs": 1.0}, "defaultDatasetId": "ds"}
    return apify_runner.RunResult(actor_id=actor_id, run_input=run_input, run=run, items=items)


class TestCrawl(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        (self.data / "accounts").mkdir(parents=True)
        self.accounts = self.data / "accounts" / "test.txt"
        self.accounts.write_text("# test list\n@alice_ml\nbob_rl  # comment\nALICE_ML\nsilent_account\n")

    def tearDown(self):
        self.tmp.cleanup()

    def args(self, **kw):
        base = dict(accounts=str(self.accounts), since="2026-09-12", until="2026-10-12", per_account=5,
                    snapshot="20261012-test", include_replies=False, batch_size=2, max_charge=None)
        return argparse.Namespace(**(base | kw))

    def test_read_accounts_dedupes_and_strips(self):
        self.assertEqual(crawl.read_accounts(self.accounts), ["alice_ml", "bob_rl", "silent_account"])

    def test_read_accounts_rejects_bad_handle(self):
        self.accounts.write_text("not a handle!\n")
        with self.assertRaises(ValueError):
            crawl.read_accounts(self.accounts)

    def test_search_term_excludes_replies_by_default(self):
        from datetime import date
        t = crawl.search_term("alice_ml", date(2026, 4, 12), date(2026, 10, 12), include_replies=False)
        self.assertEqual(t, "from:alice_ml since:2026-04-12 until:2026-10-12 -filter:replies")

    def test_backfill_writes_snapshot(self):
        with mock.patch.object(crawl, "DATA_DIR", self.data), \
             mock.patch.object(apify_runner, "get_client", return_value=None), \
             mock.patch.object(apify_runner, "run_actor", side_effect=fake_run) as run:
            manifest = crawl.backfill(self.args())
        self.assertEqual(run.call_count, 2)  # 3 accounts, batch size 2
        first_input = run.call_args_list[0].args[1]
        self.assertEqual(first_input["maxItemsPerTarget"], 5)
        self.assertEqual(first_input["maxItems"], 10)

        raw = self.data / "raw" / "20261012-test"
        can = self.data / "canonical" / "20261012-test"
        self.assertTrue((raw / "run-01.items.jsonl").exists() and (raw / "run-02.run.json").exists())
        posts = [json.loads(line) for line in open(can / "posts.jsonl")]
        flat = [json.loads(line) for line in open(can / "posts_flat.jsonl")]
        self.assertEqual(len(posts), 4)  # duplicate removed
        self.assertEqual({p["schema_version"] for p in posts}, {"post.v1"})
        self.assertEqual(flat[0]["observed_at"], "2026-10-12T20:00:00+00:00")
        self.assertEqual(manifest["totals"]["posts_per_account"], {"alice_ml": 2, "bob_rl": 2})
        self.assertEqual(manifest["totals"]["accounts_without_posts"], ["silent_account"])
        self.assertEqual(manifest["files"]["posts.jsonl"]["lines"], 4)

    def test_snapshot_is_never_overwritten(self):
        (self.data / "raw" / "20261012-test").mkdir(parents=True)
        with mock.patch.object(crawl, "DATA_DIR", self.data), self.assertRaises(SystemExit):
            crawl.backfill(self.args())


if __name__ == "__main__":
    unittest.main()
