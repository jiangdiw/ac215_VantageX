"""Peer-snapshot aggregates the API serves next to the index: the overview's format card.

deploy/vm/peer-stats.sh publishes one file per snapshot, `<PEER_STATS_PREFIX>/<snapshot>/format_stats.json`
(default prefix gs://vantagex-ac215-data/peers). The API reads the file of the snapshot its index holds, so the card
always describes the posts retrieval uses. A gs:// prefix is read through the Cloud Storage JSON API with the VM's
service-account token (metadata server, standard library only); any other prefix is a local folder (dev, tests).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_PREFIX = "gs://vantagex-ac215-data/peers"
METADATA_TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
TIMEOUT_S = 5


class StatsNotFound(Exception):
    """No stats file for this snapshot (peer-stats.sh has not run for it)."""


def _get(url: str, headers: dict[str, str]) -> bytes:
    """GET a URL and return the body; urllib raises HTTPError on a non-2xx answer."""
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:  # noqa: S310 (fixed Google hosts)
        return res.read()


def read_gcs(uri: str, get=_get) -> bytes:
    """Read gs://bucket/object with the runtime service account's token; StatsNotFound on 404."""
    bucket, _, name = uri.removeprefix("gs://").partition("/")
    token = json.loads(get(METADATA_TOKEN_URL, {"Metadata-Flavor": "Google"}))["access_token"]
    url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{urllib.parse.quote(name, safe='')}?alt=media"
    try:
        return get(url, {"Authorization": f"Bearer {token}"})
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise StatsNotFound(uri) from exc
        raise


class FormatStatsStore:
    """Loads `<prefix>/<data_version>/format_stats.json` once per data version and keeps it in memory."""

    def __init__(self, prefix: str | None = None, read_gcs=read_gcs):
        """`prefix` defaults to PEER_STATS_PREFIX or the project bucket; `read_gcs` is injectable for tests."""
        self.prefix = (prefix or os.environ.get("PEER_STATS_PREFIX") or DEFAULT_PREFIX).rstrip("/")
        self._read_gcs = read_gcs
        self._cache: dict[str, dict] = {}

    def get(self, data_version: str) -> dict:
        """The stats of `data_version`; StatsNotFound when no file exists, ValueError when it is not valid JSON."""
        if data_version not in self._cache:
            path = f"{self.prefix}/{data_version}/format_stats.json"
            if path.startswith("gs://"):
                raw = self._read_gcs(path)
            else:
                try:
                    with open(path, "rb") as f:
                        raw = f.read()
                except FileNotFoundError as exc:
                    raise StatsNotFound(path) from exc
            self._cache[data_version] = json.loads(raw)
        return self._cache[data_version]
