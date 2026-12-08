"""TrendStore tests: key(), parse(), refresh/reload rules, from_env() and the gs:// path with a fake GCS client.

Contains Unit tests (key, parse, TrendStore on a local temp file, from_env) and Isolation tests (the gs:// location with
`google.cloud.storage` replaced by an in-memory fake, so no real GCS is touched).

Run from src/trend_api:  uv run --python 3.12 --group dev pytest -q
"""
import json
import os
import sys
import types

import pytest

from app import store
from app.store import NotLoaded, TrendStore, key, parse


def doc(as_of="2026-11-02", schema="trends.v1"):
    """Build a minimal trends.v1 document with two items (SparseRL and Tab_Zoo) for store tests."""
    items = [{"rank": 1, "name": "sparserl", "display": "SparseRL"},
             {"rank": 2, "name": "tabzoo", "display": "Tab Zoo"}]
    return {"meta": {"schema": schema, "as_of_week": as_of}, "items": items, "series": {}}


def write(path, as_of="2026-11-02", mtime_ns=None):
    """Write doc(as_of) to path and optionally force its mtime so version changes are deterministic."""
    path.write_text(json.dumps(doc(as_of)))
    if mtime_ns is not None:
        os.utime(path, ns=(mtime_ns, mtime_ns))


def test_key_normalizes_case_spaces_and_underscores():
    """Unit test: key() maps different spellings of a name (case, spaces, underscores, padding) to the same lookup key.
    Why: /trends/{name} lookups must find 'Tab Zoo', 'tab_zoo' and 'TABZOO' as the same trend."""
    assert key("Tab Zoo") == key("tab_zoo") == key("  TABZOO ") == "tabzoo"


def test_parse_rejects_wrong_schema():
    """Unit test: parse() raises ValueError when meta.schema is not trends.v1.
    Why: an old or foreign file must not be served as if it had the expected layout."""
    with pytest.raises(ValueError, match="trends.v1"):
        parse(json.dumps(doc(schema="trends.v0")), "v1")


def test_parse_builds_lookup_for_name_and_display():
    """Unit test: parse() returns a Snapshot whose by_key maps both the name and the display spelling to the item name.
    Why: the API resolves user-typed names through by_key, so both spellings must be indexed."""
    snap = parse(json.dumps(doc()), "v7")
    assert snap.version == "v7"
    assert snap.meta["as_of_week"] == "2026-11-02"
    assert len(snap.items) == 2
    assert snap.by_key[key("Tab Zoo")] == "tabzoo"
    assert snap.by_key[key("SparseRL")] == "sparserl"


@pytest.mark.parametrize("location", [None, ""])
def test_get_raises_not_loaded_without_location(location):
    """Unit test: TrendStore.get() raises NotLoaded mentioning TRENDS_JSON when the location is None or empty.
    Why: a missing configuration must surface as 'not ready' (503) with a clear reason instead of a crash."""
    s = TrendStore(location)
    with pytest.raises(NotLoaded, match="TRENDS_JSON"):
        s.get()
    assert "TRENDS_JSON is not set" in s.last_error


def test_get_does_not_reread_within_refresh_window(tmp_path):
    """Unit test: within refresh_seconds TrendStore.get() returns the cached snapshot even after the file changed.
    Why: the file is checked at most every refresh_seconds so each request does not hit disk or GCS."""
    path = tmp_path / "trends.json"
    write(path, "2026-11-02", mtime_ns=1_000_000_000)
    s = TrendStore(str(path), refresh_seconds=3600)
    first = s.get()
    write(path, "2026-11-09", mtime_ns=2_000_000_000)
    assert s.get() is first
    assert s.get().meta["as_of_week"] == "2026-11-02"


def test_get_reloads_when_version_changes(tmp_path):
    """Unit test: TrendStore.get() reloads the file when its mtime changes and keeps the snapshot when it does not.
    Why: a new weekly trends.json must be served without a redeploy, but unchanged files should not be re-parsed."""
    path = tmp_path / "trends.json"
    write(path, "2026-11-02", mtime_ns=1_000_000_000)
    s = TrendStore(str(path), refresh_seconds=0)
    first = s.get()
    assert s.get() is first  # same mtime -> same snapshot object
    write(path, "2026-11-09", mtime_ns=2_000_000_000)
    assert s.get().meta["as_of_week"] == "2026-11-09"
    assert s.last_error is None


def test_failed_reload_keeps_last_good_snapshot(tmp_path):
    """Unit test: when the new file is broken, TrendStore.get() keeps serving the last good snapshot and sets last_error.
    Why: a bad upload must not take the API down; /health reports the error while old data stays available."""
    path = tmp_path / "trends.json"
    write(path, "2026-11-02", mtime_ns=1_000_000_000)
    s = TrendStore(str(path), refresh_seconds=0)
    good = s.get()
    path.write_text("{not json")
    os.utime(path, ns=(2_000_000_000, 2_000_000_000))
    assert s.get() is good
    assert s.last_error.startswith("JSONDecodeError")


def test_from_env_reads_location_and_refresh(monkeypatch):
    """Unit test: TrendStore.from_env() takes the location from TRENDS_JSON and the interval from TRENDS_REFRESH_SECONDS.
    Why: Cloud Run configures the store only through environment variables."""
    monkeypatch.setenv("TRENDS_JSON", "gs://bucket/trends.json")
    monkeypatch.setenv("TRENDS_REFRESH_SECONDS", "42")
    s = TrendStore.from_env()
    assert (s.location, s.refresh_seconds) == ("gs://bucket/trends.json", 42.0)
    monkeypatch.delenv("TRENDS_JSON")
    monkeypatch.delenv("TRENDS_REFRESH_SECONDS")
    s = TrendStore.from_env()
    assert (s.location, s.refresh_seconds) == (None, 300.0)


class FakeBlob:
    """In-memory stand-in for a google.cloud.storage Blob: a generation number, reload() and download_as_bytes()."""

    def __init__(self):
        """Start with generation 0, no content, and zeroed reload/download counters."""
        self.generation, self.data, self.reloads, self.downloads = 0, b"", 0, 0

    def reload(self):
        """Count a metadata refresh (the real Blob fetches the current generation here)."""
        self.reloads += 1

    def download_as_bytes(self):
        """Count a download and return the current content."""
        self.downloads += 1
        return self.data

    def put(self, data):
        """Replace the object content and bump the generation, as a new upload to GCS would."""
        self.data, self.generation = data, self.generation + 1


@pytest.fixture()
def fake_gcs(monkeypatch):
    """Fixture: install a fake `google.cloud.storage` module whose Client().bucket(b).blob(p) returns one shared FakeBlob.
    Yields (blob, calls) where calls records the (bucket, path) pairs requested."""
    blob, calls = FakeBlob(), []

    class Bucket:
        """Fake bucket that records which object path was asked for."""

        def __init__(self, name):
            """Remember the bucket name."""
            self.name = name

        def blob(self, path):
            """Record (bucket, path) and return the shared FakeBlob."""
            calls.append((self.name, path))
            return blob

    class Client:
        """Fake storage.Client returning Bucket objects."""

        def bucket(self, name):
            """Return a fake Bucket for name."""
            return Bucket(name)

    storage = types.ModuleType("google.cloud.storage")
    storage.Client = Client
    google = sys.modules.get("google") or types.ModuleType("google")
    cloud = types.ModuleType("google.cloud")
    cloud.storage = storage
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setattr(google, "cloud", cloud, raising=False)
    monkeypatch.setitem(sys.modules, "google.cloud", cloud)
    monkeypatch.setitem(sys.modules, "google.cloud.storage", storage)
    yield blob, calls


def test_gcs_location_loads_from_bucket_path(fake_gcs):
    """Isolation test: a gs:// TrendStore loads trends.json through a fake google.cloud.storage client.
    Checks the bucket/object split and that the generation becomes the snapshot version.
    Why: gs:// is the production path on Cloud Run and must read the right object without real GCS in tests."""
    blob, calls = fake_gcs
    blob.put(json.dumps(doc()).encode())
    s = TrendStore("gs://my-bucket/out/trends.json", refresh_seconds=0)
    snap = s.get()
    assert snap.meta["as_of_week"] == "2026-11-02"
    assert snap.version == "1"
    assert calls[0] == ("my-bucket", "out/trends.json")
    assert blob.reloads == 1 and blob.downloads == 1


def test_gcs_reloads_only_when_generation_changes(fake_gcs):
    """Isolation test: a gs:// TrendStore downloads again only after the fake blob's generation changes.
    Why: re-downloading an unchanged object on every check would waste GCS reads; a new upload must still be picked up."""
    blob, _ = fake_gcs
    blob.put(json.dumps(doc()).encode())
    s = TrendStore("gs://my-bucket/trends.json", refresh_seconds=0)
    first = s.get()
    assert s.get() is first
    assert blob.downloads == 1 and blob.reloads == 2
    blob.put(json.dumps(doc("2026-11-09")).encode())
    assert s.get().meta["as_of_week"] == "2026-11-09"
    assert blob.downloads == 2


def test_gcs_broken_upload_keeps_last_good_file(fake_gcs):
    """Isolation test: when a new gs:// generation is not valid trends.v1, the store keeps the previous snapshot and sets last_error.
    Why: a broken weekly upload must not break the live API; the error is surfaced via /health instead."""
    blob, _ = fake_gcs
    blob.put(json.dumps(doc()).encode())
    s = TrendStore("gs://my-bucket/trends.json", refresh_seconds=0)
    good = s.get()
    blob.put(json.dumps(doc(schema="trends.v0")).encode())
    assert s.get() is good
    assert s.last_error.startswith("ValueError")
    blob.put(json.dumps(doc("2026-11-16")).encode())
    assert s.get().meta["as_of_week"] == "2026-11-16"
    assert s.last_error is None


def test_schema_constant_is_trends_v1():
    """Unit test: the store's expected schema constant is 'trends.v1'.
    Why: the scorer writes trends.v1; a silent change here would reject every production file."""
    assert store.SCHEMA == "trends.v1"
