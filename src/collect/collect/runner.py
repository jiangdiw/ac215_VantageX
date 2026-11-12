"""Run a list of chunks (one source, one window, one variant) and write one file per chunk.

Idempotent by construction: a chunk whose output file already exists is skipped, so an
interrupted backfill resumes where it stopped, and a daily job that is run twice does nothing new.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from . import common
from .common import log, utcnow


class AbortSource(Exception):
    """Raised by a collector when every remaining chunk of its source would fail the same way."""


@dataclass
class Chunk:
    source: str
    mode: str          # "backfill" or "daily"
    variant: str       # category, topic, query or listing name
    start: str         # window start (ISO date), inclusive
    end: str           # window end (ISO date), exclusive
    run: Callable[[], tuple[list[dict[str, Any]], dict[str, Any]]]  # -> (items, meta)

    def key(self, run_date: str) -> str:
        name = f"{common.slug(self.variant)}__{self.start}__{self.end}.jsonl.gz"
        if self.mode == "backfill":  # deterministic: the same window always lands in the same file
            return f"raw/{self.source}/backfill/{name}"
        return f"raw/{self.source}/daily/run_date={run_date}/{name}"


def execute(
    store: Any,
    chunks: list[Chunk],
    *,
    run_date: str,
    force: bool = False,
    max_chunks: int | None = None,
) -> dict[str, Any]:
    """Run chunks, write outputs, write a run manifest, and return it."""
    run_id = f"{utcnow().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    started = utcnow()
    report: dict[str, Any] = {
        "run_id": run_id, "run_date": run_date, "started_at": common.to_iso(started),
        "sources": sorted({c.source for c in chunks}), "modes": sorted({c.mode for c in chunks}),
        "chunks_planned": len(chunks), "done": 0, "skipped": 0, "failed": 0, "items": 0,
        "chunks": [], "errors": [],
    }
    executed = 0
    aborted: set[str] = set()
    for chunk in chunks:
        if chunk.source in aborted:
            report["failed"] += 1
            report["chunks"].append({"source": chunk.source, "variant": chunk.variant, "start": chunk.start,
                                     "end": chunk.end, "status": "aborted"})
            continue
        key = chunk.key(run_date)
        if not force and store.exists(key):
            report["skipped"] += 1
            continue
        if max_chunks is not None and executed >= max_chunks:
            break
        executed += 1
        t0 = time.monotonic()
        try:
            items, meta = chunk.run()
            store.put_jsonl_gz(key, items)
        except AbortSource as err:
            aborted.add(chunk.source)
            report["failed"] += 1
            report["errors"].append({"source": chunk.source, "variant": chunk.variant, "error": str(err)})
            log("ERROR", "source aborted", source=chunk.source, error=str(err))
            continue
        except Exception as err:  # keep going: one bad window must not stop the run
            report["failed"] += 1
            report["errors"].append({"source": chunk.source, "variant": chunk.variant, "start": chunk.start,
                                     "end": chunk.end, "error": repr(err)[:300]})
            log("ERROR", "chunk failed", source=chunk.source, variant=chunk.variant,
                start=chunk.start, end=chunk.end, error=repr(err)[:300])
            continue
        report["done"] += 1
        report["items"] += len(items)
        report["chunks"].append({"source": chunk.source, "variant": chunk.variant, "start": chunk.start,
                                 "end": chunk.end, "status": "ok", "items": len(items), "meta": meta,
                                 "seconds": round(time.monotonic() - t0, 1)})
        log("INFO", "chunk done", source=chunk.source, variant=chunk.variant, start=chunk.start,
            end=chunk.end, items=len(items), capped=bool(meta.get("capped")))
    report["finished_at"] = common.to_iso(utcnow())
    report["status"] = "ok" if report["failed"] == 0 else "failed"
    store.put_json(f"runs/{run_date}/{run_id}.json", report)
    log("INFO" if report["failed"] == 0 else "ERROR", "run finished", run_id=run_id,
        done=report["done"], skipped=report["skipped"], failed=report["failed"], items=report["items"])
    return report
