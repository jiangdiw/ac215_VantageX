"""Tests of the gs:// paths used on Vertex AI: reading a data version from Cloud Storage (load.resolve_version), the cloud
helpers (copy between local paths and gs://, local pass-through of input/output folders, W&B key from Secret Manager), and
the small row parsers in load.py that only real data reaches.

Cloud Storage and Secret Manager are replaced by in-memory fakes installed in sys.modules; nothing touches the network.
Run:  cd src/trends && uv run --python 3.12 --group dev pytest -q tests/test_gcs_load.py
"""
from __future__ import annotations

import os
import sys
import types

import pytest

from trends import cloud, load

from .helpers import write_version
from .test_cloud import FakeClient


def install_google_module(monkeypatch, name: str, module: types.ModuleType) -> None:
    """Make `from google.cloud import <name>` return `module` for this test, whether or not google-cloud is installed."""
    google = sys.modules.get("google") or types.ModuleType("google")
    google_cloud = sys.modules.get("google.cloud") or types.ModuleType("google.cloud")
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.cloud", google_cloud)
    monkeypatch.setattr(google, "cloud", google_cloud, raising=False)
    monkeypatch.setattr(google_cloud, name, module, raising=False)
    monkeypatch.setitem(sys.modules, f"google.cloud.{name}", module)


class SizedBlob:
    """Fake listed blob with a name, a size and a download that records itself and writes fixed bytes."""

    def __init__(self, name: str, data: bytes, downloads: list[str]):
        """Remember the object name, its bytes and the shared list that records downloads."""
        self.name, self.data, self.size, self.downloads = name, data, len(data), downloads

    def download_to_filename(self, path: str) -> None:
        """Write the blob's bytes to `path` and record the object name as downloaded."""
        self.downloads.append(self.name)
        with open(path, "wb") as f:
            f.write(self.data)


class ListingClient:
    """Fake storage.Client whose list_blobs returns fixed SizedBlobs and records the bucket and prefix asked for."""

    def __init__(self, blobs: list[SizedBlob]):
        """Remember the blobs to list; `calls` collects (bucket, prefix) of each listing."""
        self.blobs, self.calls = blobs, []

    def list_blobs(self, bucket: str, prefix: str = ""):
        """Return the fixed blobs whose names start with `prefix` and record the call."""
        self.calls.append((bucket, prefix))
        return [b for b in self.blobs if b.name.startswith(prefix)]


@pytest.fixture()
def fake_storage(monkeypatch):
    """Fixture: installs a fake google.cloud.storage whose Client() returns one shared ListingClient; returns a setter for its blobs."""
    downloads: list[str] = []
    state = {"client": ListingClient([])}
    module = types.ModuleType("google.cloud.storage")
    module.Client = lambda: state["client"]
    install_google_module(monkeypatch, "storage", module)

    def set_blobs(blobs: dict[str, bytes]) -> ListingClient:
        """Replace the listed objects with `blobs` ({object name: bytes}) and return the client."""
        state["client"] = ListingClient([SizedBlob(n, d, downloads) for n, d in blobs.items()])
        return state["client"]

    set_blobs.downloads = downloads
    return set_blobs


VERSION = "trends/frozen/20261102"


def version_blobs() -> dict[str, bytes]:
    """Objects of a fake gs:// data version: two data files, a history file, a sub-folder object and the folder marker."""
    return {f"{VERSION}/": b"", f"{VERSION}/manifest.json": b'{"snapshot": "s"}', f"{VERSION}/arxiv.jsonl.gz": b"gz-bytes",
            f"{VERSION}/arxiv.history.jsonl.gz": b"old", f"{VERSION}/raw/part-0.json": b"raw"}


def test_local_version_without_manifest_raises_with_dvc_hint(tmp_path):
    """Unit test: resolve_version on a local folder without manifest.json raises FileNotFoundError that suggests dvc pull.

    Why: a missing local data version is the usual first-run mistake; the error must say how to fetch it instead of failing later.
    """
    with pytest.raises(FileNotFoundError, match="dvc pull"):
        load.resolve_version(str(tmp_path))
    write_version(tmp_path / "v", [])
    assert load.resolve_version(str(tmp_path / "v")) == tmp_path / "v"


def test_gs_version_downloads_top_level_files_into_cache_dir(fake_storage, tmp_path):
    """Isolation test: resolve_version on gs:// downloads the version's top-level files into <cache_dir>/<version>, skipping sub-folders and history files.

    Why: Vertex AI jobs read frozen data versions straight from the bucket; history files and sub-folders are large and not needed.
    """
    client = fake_storage(version_blobs())
    folder = load.resolve_version(f"gs://bkt/{VERSION}/", cache_dir=str(tmp_path / "cache"))
    assert folder == tmp_path / "cache" / "20261102"
    assert client.calls == [("bkt", f"{VERSION}/")]
    assert sorted(p.name for p in folder.iterdir()) == ["arxiv.jsonl.gz", "manifest.json"]
    assert (folder / "arxiv.jsonl.gz").read_bytes() == b"gz-bytes"
    assert sorted(fake_storage.downloads) == [f"{VERSION}/arxiv.jsonl.gz", f"{VERSION}/manifest.json"]


def test_gs_version_skips_files_already_cached_with_same_size(fake_storage, tmp_path, monkeypatch):
    """Isolation test: resolve_version uses TRENDS_CACHE and re-downloads only cached files whose size differs from the blob.

    Why: the cache saves repeated multi-GB downloads across runs, yet a truncated or changed file must still be refreshed.
    """
    monkeypatch.setenv("TRENDS_CACHE", str(tmp_path / "env-cache"))
    cached = tmp_path / "env-cache" / "20261102"
    cached.mkdir(parents=True)
    (cached / "manifest.json").write_bytes(b'{"snapshot": "s"}')    # same size: kept
    (cached / "arxiv.jsonl.gz").write_bytes(b"short")               # different size: downloaded again
    fake_storage(version_blobs())
    assert load.resolve_version(f"gs://bkt/{VERSION}") == cached
    assert fake_storage.downloads == [f"{VERSION}/arxiv.jsonl.gz"]
    assert (cached / "arxiv.jsonl.gz").read_bytes() == b"gz-bytes"


def test_parse_day_handles_missing_and_malformed_values():
    """Unit test: _parse_day returns None for empty or unparseable timestamps and the date for ISO timestamps ending in Z.

    Why: collected rows sometimes lack or garble created_at; those rows must be counted as outside the window, not crash the load.
    """
    assert load._parse_day(None) is None
    assert load._parse_day("") is None
    assert load._parse_day("not a date") is None
    assert str(load._parse_day("2026-03-02T12:00:00Z")) == "2026-03-02"


def test_names_of_reads_the_right_fields_per_source():
    """Unit test: names_of searches only the title of Hacker News items and the model id plus base_model tags of Hugging Face items.

    Why: Hacker News story text is mostly HTML noise, and fine-tunes must count toward their base model's trend.
    """
    hn = load.names_of({"source": "hackernews", "title": "SparseRL released", "text": "Qwen3 is also mentioned"})
    assert "sparserl" in hn and "qwen3" not in hn
    hf = load.names_of({"source": "huggingface", "item_id": "someone/SmolLM-ft", "title": "",
                        "tags": ["base_model:finetune:Qwen/Qwen3-8B", "license:mit"]})
    base = load.names_of({"source": "huggingface", "item_id": "Qwen/Qwen3-8B", "title": "", "tags": []})
    assert set(base) <= set(hf)
    assert len(hf) > len(base)


def test_copy_between_gs_and_local_paths(tmp_path):
    """Isolation test: cloud.copy does a server-side copy gs -> gs, uploads local -> gs, downloads gs -> local, on a fake client.

    Why: the CLI copy command publishes results between buckets and the laptop; each direction uses a different API call.
    """
    client = FakeClient()
    client.store[("src", "trends/run/a.json")] = b"A"
    cloud.copy("gs://src/trends/run/a.json", "gs://dst/trends/pub/a.json", client=client)
    assert client.store[("dst", "trends/pub/a.json")] == b"A"
    local = tmp_path / "f.txt"
    local.write_text("F")
    cloud.copy(str(local), "gs://dst/trends/f.txt", client=client)
    assert client.store[("dst", "trends/f.txt")] == b"F"
    dest = tmp_path / "deep" / "down" / "a.json"
    cloud.copy("gs://dst/trends/pub/a.json", str(dest), client=client)
    assert dest.read_bytes() == b"A"


def test_copy_between_local_paths(tmp_path):
    """Unit test: cloud.copy copies a local folder recursively into an existing folder and a local file into a new parent folder.

    Why: the same copy command runs on a laptop without Cloud Storage; local copies must not need a client.
    """
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "x.txt").write_text("X")
    (tmp_path / "dest").mkdir()
    cloud.copy(str(src), str(tmp_path / "dest"))
    assert (tmp_path / "dest" / "sub" / "x.txt").read_text() == "X"
    cloud.copy(str(src / "sub" / "x.txt"), str(tmp_path / "new" / "y.txt"))
    assert (tmp_path / "new" / "y.txt").read_text() == "X"


def test_local_paths_pass_through_unchanged(tmp_path):
    """Unit test: input_dir, output_dir and output_file yield a local path unchanged and do not touch Cloud Storage.

    Why: on a laptop every step runs on plain folders; the context managers must be no-ops there.
    """
    with cloud.input_dir(str(tmp_path)) as a, cloud.output_dir(str(tmp_path / "o")) as b, \
            cloud.output_file(str(tmp_path / "f.json")) as c:
        assert (a, b, c) == (str(tmp_path), str(tmp_path / "o"), str(tmp_path / "f.json"))


def test_pull_skips_folder_marker_objects(tmp_path):
    """Isolation test: cloud.pull downloads real objects and skips "folder/" marker objects created by the console.

    Why: buckets edited in the Cloud console contain zero-byte folder markers, which cannot be written as files.
    """
    client = FakeClient()
    client.store[("b", "trends/x/sub/")] = b""
    client.store[("b", "trends/x/sub/a.txt")] = b"A"
    cloud.pull("gs://b/trends/x", tmp_path, client=client)
    assert (tmp_path / "sub" / "a.txt").read_bytes() == b"A"


def test_client_builds_a_storage_client(monkeypatch):
    """Isolation test: cloud._client imports google.cloud.storage lazily and returns its Client().

    Why: the gcs extra is optional; the import must happen only when a gs:// path is used.
    """
    module = types.ModuleType("google.cloud.storage")
    module.Client = lambda: "client"
    install_google_module(monkeypatch, "storage", module)
    assert cloud._client() == "client"


def test_load_wandb_key_reads_secret_manager(monkeypatch):
    """Isolation test: load_wandb_key sets WANDB_API_KEY from the named Secret Manager version and logs the secret name, not the key.

    Why: Vertex AI jobs get the W&B key from Secret Manager; it must never appear in the job logs.
    """
    asked = []

    class FakeSecretClient:
        """Fake SecretManagerServiceClient returning a fixed payload and recording the version asked for."""

        def access_secret_version(self, name):
            """Record `name` and return an object with payload.data holding the key bytes."""
            asked.append(name)
            return types.SimpleNamespace(payload=types.SimpleNamespace(data=b" secret-key \n"))

    module = types.ModuleType("google.cloud.secretmanager")
    module.SecretManagerServiceClient = FakeSecretClient
    install_google_module(monkeypatch, "secretmanager", module)
    monkeypatch.delenv("WANDB_API_KEY", raising=False)
    name = "projects/p/secrets/wandb/versions/latest"
    monkeypatch.setenv("WANDB_API_KEY_SECRET", name)
    logs = []
    cloud.load_wandb_key(log=logs.append)
    assert asked == [name]
    assert os.environ["WANDB_API_KEY"] == "secret-key"
    assert logs == ["W&B API key read from projects/p/secrets/wandb"]
    cloud.load_wandb_key(log=logs.append)                           # key already set: nothing more is read
    assert asked == [name]
