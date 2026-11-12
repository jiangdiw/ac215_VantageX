"""Where collected data lives: a local folder (default) or a Google Cloud Storage prefix.

Both stores have the same small interface, so everything else is storage-agnostic. Keys are
POSIX-style relative paths such as `raw/arxiv/daily/run_date=2026-11-02/cs.CL__2026-10-30__2026-11-03.jsonl.gz`.
"""
from __future__ import annotations

import gzip
import io
import json
import os
from pathlib import Path
from typing import Any, Iterable, Iterator


class _StoreBase:
    uri: str

    # subclasses implement: exists, put_bytes, get_bytes, list
    def put_json(self, key: str, obj: Any) -> bytes:
        data = json.dumps(obj, indent=2, sort_keys=True).encode("utf-8")
        self.put_bytes(key, data)
        return data

    def get_json(self, key: str) -> Any:
        return json.loads(self.get_bytes(key).decode("utf-8"))

    def put_jsonl_gz(self, key: str, rows: Iterable[dict[str, Any]]) -> tuple[bytes, int]:
        """Write rows as gzipped JSON lines. Returns (stored bytes, row count)."""
        lines = [json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows]
        payload = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
        data = gzip.compress(payload, mtime=0)  # mtime=0 keeps the bytes (and hashes) reproducible
        self.put_bytes(key, data)
        return data, len(lines)

    def iter_jsonl_gz(self, key: str) -> Iterator[dict[str, Any]]:
        with gzip.GzipFile(fileobj=io.BytesIO(self.get_bytes(key))) as handle:  # streams: never holds the whole text
            for line in handle:
                if line.strip():
                    yield json.loads(line)


class LocalStore(_StoreBase):
    def __init__(self, root: str | os.PathLike[str]):
        self.root = Path(root)
        self.uri = str(self.root)

    def _path(self, key: str) -> Path:
        return self.root / key

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def put_bytes(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)  # atomic: readers never see a half-written file

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def list(self, prefix: str = "") -> list[str]:
        base = self.root
        if not base.exists():
            return []
        keys = [
            p.relative_to(base).as_posix()
            for p in base.rglob("*")
            if p.is_file() and not p.name.endswith(".tmp")
        ]
        return sorted(k for k in keys if k.startswith(prefix))


class GcsStore(_StoreBase):
    """Google Cloud Storage backend. Needs `google-cloud-storage` and Application Default Credentials."""

    def __init__(self, bucket: str, prefix: str = "", client: Any = None):
        if client is None:
            from google.cloud import storage  # imported lazily: only the container needs it

            client = storage.Client()
        self._client = client
        self._bucket = client.bucket(bucket)
        self._prefix = prefix.strip("/")
        self.uri = f"gs://{bucket}/{self._prefix}".rstrip("/")

    def _name(self, key: str) -> str:
        return f"{self._prefix}/{key}" if self._prefix else key

    def exists(self, key: str) -> bool:
        return self._bucket.blob(self._name(key)).exists()

    def put_bytes(self, key: str, data: bytes) -> None:
        self._bucket.blob(self._name(key)).upload_from_string(data)

    def get_bytes(self, key: str) -> bytes:
        return self._bucket.blob(self._name(key)).download_as_bytes()

    def list(self, prefix: str = "") -> list[str]:
        strip = len(self._prefix) + 1 if self._prefix else 0
        blobs = self._client.list_blobs(self._bucket, prefix=self._name(prefix))
        return sorted(b.name[strip:] for b in blobs)


def open_store(uri: str) -> _StoreBase:
    """`gs://bucket/prefix` opens Cloud Storage; anything else is a local folder."""
    if uri.startswith("gs://"):
        bucket, _, prefix = uri[len("gs://"):].partition("/")
        return GcsStore(bucket, prefix)
    return LocalStore(uri)
