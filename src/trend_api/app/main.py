"""VantageX trend API: serves the trend model's scores for recently surfaced names.

GET /health             ready when a trends file is loaded (503 otherwise)
GET /meta               versions of data / features / model, evaluation gate, score meaning
GET /trends             ranked names; ?view=lasting|new|all &source= &min_score= &limit= &offset=
GET /trends/{name}      one name: every recent detection with its reasons, weekly counts per source
GET /docs               interactive OpenAPI docs

Scores are computed in batch (`python -m trends score` writes trends.json once per weekly data version); the API
only reads that file, from a local path or gs:// (env TRENDS_JSON), and picks up a new file within
TRENDS_REFRESH_SECONDS. No item text is served: names, counts and scores only.
"""
from __future__ import annotations

import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import logs
from .schemas import Health, NameDetail, Source, TrendItem, TrendList, View
from .store import NotLoaded, Snapshot, TrendStore, key

VERSION = "0.1.0"
log = logs.setup()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "store"):          # tests inject their own store
        app.state.store = TrendStore.from_env()
    store: TrendStore = app.state.store
    try:
        snap = store.get()
        log.info("trends loaded", extra={"fields": {"event": "startup", "location": store.location,
                                                    "as_of_week": snap.meta["as_of_week"],
                                                    "items": len(snap.items)}})
    except NotLoaded as exc:
        log.warning("no trends file at startup", extra={"fields": {"event": "startup", "location": store.location,
                                                                  "error": str(exc)}})
    yield


app = FastAPI(title="VantageX Trend API", version=VERSION, lifespan=lifespan,
              description="Which names that just surfaced in AI papers, repositories and models are likely to "
                          "keep getting attention. Scores from the VantageX trend model (src/trends).")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["GET"], allow_headers=["*"])


@app.middleware("http")
async def access_log(request: Request, call_next):
    """One structured log line per request: method, path, status, latency, plus fields set by the endpoint."""
    started = time.perf_counter()
    request.state.log_fields = {}
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        latency = time.perf_counter() - started
        fields = {"event": "request", "request_id": request_id,
                  "httpRequest": {"requestMethod": request.method, "requestUrl": str(request.url.path) +
                                  (f"?{request.url.query}" if request.url.query else ""), "status": status,
                                  "latency": f"{latency:.4f}s", "userAgent": request.headers.get("user-agent")},
                  "latency_ms": round(latency * 1000, 2), **request.state.log_fields,
                  **logs.trace_field(request.headers.get("x-cloud-trace-context"))}
        level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
        log.log(level, f"{request.method} {request.url.path} {status}", extra={"fields": fields})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.error("unhandled error", exc_info=exc, extra={"fields": {"event": "error", "path": request.url.path}})
    return JSONResponse(status_code=500, content={"detail": "internal error"})


def snapshot(request: Request) -> Snapshot:
    try:
        return request.app.state.store.get()
    except NotLoaded as exc:
        raise HTTPException(status_code=503, detail=f"trends not available: {exc}")


@app.get("/", include_in_schema=False)
def root():
    return {"service": "vantagex-trend-api", "version": VERSION, "docs": "/docs",
            "endpoints": ["/health", "/meta", "/trends", "/trends/{name}"]}


@app.get("/health", response_model=Health, responses={503: {"model": Health}})
def health(request: Request):
    store: TrendStore = request.app.state.store
    try:
        snap = store.get()
    except NotLoaded as exc:
        return JSONResponse(status_code=503, content=Health(status="unavailable", detail=str(exc)).model_dump())
    m = snap.meta
    return Health(status="ok", as_of_week=m["as_of_week"], data_version=m["data_version"],
                  model_version=m["model"]["version"], items=len(snap.items),
                  detail=f"last reload failed: {store.last_error}" if store.last_error else None)


@app.get("/meta")
def meta(request: Request) -> dict:
    return snapshot(request).meta


@app.get("/trends", response_model=TrendList)
def trends(request: Request,
           view: View = Query(View.lasting, description="lasting: one entry per name; new: detected this week; "
                                                         "all: every detection"),
           source: Source | None = Query(None, description="only names that surfaced on this source"),
           min_score: float = Query(0.0, ge=0, le=1),
           limit: int = Query(20, ge=1, le=100),
           offset: int = Query(0, ge=0)):
    snap = snapshot(request)
    items = [it for it in snap.items if it["lasting_score"] >= min_score and (source is None or it["source"] == source)]
    if view is View.new:
        items = [it for it in items if it["weeks_ago"] == 0]
    elif view is View.lasting:
        seen, unique = set(), []
        for it in items:                      # items are ranked, so the first entry of a name is its best
            if it["name"] not in seen:
                seen.add(it["name"])
                unique.append(it)
        items = unique
    page = items[offset:offset + limit]
    request.state.log_fields.update({"endpoint": "trends", "view": view.value, "source": source and source.value,
                                     "items_returned": len(page), "total": len(items)})
    return TrendList(as_of_week=snap.meta["as_of_week"], view=view, total=len(items),
                     items=[TrendItem(**it) for it in page])


@app.get("/trends/{name}", response_model=NameDetail, responses={404: {"description": "name not scored recently"}})
def trend(request: Request, name: str):
    snap = snapshot(request)
    canonical = snap.by_key.get(key(name))
    request.state.log_fields.update({"endpoint": "trend", "query_name": name, "found": canonical is not None})
    if canonical is None:
        raise HTTPException(status_code=404, detail=f"'{name}' is not among the names scored as of "
                                                    f"{snap.meta['as_of_week']}")
    entries = [it for it in snap.items if it["name"] == canonical]
    return NameDetail(name=canonical, display=entries[0]["display"], as_of_week=snap.meta["as_of_week"],
                      best_score=entries[0]["lasting_score"], entries=[TrendItem(**it) for it in entries],
                      series_weeks=snap.meta["series_weeks"], weekly_docs=snap.doc["series"].get(canonical, {}))
