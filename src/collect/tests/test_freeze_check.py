import tempfile
import unittest
from datetime import date, datetime, timezone

from collect import check, common, freeze
from collect.storage import LocalStore


def gh(item_id, observed, stars, query="llm"):
    """Build a GitHub repo item with the given id, observed time, star count and query."""
    return common.make_item(source="github", kind="repo", item_id=item_id, title=item_id, url="u",
                            created_at="2026-09-01T00:00:00Z", observed_at=observed, metrics={"stars": stars}, query=query)


class FreezeTests(unittest.TestCase):
    """Integration tests of freeze.freeze / freeze.export with a real LocalStore on GitHub raw files from backfill and daily runs."""
    def setUp(self):
        """A temp LocalStore with GitHub raw files: one backfill run and daily runs on 2026-10-05, -06 and -07."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = LocalStore(self.tmp.name)
        s = self.store
        s.put_jsonl_gz("raw/github/backfill/llm__a__b.jsonl.gz", [gh("o/x", "2026-10-01T03:00:00Z", 5)])
        s.put_jsonl_gz("raw/github/daily/run_date=2026-10-05/llm__a__b.jsonl.gz",
                       [gh("o/x", "2026-10-05T03:00:00Z", 9), gh("o/y", "2026-10-05T03:00:00Z", 2, query="rag")])
        s.put_jsonl_gz("raw/github/daily/run_date=2026-10-06/rag__a__b.jsonl.gz",
                       [gh("o/x", "2026-10-06T03:00:00Z", 12, query="rag")])
        s.put_jsonl_gz("raw/github/daily/run_date=2026-10-07/llm__a__b.jsonl.gz", [gh("o/z", "2026-10-07T03:00:00Z", 1)])

    def rows(self, snapshot, name="github"):
        """Return the frozen rows of one source in `snapshot`, keyed by item_id."""
        return {r["item_id"]: r for r in self.store.iter_jsonl_gz(f"frozen/{snapshot}/{name}.jsonl.gz")}

    def test_dedupes_keeps_latest_and_tracks_history(self):
        """Integration test: freeze merges repeated observations of a repo into one row and drops runs after the cutoff.
        The row keeps the newest stars, first/last seen times, all queries and the observation day count.
        Why: protects the core dedupe rule, the history file (only multi-day items) and the manifest counts and checksum.
        """
        manifest = freeze.freeze(self.store, cutoff=date(2026, 10, 6), sources=["github"])
        rows = self.rows("20261006")
        self.assertEqual(sorted(rows), ["o/x", "o/y"])  # o/z was observed after the cutoff
        x = rows["o/x"]
        self.assertEqual(x["metrics"]["stars"], 12)
        self.assertEqual((x["first_observed_at"], x["last_observed_at"]), ("2026-10-01T03:00:00Z", "2026-10-06T03:00:00Z"))
        self.assertEqual((x["queries"], x["n_observation_days"]), (["llm", "rag"], 3))
        self.assertNotIn("query", x)
        history = list(self.store.iter_jsonl_gz("frozen/20261006/github.history.jsonl.gz"))
        self.assertEqual([h["metrics"]["stars"] for h in history], [5, 9, 12])  # only o/x was seen on several days
        info = manifest["sources"]["github"]
        self.assertEqual((info["items"], info["history_rows"], info["raw_files"]), (2, 3, 3))
        self.assertEqual(len(info["sha256"]), 64)
        self.assertEqual(self.store.get_json("frozen/LATEST.json")["snapshot"], "20261006")

    def test_same_day_reobservation_keeps_last(self):
        """Integration test: two observations of o/x on 2026-10-06 keep the later one (13 stars) and count as one observation day.
        Why: history is one value per day; a same-day re-run must not add a day or keep stale metrics.
        """
        self.store.put_jsonl_gz("raw/github/daily/run_date=2026-10-06/llm__c__d.jsonl.gz", [gh("o/x", "2026-10-06T09:00:00Z", 13)])
        freeze.freeze(self.store, cutoff=date(2026, 10, 6), sources=["github"])
        self.assertEqual(self.rows("20261006")["o/x"]["metrics"]["stars"], 13)
        self.assertEqual(self.rows("20261006")["o/x"]["n_observation_days"], 3)

    def test_snapshot_is_immutable_and_chains_to_parent(self):
        """Integration test: re-freezing an existing snapshot name raises SystemExit, and the next snapshot chains to its parent.
        The next snapshot records its parent, its new items and LATEST.json.
        Why: published data versions must never be overwritten, and lineage between versions must be traceable.
        """
        freeze.freeze(self.store, cutoff=date(2026, 10, 6), sources=["github"])
        with self.assertRaises(SystemExit):
            freeze.freeze(self.store, cutoff=date(2026, 10, 6), sources=["github"])
        second = freeze.freeze(self.store, cutoff=date(2026, 10, 7), sources=["github"])
        self.assertEqual(second["parent"], "20261006")
        self.assertEqual(second["sources"]["github"]["new_items_since_parent"], 1)  # o/z
        self.assertIn("| 20261007 |", freeze.version_row(second))
        self.assertEqual(self.store.get_json("frozen/LATEST.json")["snapshot"], "20261007")

    def test_sharded_freeze_gives_the_same_rows(self):
        """Integration test: freezing GitHub with 3 hash shards gives the same rows and history as an unsharded freeze.
        Why: sharding only saves memory for big sources (Bluesky); it must not change the output.
        """
        from unittest import mock
        from collect import config
        freeze.freeze(self.store, snapshot="plain", cutoff=date(2026, 10, 6), sources=["github"])
        with mock.patch.dict(config.FREEZE_SHARDS, {"github": 3}):
            m = freeze.freeze(self.store, snapshot="sharded", cutoff=date(2026, 10, 6), sources=["github"])
        self.assertEqual(m["sources"]["github"]["shards"], 3)
        self.assertEqual(self.rows("plain"), self.rows("sharded"))
        a = list(self.store.iter_jsonl_gz("frozen/plain/github.history.jsonl.gz"))
        b = list(self.store.iter_jsonl_gz("frozen/sharded/github.history.jsonl.gz"))
        self.assertEqual(sorted(map(str, a)), sorted(map(str, b)))

    def test_missing_source_is_a_warning_not_a_crash(self):
        """Integration test: a source with no raw files (arxiv) adds a warning to the manifest instead of failing the freeze.
        Why: one missing source should not block freezing the others.
        """
        manifest = freeze.freeze(self.store, cutoff=date(2026, 10, 6), sources=["github", "arxiv"])
        self.assertTrue(any("arxiv" in w for w in manifest["warnings"]))

    def test_export_copies_files(self):
        """Integration test: export copies a snapshot's 3 files (items, history, manifest) to a folder.
        An unknown snapshot name raises SystemExit.
        Why: export feeds `dvc add`; a typo in the snapshot name must fail loudly rather than export nothing.
        """
        freeze.freeze(self.store, cutoff=date(2026, 10, 6), sources=["github"])
        with tempfile.TemporaryDirectory() as out:
            files = freeze.export(self.store, "20261006", out)
            self.assertEqual(len(files), 3)
        with self.assertRaises(SystemExit):
            freeze.export(self.store, "nope", "/tmp/x")


class CheckTests(unittest.TestCase):
    """Unit and Integration tests of the health checks in collect.check: freshness, run errors, missing freeze and backfill gaps."""
    NOW = datetime(2026, 11, 2, 12, tzinfo=timezone.utc)

    def report(self, finished, errors=None, sources=("github", "arxiv")):
        """Build a fake daily run report for `sources`, all chunks ok, with the given finish time and errors."""
        return {"modes": ["daily"], "sources": list(sources), "finished_at": finished, "errors": errors or [],
                "chunks": [{"source": s, "status": "ok"} for s in sources]}

    def test_fresh_and_stale_sources(self):
        """Unit test: source_status flags a stale arXiv run and a missing Bluesky run, but not a fresh GitHub run.
        GitHub ran 9 hours ago (no problem), arXiv 81 hours ago ("last success"), Bluesky never ran.
        Why: the check command must flag sources whose daily job silently stopped.
        """
        reports = [self.report("2026-11-02T03:00:00Z", sources=("github",)),
                   self.report("2026-10-30T03:00:00Z", sources=("arxiv",))]
        status = check.source_status(reports, self.NOW, {s: 36 for s in freeze.SOURCES})
        self.assertEqual(status["github"]["problems"], [])
        self.assertIn("last success", status["arxiv"]["problems"][0])
        self.assertEqual(status["bluesky"]["problems"], ["no successful daily run"])

    def test_errors_in_newest_run_are_reported(self):
        """Unit test: an error recorded for GitHub in the newest daily run shows up in its problems with the error text ("boom").
        Why: a run that finished recently but with errors must not look healthy.
        """
        reports = [self.report("2026-11-02T03:00:00Z", errors=[{"source": "github", "error": "boom"}])]
        status = check.source_status(reports, self.NOW, {s: 36 for s in freeze.SOURCES})
        self.assertTrue(any("boom" in p for p in status["github"]["problems"]))

    def test_run_check_flags_missing_freeze_and_backfill_gaps(self):
        """Integration test: run_check fails and lists "no frozen snapshot" and missing arXiv backfill chunks when neither is stored.
        Why: the check must catch an absent data version and incomplete history, not only stale daily runs.
        """
        with tempfile.TemporaryDirectory() as d:
            store = LocalStore(d)
            store.put_json("runs/2026-11-02/a.json", self.report("2026-11-02T03:00:00Z", sources=tuple(freeze.SOURCES)))
            report, ok_ = check.run_check(store, backfill_since=date(2026, 10, 25), now=self.NOW)
            self.assertFalse(ok_)
            self.assertTrue(any("no frozen snapshot" in p for p in report["problems"]))
            self.assertTrue(any(p.startswith("backfill arxiv") for p in report["problems"]))


if __name__ == "__main__":
    unittest.main()
