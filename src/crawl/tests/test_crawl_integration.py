"""Integration tests: the crawler's steps working together on real files.

The other crawl tests check one piece at a time (the adapter, fetch_posts, check_snapshot's helpers). Here the real
`backfill` command runs end to end: read the account list -> page through each author feed -> adapt every post to
post.v2 -> write the snapshot (posts.jsonl, posts_flat.jsonl, accounts.jsonl, manifest.json). Then the real
`check_snapshot` command reads that snapshot back from disk. Only the network is faked (a small in-memory Bluesky
AppView behind `get_json`); every junction between our own steps is real.

The last test hands the snapshot to the next component, the ingest pipeline, exactly as `make ingest` would.

Run from src/crawl:  uv run python -m unittest tests.test_crawl_integration -v
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bluesky_crawl as bc
import check_snapshot

INGEST_DIR = Path(__file__).resolve().parents[2] / "ingest"

ALICE = {"did": "did:plc:alice", "handle": "alice.bsky.social", "displayName": "Alice", "followersCount": 1200,
         "followsCount": 80, "postsCount": 300}
BOB = {"did": "did:plc:bob", "handle": "bob.bsky.social", "displayName": "Bob", "followersCount": 40,
       "followsCount": 10, "postsCount": 12}


def feed_item(author: dict, n: int, created: str, text: str, reply: bool = False, repost: bool = False) -> dict:
    """One getAuthorFeed item (synthetic) by `author`, numbered n; reply/repost mark the kinds the crawler must skip."""
    record = {"$type": "app.bsky.feed.post", "text": text, "createdAt": created, "langs": ["en"]}
    if reply:
        record["reply"] = {"parent": {"uri": "at://did:plc:x/app.bsky.feed.post/p"}, "root": {}}
    item = {"post": {"uri": f"at://{author['did']}/app.bsky.feed.post/{n}", "cid": f"bafy{n}",
                     "author": {"did": author["did"], "handle": author["handle"]}, "record": record,
                     "indexedAt": created, "likeCount": n, "repostCount": 1, "replyCount": 0, "quoteCount": 0}}
    if repost:
        item["reason"] = {"$type": "app.bsky.feed.defs#reasonRepost"}
    return item


class FakeAppView:
    """In-memory stand-in for the public Bluesky AppView: profiles, paged author feeds, and getPosts.

    `deleted` lists post URIs that getPosts no longer returns, as if the author removed them after the crawl.
    """

    def __init__(self):
        """Two accounts: Alice has two pages (one reply and one repost to skip); Bob has one post."""
        self.profiles = {"alice.bsky.social": ALICE, "bob.bsky.social": BOB}
        self.pages = {
            ("alice.bsky.social", None): {"feed": [
                feed_item(ALICE, 3, "2026-10-30T09:00:00.000Z", "Our new LLM eval benchmark is out."),
                feed_item(ALICE, 2, "2026-10-29T09:00:00.000Z", "Replying to a thread", reply=True),
                feed_item(BOB, 9, "2026-10-29T08:00:00.000Z", "Bob's post that Alice reposted", repost=True),
            ], "cursor": "page2"},
            ("alice.bsky.social", "page2"): {"feed": [
                feed_item(ALICE, 1, "2026-10-28T09:00:00.000Z", "Notes on reward hacking in RLHF."),
            ]},
            ("bob.bsky.social", None): {"feed": [
                feed_item(BOB, 7, "2026-10-28T12:00:00.000Z", "Diffusion models for video keep getting faster."),
            ]},
        }
        self.deleted = {"at://did:plc:alice/app.bsky.feed.post/1"}

    def get_json(self, path, params):
        """Answer the three endpoints the crawler and the snapshot check call, like the real AppView would."""
        if path.endswith("getProfile"):
            return self.profiles[params["actor"]]
        if path.endswith("getAuthorFeed"):
            return self.pages[(params["actor"], params.get("cursor"))]
        if path.endswith("getPosts"):
            uris = [v for k, v in params if k == "uris"]
            return {"posts": [{"uri": u} for u in uris if u not in self.deleted]}
        raise AssertionError(f"unexpected endpoint {path}")


class CrawlThenCheckTests(unittest.TestCase):
    """Integration tests: backfill writes a snapshot, check_snapshot and the ingest pipeline read it back."""

    def setUp(self):
        """A temporary DATA_DIR (deleted afterwards), an account list, and the fake AppView behind get_json (no waiting)."""
        self.data = Path(tempfile.mkdtemp(prefix="vantagex-crawl-"))
        self.addCleanup(shutil.rmtree, self.data, ignore_errors=True)
        self.accounts = self.data / "accounts.txt"
        self.accounts.write_text("# synthetic accounts\n@alice.bsky.social\nbob.bsky.social\nalice.bsky.social\n")
        self.api = FakeAppView()
        for patch in (mock.patch.object(bc, "DATA_DIR", self.data),
                      mock.patch.object(bc, "get_json", side_effect=self.api.get_json),
                      mock.patch.object(bc.time, "sleep"), mock.patch.object(check_snapshot.time, "sleep")):
            patch.start()
            self.addCleanup(patch.stop)

    def crawl(self, snapshot="20261031-test"):
        """Run the real `backfill` command quietly and return the snapshot's canonical folder."""
        with contextlib.redirect_stdout(io.StringIO()):
            bc.main(["backfill", "--accounts", str(self.accounts), "--since", "2026-10-28", "--until", "2026-10-31",
                     "--cap", "50", "--snapshot", snapshot])
        return self.data / "canonical" / snapshot

    def test_backfill_writes_a_consistent_snapshot(self):
        """Integration test: backfill turns two accounts' feeds into a snapshot whose files, manifest and hashes agree.

        Checks: replies and reposts are left out (3 original posts kept), the duplicate handle in the account list is
        crawled once, posts.jsonl / posts_flat.jsonl / accounts.jsonl have matching line counts, and the manifest's
        totals and SHA-256 hashes describe the files actually on disk.
        Why: the manifest is how a snapshot is verified after DVC push/pull; if it disagreed with the files, a
        corrupted or edited snapshot could not be detected.
        """
        can = self.crawl()
        manifest = json.loads((can / "manifest.json").read_text())
        flat = [json.loads(line) for line in (can / "posts_flat.jsonl").read_text().splitlines()]
        self.assertEqual(sorted(p["text"] for p in flat), sorted([
            "Our new LLM eval benchmark is out.", "Notes on reward hacking in RLHF.",
            "Diffusion models for video keep getting faster."]))
        self.assertEqual(manifest["totals"]["posts"], 3)
        self.assertEqual(manifest["totals"]["posts_per_account"], {"alice.bsky.social": 2, "bob.bsky.social": 1})
        self.assertEqual(manifest["params"]["n_accounts"], 2)
        for name, info in manifest["files"].items():
            self.assertEqual(info["sha256"], bc.sha256_file(can / name), name)
            self.assertEqual(info["lines"], len((can / name).read_text().splitlines()), name)

    def test_check_snapshot_reads_the_crawled_snapshot_and_finds_deleted_posts(self):
        """Integration test: check_snapshot, run on the snapshot backfill just wrote, reports its real stats and the one
        post the author deleted after the crawl.

        Why: Bluesky requires removing posts users have deleted; the check only works if it reads the crawler's
        output format correctly and re-queries every stored URI.
        """
        self.crawl()
        with mock.patch.object(sys, "argv", ["check_snapshot.py", "20261031-test"]), \
                contextlib.redirect_stdout(io.StringIO()):
            check_snapshot.main()
        report = json.loads((self.data / "checks" / "20261031-test.json").read_text())
        self.assertEqual((report["sanity"]["posts"], report["sanity"]["authors"]), (3, 2))
        self.assertEqual(report["sanity"]["empty_text"], 0)
        self.assertEqual(report["deleted_check"]["checked"], 3)
        self.assertEqual(report["deleted_check"]["missing_uris"], ["at://did:plc:alice/app.bsky.feed.post/1"])

    def test_snapshot_cannot_be_overwritten(self):
        """Integration test: a second backfill with the same snapshot name stops without touching the first snapshot.

        Why: snapshots are immutable (they are versioned with DVC and referenced by trained models); silently
        replacing one would break the link between a model and its data.
        """
        can = self.crawl()
        before = (can / "manifest.json").read_text()
        with self.assertRaisesRegex(SystemExit, "already exists"):
            self.crawl()
        self.assertEqual((can / "manifest.json").read_text(), before)

    def test_crawled_snapshot_feeds_the_ingest_pipeline(self):
        """Integration (cross-component) test: posts_flat.jsonl written by the crawler goes through the ingest pipeline
        (load, clean, engagement, labels, chunks, Chroma metadata) without losing any original post.

        Why: posts_flat.jsonl is the contract between the crawler and ingest (CLAUDE.md: downstream code reads only
        the canonical schema); a renamed field would otherwise only show up when the VM loads a new snapshot.
        """
        can = self.crawl()
        sys.path.insert(0, str(INGEST_DIR))
        self.addCleanup(sys.path.remove, str(INGEST_DIR))
        import pipeline  # the ingest container's own module (standard library only)

        raw = pipeline.load_jsonl(str(can / "posts_flat.jsonl"))
        posts, stats = pipeline.clean_posts(raw)
        pipeline.add_engagement(posts)
        pipeline.add_labels(posts)
        self.assertEqual(len(posts), 3, stats)
        for post in posts:
            chunks = pipeline.chunk_post(post)
            self.assertEqual(len(chunks), 1)
            meta = pipeline.make_metadata(post, 0, "20261031-test")
            self.assertEqual(meta["author"], post["author"])
            self.assertTrue(all(isinstance(v, (str, int, float, bool)) for v in meta.values()))


if __name__ == "__main__":
    unittest.main()
