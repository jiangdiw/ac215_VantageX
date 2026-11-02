"""arXiv: new papers per category, from the official Atom API (metadata only, CC0)."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from functools import partial
from typing import Any

from .. import common, config
from ..runner import Chunk

SOURCE = "arxiv"
API = "https://export.arxiv.org/api/query"
PAGE_SIZE = 200
MAX_PER_WINDOW = 10_000

ATOM = "{http://www.w3.org/2005/Atom}"
OPENSEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"
ARXIV = "{http://arxiv.org/schemas/atom}"


def parse_feed(body: bytes, observed_at: str, query: str | None = None) -> tuple[list[dict[str, Any]], int]:
    """Turn one Atom response into (items, total results for the whole query)."""
    root = ET.fromstring(body)
    total = int(root.findtext(f"{OPENSEARCH}totalResults") or 0)
    items = []
    for entry in root.findall(f"{ATOM}entry"):
        entry_id = (entry.findtext(f"{ATOM}id") or "").strip()
        if entry_id.endswith("/api/errors"):  # arXiv reports query errors as a feed entry
            raise RuntimeError("arXiv API error: " + " ".join((entry.findtext(f"{ATOM}summary") or "").split()))
        arxiv_id = re.sub(r"v\d+$", "", entry_id.rsplit("/abs/", 1)[-1])
        categories = [c.get("term") for c in entry.findall(f"{ATOM}category") if c.get("term")]
        primary = entry.find(f"{ARXIV}primary_category")
        items.append(common.make_item(
            source=SOURCE, kind="paper", item_id=arxiv_id,
            title=entry.findtext(f"{ATOM}title") or "",
            text=entry.findtext(f"{ATOM}summary") or "",
            url=f"https://arxiv.org/abs/{arxiv_id}",
            created_at=entry.findtext(f"{ATOM}published") or "",
            observed_at=observed_at,
            tags=categories,
            extra={"primary_category": primary.get("term") if primary is not None else None,
                   "updated": common.to_iso(entry.findtext(f"{ATOM}updated"))},
            query=query,
        ))
    return items, total


def fetch_window(category: str, start: date, end: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """All papers of one category submitted in [start, end)."""
    last_day = end - timedelta(days=1)
    query = f"cat:{category} AND submittedDate:[{start:%Y%m%d}0000 TO {last_day:%Y%m%d}2359]"
    observed_at = common.to_iso(common.utcnow())
    items: list[dict[str, Any]] = []
    offset, requests, total = 0, 0, 0
    while True:
        resp = common.get(
            API,
            {"search_query": query, "start": offset, "max_results": PAGE_SIZE,
             "sortBy": "submittedDate", "sortOrder": "ascending"},
            throttle_key=SOURCE, interval=config.MIN_INTERVAL_SECONDS["arxiv"], retries=8,
        )
        page, total = parse_feed(resp.body, observed_at, category)
        requests += 1
        if not page and offset < total:  # arXiv sometimes answers with an empty page: retry the chunk later
            raise RuntimeError(f"empty page at offset {offset} of {total} for {category}")
        items.extend(page)
        offset += PAGE_SIZE
        if not page or offset >= total or offset >= MAX_PER_WINDOW:
            break
    return items, {"requests": requests, "total": total, "capped": total > MAX_PER_WINDOW}


def plan(mode: str, since: date, until: date) -> list[Chunk]:
    windows = list(common.day_chunks(since, until, 7)) if mode == "backfill" else [(since, until)]
    return [
        Chunk(SOURCE, mode, category, s.isoformat(), e.isoformat(), partial(fetch_window, category, s, e))
        for category in config.ARXIV_CATEGORIES
        for s, e in windows
    ]
