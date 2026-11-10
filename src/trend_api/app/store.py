"""Loads trends.json (written by `python -m trends score`) from a local path or gs://, and reloads it when it
changes, so a new weekly file is served without a redeploy."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = "trends.v1"


class NotLoaded(RuntimeError):
    pass


def key(name: str) -> str:
    """Lookup key: case-insensitive, spaces and underscores ignored."""
    return name.strip().lower().replace(" ", "").replace("_", "")


@dataclass
class Snapshot:
    doc: dict[str, Any]
    version: str                                   # file mtime or GCS generation
    loaded_at: float
    by_key: dict[str, str] = field(default_factory=dict)        # lookup key -> name

    @property
    def meta(self) -> dict[str, Any]:
        return self.doc["meta"]

    @property
    def items(self) -> list[dict[str, Any]]:
        return self.doc["items"]


def parse(raw: bytes | str, version: str) -> Snapshot:
    doc = json.loads(raw)
    if doc.get("meta", {}).get("schema") != SCHEMA:
        raise ValueError(f"expected schema {SCHEMA}, got {doc.get('meta', {}).get('schema')}")
    snap = Snapshot(doc=doc, version=version, loaded_at=time.time())
    for item in doc["items"]:
        snap.by_key.setdefault(key(item["name"]), item["name"])
        snap.by_key.setdefault(key(item["display"]), item["name"])
    return snap


class TrendStore:
    def __init__(self, location: str | None, refresh_seconds: float = 300.0):
        self.location = location
        self.refresh_seconds = refresh_seconds
        self._snap: Snapshot | None = None
        self._checked = 0.0
        self._lock = threading.Lock()
        self.last_error: str | None = None

    @classmethod
    def from_env(cls) -> "TrendStore":
        return cls(os.environ.get("TRENDS_JSON"), float(os.environ.get("TRENDS_REFRESH_SECONDS", "300")))

    def _version(self) -> str:
        if self.location.startswith("gs://"):
            blob = self._blob()
            blob.reload()
            return str(blob.generation)
        return str(Path(self.location).stat().st_mtime_ns)

    def _blob(self):
        from google.cloud import storage
        bucket, _, path = self.location[len("gs://"):].partition("/")
        return storage.Client().bucket(bucket).blob(path)

    def _read(self) -> bytes:
        if self.location.startswith("gs://"):
            return self._blob().download_as_bytes()
        return Path(self.location).read_bytes()

    def get(self) -> Snapshot:
        """The current file; checks for a newer one at most every `refresh_seconds`. Keeps serving the last good
        file if a reload fails."""
        now = time.time()
        if self._snap is None or now - self._checked >= self.refresh_seconds:
            with self._lock:
                if self._snap is None or now - self._checked >= self.refresh_seconds:
                    self._checked = now
                    try:
                        if not self.location:
                            raise NotLoaded("TRENDS_JSON is not set")
                        version = self._version()
                        if self._snap is None or version != self._snap.version:
                            self._snap = parse(self._read(), version)
                        self.last_error = None
                    except Exception as exc:  # noqa: BLE001 - reported by /health, last good file kept
                        self.last_error = f"{type(exc).__name__}: {exc}"
        if self._snap is None:
            raise NotLoaded(self.last_error or "trends file not loaded")
        return self._snap
