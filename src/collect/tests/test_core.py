import os
import tempfile
import unittest
from datetime import date, datetime

from collect import common, runner
from collect.runner import AbortSource, Chunk
from collect.storage import GcsStore, LocalStore, open_store
from tests.helpers import HttpTestCase, ok


def item(source="github", item_id="a/b", observed="2026-10-05T03:00:00Z", query=None, **metrics):
    return common.make_item(source=source, kind="repo", item_id=item_id, title="T", url="u",
                            created_at="2026-09-01T10:00:00+02:00", observed_at=observed,
                            metrics=metrics or {"stars": 1}, query=query)


class CommonTests(unittest.TestCase):
    def test_to_iso_normalises_to_utc(self):
        self.assertEqual(common.to_iso("2026-09-01T10:00:00+02:00"), "2026-09-01T08:00:00Z")
        self.assertEqual(common.to_iso("2026-09-01"), "2026-09-01T00:00:00Z")
        self.assertEqual(common.to_iso("2026-09-01T10:00:00.123456Z"), "2026-09-01T10:00:00Z")
        self.assertIsNone(common.to_iso(None))
        with self.assertRaises(ValueError):
            common.to_iso("yesterday")

    def test_day_chunks_cover_range_without_overlap(self):
        chunks = list(common.day_chunks(date(2026, 1, 1), date(2026, 1, 16), 7))
        self.assertEqual(chunks[0], (date(2026, 1, 1), date(2026, 1, 8)))
        self.assertEqual(chunks[-1], (date(2026, 1, 15), date(2026, 1, 16)))
        self.assertEqual(len(chunks), 3)

    def test_make_item_keeps_only_numeric_metrics(self):
        it = common.make_item(source="s", kind="k", item_id="1", title=" a  b ", url="u",
                              created_at="2026-01-01", observed_at="x",
                              metrics={"n": 3, "none": None, "flag": True, "text": "x"})
        self.assertEqual(it["metrics"], {"n": 3})
        self.assertEqual(it["title"], "a b")
        with self.assertRaises(ValueError):
            common.make_item(source="s", kind="k", item_id="", title="", url="", created_at="2026-01-01", observed_at="x")


class RetryTests(HttpTestCase):
    def test_retries_on_429_then_succeeds(self):
        answers = [common.HttpError(429, "u", {"retry-after": "7"}), ok({"fine": 1})]
        fake = self.serve(lambda *a: answers.pop(0))
        self.assertEqual(common.get("http://x").json(), {"fine": 1})
        self.assertEqual(len(fake.calls), 2)
        self.assertIn(7.0, self.sleeps)

    def test_does_not_retry_404(self):
        self.serve(lambda *a: common.HttpError(404, "u"))
        with self.assertRaises(common.HttpError):
            common.get("http://x")
        self.assertEqual(self.sleeps, [])

    def test_gives_up_after_retries(self):
        fake = self.serve(lambda *a: common.HttpError(503, "u"))
        with self.assertRaises(common.HttpError):
            common.get("http://x", retries=2)
        self.assertEqual(len(fake.calls), 3)


class StorageTests(unittest.TestCase):
    def test_local_roundtrip_and_reproducible_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            store = LocalStore(d)
            rows = [item(item_id="x"), item(item_id="y")]
            data1, n = store.put_jsonl_gz("raw/a/f.jsonl.gz", rows)
            data2, _ = store.put_jsonl_gz("raw/a/g.jsonl.gz", rows)
            self.assertEqual((data1, n), (data2, 2))  # same rows -> identical bytes -> stable checksums
            self.assertEqual([r["item_id"] for r in store.iter_jsonl_gz("raw/a/f.jsonl.gz")], ["x", "y"])
            self.assertTrue(store.exists("raw/a/f.jsonl.gz"))
            self.assertEqual(store.list("raw/a/"), ["raw/a/f.jsonl.gz", "raw/a/g.jsonl.gz"])
            self.assertIsInstance(open_store(d), LocalStore)

    def test_gcs_store_uses_prefix(self):
        class Blob:
            def __init__(self, bucket, name): self.bucket, self.name = bucket, name
            def exists(self): return self.name in self.bucket.data
            def upload_from_string(self, data): self.bucket.data[self.name] = data
            def download_as_bytes(self): return self.bucket.data[self.name]

        class Bucket:
            def __init__(self): self.data = {}
            def blob(self, name): return Blob(self, name)

        class Client:
            def __init__(self): self.b = Bucket()
            def bucket(self, name): return self.b
            def list_blobs(self, bucket, prefix): return [Blob(bucket, n) for n in sorted(bucket.data) if n.startswith(prefix)]

        client = Client()
        store = GcsStore("bkt", "trends", client=client)
        store.put_json("runs/1.json", {"a": 1})
        self.assertIn("trends/runs/1.json", client.b.data)
        self.assertEqual(store.get_json("runs/1.json"), {"a": 1})
        self.assertEqual(store.list("runs/"), ["runs/1.json"])
        self.assertEqual(store.uri, "gs://bkt/trends")


class RunnerTests(HttpTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = LocalStore(self.tmp.name)

    def chunk(self, variant, fn, source="github", mode="backfill"):
        return Chunk(source, mode, variant, "2026-01-01", "2026-01-08", fn)

    def test_second_run_skips_finished_chunks(self):
        calls = []
        def fn():
            calls.append(1)
            return [item()], {}
        chunks = [self.chunk("t", fn)]
        first = runner.execute(self.store, chunks, run_date="2026-11-01")
        second = runner.execute(self.store, chunks, run_date="2026-11-02")
        self.assertEqual((first["done"], second["done"], second["skipped"]), (1, 0, 1))
        self.assertEqual(len(calls), 1)

    def test_force_refetches(self):
        chunks = [self.chunk("t", lambda: ([item()], {}))]
        runner.execute(self.store, chunks, run_date="2026-11-01")
        again = runner.execute(self.store, chunks, run_date="2026-11-01", force=True)
        self.assertEqual(again["done"], 1)

    def test_failure_is_recorded_and_run_continues(self):
        def boom():
            raise RuntimeError("nope")
        report = runner.execute(self.store, [self.chunk("bad", boom), self.chunk("good", lambda: ([item()], {}))],
                                run_date="2026-11-01")
        self.assertEqual((report["failed"], report["done"], report["status"]), (1, 1, "failed"))
        self.assertTrue(self.store.list("runs/2026-11-01/"))
        self.assertFalse(self.store.exists(self.chunk("bad", boom).key("2026-11-01")))  # failed chunk leaves no file

    def test_abort_skips_rest_of_that_source_only(self):
        def abort():
            raise AbortSource("login needed")
        chunks = [self.chunk("a", abort, source="bluesky"), self.chunk("b", lambda: ([], {}), source="bluesky"),
                  self.chunk("c", lambda: ([item()], {}), source="github")]
        report = runner.execute(self.store, chunks, run_date="2026-11-01")
        self.assertEqual((report["done"], report["failed"]), (1, 2))

    def test_daily_and_backfill_keys(self):
        self.assertEqual(self.chunk("A b", None).key("2026-11-01"), "raw/github/backfill/a-b__2026-01-01__2026-01-08.jsonl.gz")
        self.assertEqual(self.chunk("A b", None, mode="daily").key("2026-11-01"),
                         "raw/github/daily/run_date=2026-11-01/a-b__2026-01-01__2026-01-08.jsonl.gz")

    def test_max_chunks(self):
        chunks = [self.chunk(f"t{i}", lambda: ([item()], {})) for i in range(5)]
        self.assertEqual(runner.execute(self.store, chunks, run_date="2026-11-01", max_chunks=2)["done"], 2)


if __name__ == "__main__":
    unittest.main()
