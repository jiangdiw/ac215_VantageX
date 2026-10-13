"""VantageX ML API.

GET  /health    readiness: index size, data version, drafter in use
POST /retrieve  {query, k}                         -> similar peer posts + knn(x)
POST /draft     {idea, n, context_k, user_id, personal_k, material_ids}
                -> candidate posts grounded in the user's publishable material + similar peer posts
POST /materials (multipart: file=PDF, user_id, title, permission) -> chunk + index into the personal index
GET  /materials?user_id=...   -> the user's indexed materials

Internal service: only the web app calls it (server-side). Configuration via env:
CHROMA_HOST, CHROMA_PORT, EMBED_MODEL, ANTHROPIC_API_KEY (unset = mock drafts), CLAUDE_MODEL, CLAUDE_EFFORT.
"""
from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager

import chromadb
from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from .drafting import ClaudeDrafter, DraftError, MockDrafter
from .embedder import get_embedder
from .index import IndexNotReady, PeerIndex
from .materials import PersonalIndex, Permission, pdf_pages
from .schemas import DraftEvidence, DraftRequest, DraftResponse, MaterialInfo, RetrieveRequest, RetrieveResponse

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
        app.state.personal = PersonalIndex(client, embedder, model)
    if not hasattr(app.state, "drafter"):
        app.state.drafter = make_drafter()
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
    # Only publishable chunks of this user's material may reach the drafting model.
    chunks = (
        app.state.personal.search(req.user_id, req.idea, req.personal_k, req.material_ids or None)
        if req.user_id and req.personal_k
        else []
    )
    drafter = app.state.drafter
    try:
        drafts = drafter.draft(req.idea, posts, chunks, req.n)
    except DraftError as exc:
        log.warning("draft failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return DraftResponse(mode="live", model=drafter.model, data_version=version, drafts=drafts,
                         evidence=DraftEvidence(posts=posts, chunks=chunks))


MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@app.post("/materials", response_model=MaterialInfo)
async def add_material(
    file: UploadFile = File(...),
    user_id: str = Form(..., max_length=200),
    title: str = Form("", max_length=200),
    permission: Permission = Form("publishable"),
):
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File larger than 20 MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(status_code=415, detail="Only PDF files are supported for now")
    try:
        pages = pdf_pages(data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not read the PDF: {exc}") from exc
    name = file.filename or "upload.pdf"
    material_id, n = app.state.personal.add(user_id, title or name, pages, permission, source=name)
    if n == 0:
        raise HTTPException(status_code=422, detail="No extractable text (scanned PDFs need OCR)")
    return MaterialInfo(material_id=material_id, title=title or name, permission=permission, source=name, chunks=n)


@app.get("/materials", response_model=list[MaterialInfo])
def list_materials(user_id: str):
    return app.state.personal.list(user_id)
