"""VantageX ML API.

GET  /health    readiness: index size, data version, drafter in use
GET  /stats/formats  the format card of the loaded peer snapshot (published to GCS by deploy/vm/peer-stats.sh)
POST /retrieve  {query, k}                         -> similar peer posts + knn(x)
POST /draft     {idea, n, context_k, sources: [{material_id, title, text}]}
                -> candidate posts grounded in the author's publishable sources + similar peer posts
                (the web app stores the sources and sends their text; this service keeps nothing per user)

Internal service: only the web app calls it (server-side). Configuration via env:
CHROMA_HOST, CHROMA_PORT, EMBED_MODEL, ANTHROPIC_API_KEY (unset = mock drafts), CLAUDE_MODEL, CLAUDE_EFFORT,
PEER_STATS_PREFIX (default gs://vantagex-ac215-data/peers).
"""
from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager

import chromadb
from fastapi import FastAPI, HTTPException

from .drafting import ClaudeDrafter, DraftError, MockDrafter
from .embedder import get_embedder
from .index import IndexNotReady, PeerIndex
from .schemas import (DraftEvidence, DraftRequest, DraftResponse, FormatStats, RetrieveRequest, RetrieveResponse,
                      SourceInfo)
from .stats import FormatStatsStore, StatsNotFound

log = logging.getLogger("vantagex.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def connect_chroma(host: str, port: int, retries: int = 30, delay: float = 2.0):
    for attempt in range(1, retries + 1):
        try:
            client = chromadb.HttpClient(host=host, port=port)
            client.heartbeat()
            return client
        except Exception as exc:  # Chroma may still be starting
            log.info("waiting for Chroma at %s:%s (%d/%d): %s", host, port, attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError(f"could not reach Chroma at {host}:{port}")


def make_drafter():
    if os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("DRAFTER", "claude") != "mock":
        return ClaudeDrafter(model=os.environ.get("CLAUDE_MODEL", "claude-opus-5-5"), effort=os.environ.get("CLAUDE_EFFORT", "medium"))
    return MockDrafter()


@asynccontextmanager
async def lifespan(app: FastAPI):
    model = os.environ.get("EMBED_MODEL", "Qwen/Qwen3-Embedding-0.6B")
    if not hasattr(app.state, "index"):  # tests inject their own index / drafter
        embedder = get_embedder(model)  # loads the model once at startup
        client = connect_chroma(os.environ.get("CHROMA_HOST", "chroma"), int(os.environ.get("CHROMA_PORT", "8000")))
        app.state.index = PeerIndex(client, embedder, model)
    if not hasattr(app.state, "drafter"):
        app.state.drafter = make_drafter()
    if not hasattr(app.state, "stats"):
        app.state.stats = FormatStatsStore()
    log.info("ready: embed_model=%s drafter=%s", model, app.state.drafter.model or "mock")
    yield


app = FastAPI(title="VantageX ML API", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health():
    index: PeerIndex = app.state.index
    try:
        size, version = index.count(), index.data_version
    except IndexNotReady:
        size, version = 0, None
    return {"status": "ok", "index_size": size, "data_version": version, "drafter": app.state.drafter.model or "mock"}


@app.get("/stats/formats", response_model=FormatStats)
def format_stats():
    """The format card of the snapshot the index holds: 503 without an index, 404 when its stats were not published."""
    try:
        version = app.state.index.data_version
    except IndexNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        return app.state.stats.get(version)
    except StatsNotFound as exc:
        raise HTTPException(status_code=404, detail=f"no format stats for {version}; run deploy/vm/peer-stats.sh") from exc
    except Exception as exc:  # GCS unreachable, no token, malformed file
        log.warning("format stats for %s unavailable: %s", version, exc)
        raise HTTPException(status_code=502, detail="format stats unavailable") from exc


@app.post("/retrieve", response_model=RetrieveResponse)
def retrieve(req: RetrieveRequest):
    index: PeerIndex = app.state.index
    try:
        posts, knn = index.search(req.query, req.k)
        version = index.data_version
    except IndexNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return RetrieveResponse(mode="live", query=req.query, k=req.k, data_version=version, results=posts, knn=knn)


@app.post("/draft", response_model=DraftResponse)
def draft(req: DraftRequest):
    index: PeerIndex = app.state.index
    try:
        posts = index.search(req.idea, req.context_k)[0] if req.context_k else []
        version = index.data_version
    except IndexNotReady as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    drafter = app.state.drafter
    try:
        drafts = drafter.draft(req.idea, posts, req.n, req.sources)
    except DraftError as exc:
        log.warning("draft failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return DraftResponse(mode="live", model=drafter.model, data_version=version, drafts=drafts,
                         evidence=DraftEvidence(
                             posts=posts,
                             sources=[SourceInfo(material_id=s.material_id, title=s.title, chars=len(s.text)) for s in req.sources]))
