"""Unit and Isolation tests for app/stats.py and GET /stats/formats: the format card of the loaded peer snapshot.

Synthetic aggregates only; GCS and the metadata server are faked (no network). Run from src/api:
uv run --group dev python -m unittest tests.test_stats -v
"""
import json
import os
import tempfile
import unittest
import urllib.error

from fastapi.testclient import TestClient

import app.main as main
from app.drafting import MockDrafter
from app.stats import METADATA_TOKEN_URL, FormatStatsStore, StatsNotFound, read_gcs

STATS = {"data_version": "20261206-synthetic", "computed_at": "2026-12-06", "note": "synthetic", "posts_input": 12,
         "posts_kept": 10, "authors": 3, "posts_labeled": 9,
         "rows": [{"format": "Image", "posts": 4, "median_ratio": 1.2, "share_above": 0.75}]}


class FakeIndex:
    """A ready index that reports `data_version` (the snapshot the ingest job loaded)."""

    def __init__(self, data_version):
        """Remember the version to report."""
        self.data_version = data_version


class FakeGet:
    """Stands in for stats._get: answers the metadata token request, then the object with `body` or an HTTP error."""

    def __init__(self, body=None, status=200):
        """`body` is returned for the object; a non-200 `status` raises HTTPError like urllib does."""
        self.body, self.status, self.calls = body, status, []

    def __call__(self, url, headers):
        """Record the call and answer it."""
        self.calls.append((url, headers))
        if url == METADATA_TOKEN_URL:
            return json.dumps({"access_token": "t"}).encode()
        if self.status != 200:
            raise urllib.error.HTTPError(url, self.status, "error", {}, None)
        return json.dumps(self.body).encode()


class TestReadGcs(unittest.TestCase):
    """Unit tests for read_gcs(): one object through the Cloud Storage JSON API."""

    def test_sends_token_and_encodes_object_name(self):
        """Unit test: read_gcs asks the metadata server for a token and GETs the URL-encoded object with it.

        Why: the JSON API needs the object name as one encoded segment, and the VM's service account is the only credential.
        """
        get = FakeGet(STATS)
        self.assertEqual(json.loads(read_gcs("gs://b/peers/s1/format_stats.json", get=get)), STATS)
        url, headers = get.calls[1]
        self.assertEqual(url, "https://storage.googleapis.com/storage/v1/b/b/o/peers%2Fs1%2Fformat_stats.json?alt=media")
        self.assertEqual(headers, {"Authorization": "Bearer t"})

    def test_missing_object_is_stats_not_found(self):
        """Unit test: a 404 from GCS becomes StatsNotFound; other HTTP errors are raised as they are.

        Why: the endpoint answers 404 ("not published yet") for a missing file but 502 for an outage.
        """
        with self.assertRaises(StatsNotFound):
            read_gcs("gs://b/x.json", get=FakeGet(status=404))
        with self.assertRaises(urllib.error.HTTPError):
            read_gcs("gs://b/x.json", get=FakeGet(status=403))


class TestStore(unittest.TestCase):
    """Unit tests for FormatStatsStore: the file of a data version, read once."""

    def test_reads_versioned_file_from_local_prefix_once(self):
        """Unit test: the store reads <prefix>/<version>/format_stats.json and serves later calls from memory.

        Why: each snapshot keeps its own file (versioning), and the API should not hit GCS on every page view.
        """
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "s1"))
            with open(os.path.join(d, "s1", "format_stats.json"), "w") as f:
                json.dump(STATS, f)
            store = FormatStatsStore(prefix=d)
            self.assertEqual(store.get("s1"), STATS)
            os.remove(os.path.join(d, "s1", "format_stats.json"))
            self.assertEqual(store.get("s1"), STATS)
            with self.assertRaises(StatsNotFound):
                store.get("s2")


class TestEndpoint(unittest.TestCase):
    """Isolation tests for GET /stats/formats with a fake index and a fake GCS."""

    def setUp(self):
        """Remember the app state other tests set, so this class leaves it as it was."""
        self._saved = {k: getattr(main.app.state, k) for k in ("index", "drafter", "stats") if hasattr(main.app.state, k)}

    def tearDown(self):
        """Restore the remembered app state."""
        for k in ("index", "drafter", "stats"):
            if k in self._saved:
                setattr(main.app.state, k, self._saved[k])
            elif hasattr(main.app.state, k):
                delattr(main.app.state, k)

    def client(self, version, get):
        """A test client whose index holds `version` and whose stats come from a fake GCS."""
        main.app.state.index = FakeIndex(version)
        main.app.state.drafter = MockDrafter()
        main.app.state.stats = FormatStatsStore(prefix="gs://b/peers", read_gcs=lambda uri: read_gcs(uri, get=get))
        return TestClient(main.app)

    def test_serves_stats_of_the_loaded_snapshot(self):
        """Isolation test: the endpoint returns the file of the index's data version.

        Why: the card must describe the same snapshot retrieval uses, not whatever was published last.
        """
        get = FakeGet(STATS)
        with self.client("20261206-synthetic", get) as c:
            res = c.get("/stats/formats")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["rows"][0]["format"], "Image")
        self.assertIn("peers%2F20261206-synthetic%2Fformat_stats.json", get.calls[1][0])

    def test_unpublished_and_unreachable_stats(self):
        """Isolation test: no file gives 404, a GCS failure gives 502.

        Why: the web app shows "not available" in both cases, and the status tells an operator which one it is.
        """
        with self.client("s-missing", FakeGet(status=404)) as c:
            self.assertEqual(c.get("/stats/formats").status_code, 404)
        with self.client("s-denied", FakeGet(status=403)) as c:
            self.assertEqual(c.get("/stats/formats").status_code, 502)


if __name__ == "__main__":
    unittest.main()
