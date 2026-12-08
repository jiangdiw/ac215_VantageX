import tempfile
import unittest
from datetime import date

from collect import common, runner
from collect.runner import AbortSource, Chunk
from collect.storage import GcsStore, LocalStore, open_store
from tests.helpers import HttpTestCase, ok


def item(source="github", item_id="a/b", observed="2026-10-05T03:00:00Z", query=None, **metrics):
    """Build a GitHub-style repo item with the given source, id, observed time, query and metrics (default 1 star)."""
    return common.make_item(source=source, kind="repo", item_id=item_id, title="T", url="u",
                            created_at="2026-09-01T10:00:00+02:00", observed_at=observed,
                            metrics=metrics or {"stars": 1}, query=query)


class CommonTests(unittest.TestCase):
    """Unit tests of shared helpers in collect.common: timestamp normalisation, date windows and the item schema."""
    def test_to_iso_normalises_to_utc(self):
        """Unit test: to_iso normalises timestamps to one UTC format and rejects text that is not a date.
        It converts offsets (+02:00 -> 08:00Z), pads bare dates, drops fractions, returns None for None and rejects "yesterday".
        Why: every source reports times differently; one UTC format is needed to compare and dedupe observations.
        """
        self.assertEqual(common.to_iso("2026-09-01T10:00:00+02:00"), "2026-09-01T08:00:00Z")
        self.assertEqual(common.to_iso("2026-09-01"), "2026-09-01T00:00:00Z")
        self.assertEqual(common.to_iso("2026-09-01T10:00:00.123456Z"), "2026-09-01T10:00:00Z")
        self.assertIsNone(common.to_iso(None))
        with self.assertRaises(ValueError):
            common.to_iso("yesterday")

    def test_day_chunks_cover_range_without_overlap(self):
        """Unit test: day_chunks splits 2026-01-01..01-16 into three half-open windows of at most 7 days, the last one being one day.
        Why: a gap or overlap between windows would lose or duplicate items during backfill.
        """
        chunks = list(common.day_chunks(date(2026, 1, 1), date(2026, 1, 16), 7))
        self.assertEqual(chunks[0], (date(2026, 1, 1), date(2026, 1, 8)))
        self.assertEqual(chunks[-1], (date(2026, 1, 15), date(2026, 1, 16)))
        self.assertEqual(len(chunks), 3)

    def test_make_item_keeps_only_numeric_metrics(self):
        """Unit test: make_item keeps only numeric metrics, collapses title whitespace and rejects an empty item_id.
        Metrics that are None, bool or str are dropped; int and float metrics are kept.
        Why: protects the item.v1 schema so downstream numeric code never sees booleans or text in metrics.
        """
        it = common.make_item(source="s", kind="k", item_id="1", title=" a  b ", url="u",
                              created_at="2026-01-01", observed_at="x",
                              metrics={"n": 3, "none": None, "flag": True, "text": "x"})
        self.assertEqual(it["metrics"], {"n": 3})
        self.assertEqual(it["title"], "a b")
        with self.assertRaises(ValueError):
            common.make_item(source="s", kind="k", item_id="", title="", url="", created_at="2026-01-01", observed_at="x")


class RetryTests(HttpTestCase):
    """Unit tests of the retry policy of common.get with a fake transport (rate limits, server errors, non-retryable errors)."""
    def test_retries_on_429_then_succeeds(self):
        """Unit test: after a 429 with Retry-After: 7, common.get waits 7 seconds and the second call succeeds.
        Why: APIs (arXiv, GitHub) rate-limit us; honouring Retry-After avoids failing runs and getting blocked.
        """
        answers = [common.HttpError(429, "u", {"retry-after": "7"}), ok({"fine": 1})]
        fake = self.serve(lambda *a: answers.pop(0))
        self.assertEqual(common.get("http://x").json(), {"fine": 1})
        self.assertEqual(len(fake.calls), 2)
        self.assertIn(7.0, self.sleeps)

    def test_does_not_retry_404(self):
        """Unit test: common.get raises a 404 immediately with no sleep or retry.
        Why: retrying client errors wastes time and rate-limit budget without any chance of success.
        """
        self.serve(lambda *a: common.HttpError(404, "u"))
        with self.assertRaises(common.HttpError):
            common.get("http://x")
        self.assertEqual(self.sleeps, [])

    def test_gives_up_after_retries(self):
        """Unit test: common.get with retries=2 tries a permanent 503 three times in total and then raises.
        Why: retries must be bounded so a dead server cannot hang the job forever.
        """
        fake = self.serve(lambda *a: common.HttpError(503, "u"))
        with self.assertRaises(common.HttpError):
            common.get("http://x", retries=2)
        self.assertEqual(len(fake.calls), 3)


class StorageTests(unittest.TestCase):
    """Unit test of the local and Isolation test of the Google Cloud Storage (fake client) back ends of collect.storage."""
    def test_local_roundtrip_and_reproducible_bytes(self):
        """Unit test: LocalStore writes and reads gzipped JSON lines, and the same rows always give identical bytes.
        It also checks list and exists, and that open_store returns a LocalStore for a local path.
        Why: identical bytes mean stable sha256 checksums in manifests, which data versioning relies on.
        """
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
        """Isolation test: GcsStore with a fake GCS client stores keys under its prefix but lists and reads them without it.
        For example "runs/1.json" is stored as "trends/runs/1.json".
        Why: the cloud store must behave like the local one so the same code runs in both places.
        """
        class Blob:
            """Fake GCS blob: reads and writes its bytes in the parent fake bucket's dict."""
            def __init__(self, bucket, name):
                """Remember the owning fake bucket and the object name."""
                self.bucket, self.name = bucket, name
            def exists(self):
                """Return True if the object name is stored in the fake bucket."""
                return self.name in self.bucket.data
            def upload_from_string(self, data):
                """Store `data` in the fake bucket under this blob's name."""
                self.bucket.data[self.name] = data
            def download_as_bytes(self):
                """Return the bytes stored in the fake bucket under this blob's name."""
                return self.bucket.data[self.name]

        class Bucket:
            """Fake GCS bucket: an in-memory dict of object name -> data."""
            def __init__(self):
                """Start with no stored objects."""
                self.data = {}
            def blob(self, name):
                """Return a fake Blob for `name` in this bucket."""
                return Blob(self, name)

        class Client:
            """Fake google.cloud.storage.Client that always hands out one shared in-memory fake bucket."""
            def __init__(self):
                """Create the single shared fake Bucket."""
                self.b = Bucket()
            def bucket(self, name):
                """Return the shared fake bucket, whatever the bucket name."""
                return self.b
            def list_blobs(self, bucket, prefix):
                """Return fake Blobs for the bucket's object names that start with `prefix`, sorted by name."""
                return [Blob(bucket, n) for n in sorted(bucket.data) if n.startswith(prefix)]

        client = Client()
        store = GcsStore("bkt", "trends", client=client)
        store.put_json("runs/1.json", {"a": 1})
        self.assertIn("trends/runs/1.json", client.b.data)
        self.assertEqual(store.get_json("runs/1.json"), {"a": 1})
        self.assertEqual(store.list("runs/"), ["runs/1.json"])
        self.assertEqual(store.uri, "gs://bkt/trends")


class RunnerTests(HttpTestCase):
    """Isolation tests of runner.execute with stub fetches (skipping, failures, aborts, limits) and a Unit test of Chunk.key."""
    def setUp(self):
        """A fake-HTTP test case with a fresh temp LocalStore per test."""
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = LocalStore(self.tmp.name)

    def chunk(self, variant, fn, source="github", mode="backfill"):
        """Build a 2026-01-01..2026-01-08 runner Chunk with the given variant and fetch function (default github backfill)."""
        return Chunk(source, mode, variant, "2026-01-01", "2026-01-08", fn)

    def test_second_run_skips_finished_chunks(self):
        """Isolation test: a second execute of the same backfill chunk skips it, so the stub fetch runs only once.
        done goes from 1 to 0 and skipped is 1.
        Why: idempotence lets an interrupted backfill resume without re-fetching finished windows.
        """
        calls = []
        def fn():
            """Stub fetch that counts its calls and returns one item with empty metadata."""
            calls.append(1)
            return [item()], {}
        chunks = [self.chunk("t", fn)]
        first = runner.execute(self.store, chunks, run_date="2026-11-01")
        second = runner.execute(self.store, chunks, run_date="2026-11-02")
        self.assertEqual((first["done"], second["done"], second["skipped"]), (1, 0, 1))
        self.assertEqual(len(calls), 1)

    def test_force_refetches(self):
        """Isolation test: with force=True, execute fetches an already finished chunk again (done == 1).
        Why: the --force option must override the skip so bad data can be re-downloaded.
        """
        chunks = [self.chunk("t", lambda: ([item()], {}))]
        runner.execute(self.store, chunks, run_date="2026-11-01")
        again = runner.execute(self.store, chunks, run_date="2026-11-01", force=True)
        self.assertEqual(again["done"], 1)

    def test_failure_is_recorded_and_run_continues(self):
        """Isolation test: a chunk that raises is counted as failed while the next chunk still runs.
        The run report is saved and no file is written for the failed chunk.
        Why: one bad window must not stop the run, and a missing file makes the next run retry it.
        """
        def boom():
            """Stub fetch that always raises RuntimeError, to simulate a failing chunk."""
            raise RuntimeError("nope")
        report = runner.execute(self.store, [self.chunk("bad", boom), self.chunk("good", lambda: ([item()], {}))],
                                run_date="2026-11-01")
        self.assertEqual((report["failed"], report["done"], report["status"]), (1, 1, "failed"))
        self.assertTrue(self.store.list("runs/2026-11-01/"))
        self.assertFalse(self.store.exists(self.chunk("bad", boom).key("2026-11-01")))  # failed chunk leaves no file

    def test_abort_skips_rest_of_that_source_only(self):
        """Isolation test: AbortSource from one Bluesky chunk also fails the other Bluesky chunk, while the GitHub chunk completes.
        Why: a source-wide problem (e.g. login needed) should stop that source quickly without affecting the others.
        """
        def abort():
            """Stub fetch that raises AbortSource, as if the Bluesky source needed a login."""
            raise AbortSource("login needed")
        chunks = [self.chunk("a", abort, source="bluesky"), self.chunk("b", lambda: ([], {}), source="bluesky"),
                  self.chunk("c", lambda: ([item()], {}), source="github")]
        report = runner.execute(self.store, chunks, run_date="2026-11-01")
        self.assertEqual((report["done"], report["failed"]), (1, 2))

    def test_daily_and_backfill_keys(self):
        """Unit test: Chunk.key gives raw/<source>/backfill/<slug>__start__end for backfill and adds run_date=<date>/ for daily.
        Why: deterministic backfill keys enable skipping; per-run-date daily keys keep each day's observations separate.
        """
        self.assertEqual(self.chunk("A b", None).key("2026-11-01"), "raw/github/backfill/a-b__2026-01-01__2026-01-08.jsonl.gz")
        self.assertEqual(self.chunk("A b", None, mode="daily").key("2026-11-01"),
                         "raw/github/daily/run_date=2026-11-01/a-b__2026-01-01__2026-01-08.jsonl.gz")

    def test_max_chunks(self):
        """Isolation test: execute with max_chunks=2 stops after two of five chunks.
        Why: the --max-chunks option is used for cheap smoke tests and must really limit the work.
        """
        chunks = [self.chunk(f"t{i}", lambda: ([item()], {})) for i in range(5)]
        self.assertEqual(runner.execute(self.store, chunks, run_date="2026-11-01", max_chunks=2)["done"], 2)


if __name__ == "__main__":
    unittest.main()
