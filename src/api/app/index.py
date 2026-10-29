"""Peer-post index: semantic search over the Chroma collection built by src/ingest, plus knn(x)."""
from __future__ import annotations

import os
import re
import time
from typing import Any

from .embedder import collection_name
from .schemas import Knn, RetrievedPost


class IndexNotReady(RuntimeError):
    """The collection does not exist yet (ingest has not run)."""


def _url(post_id: str, author: str) -> str | None:
    # Bluesky ids are AT-URIs: at://<did>/app.bsky.feed.post/<rkey>. The sample ids (like "s0001") get no link.
    m = re.fullmatch(r"at://(did:[^/]+)/app\.bsky\.feed\.post/([A-Za-z0-9]+)", post_id)
    return f"https://bsky.app/profile/{m.group(1)}/post/{m.group(2)}" if m else None


def knn_feature(neighbors: list[tuple[float, float | None]], k: int = 20) -> Knn:
    """Similarity-weighted mean y of the k most similar labeled posts (same rule as src/retrieve/knn.py)."""
    usable = sorted(((max(s, 0.0), y) for s, y in neighbors if y is not None), key=lambda t: t[0], reverse=True)[:k]
    weight = sum(w for w, _ in usable)
    if not usable or weight == 0:
        return Knn(value=None, n_used=len(usable))
    return Knn(value=sum(w * y for w, y in usable) / weight, n_used=len(usable))


class PeerIndex:
    def __init__(self, client: Any, embedder: Any, model_name: str):
        self.client = client
        self.embedder = embedder
        self.name = collection_name(model_name)
        self._collection = None
        self._data_version: str | None = None

    @property
    def collection(self):
        if self._collection is None:
            try:
                self._collection = self.client.get_collection(self.name)
            except Exception as exc:  # chromadb raises a generic error for a missing collection
                raise IndexNotReady(f"collection {self.name!r} not found; run the ingest job") from exc
        return self._collection

    @property
    def data_version(self) -> str:
        if self._data_version is None:
            got = self.collection.get(limit=1, include=["metadatas"])
            metas = got.get("metadatas") or []
            self._data_version = (metas[0] or {}).get("data_version", "unknown") if metas else "empty"
        return self._data_version

    def count(self) -> int:
        return self.collection.count()

    def _query(self, vec: list[float], n: int, where: dict | None = None) -> list[tuple[str, dict, float]]:
        res = self.collection.query(
            query_embeddings=[vec], n_results=n, where=where, include=["documents", "metadatas", "distances"]
        )
        rows, seen = [], set()
        for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
            pid = meta["post_id"]
            if pid in seen:  # long posts have several chunks; keep the closest one
                continue
            seen.add(pid)
            rows.append((doc, meta, 1.0 - dist))
        return rows

    def search(self, query: str, k: int) -> tuple[list[RetrievedPost], Knn]:
        vec = self.embedder.embed_queries([query])[0]
        rows = self._query(vec, n=min(k * 4, 100))[:k]
        posts = [
            RetrievedPost(
                post_id=m["post_id"],
                author=m["author"],
                author_followers=m.get("author_followers"),
                created_at=m["created_at"],
                text=doc,
                similarity=round(sim, 4),
                y=m.get("y"),
                likes=m["likes"],
                reposts=m["reposts"],
                replies=m["replies"],
                quotes=m["quotes"],
                url=_url(m["post_id"], m["author"]),
            )
            for doc, m, sim in rows
        ]
        # knn(x): labeled posts from the last KNN_WINDOW_DAYS days (design: 30); 0 disables the window.
        days = int(os.environ.get("KNN_WINDOW_DAYS", "30"))
        where: dict = {"has_label": True}
        if days > 0:
            where = {"$and": [where, {"created_ts": {"$gte": int(time.time()) - days * 86400}}]}
        labeled = self._query(vec, n=60, where=where)
        knn = knn_feature([(sim, m.get("y")) for _, m, sim in labeled], k=20)
        return posts, knn
