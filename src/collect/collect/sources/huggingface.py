"""Hugging Face: models, datasets and spaces (listing API) plus the Daily Papers feed.

* backfill: one chunk per kind, walking the "newest first" listing back to the start date and
  keeping items that already have some traction (likes or downloads). One chunk per kind means
  it is not resumable half-way; if it fails, re-run and it starts that kind again.
* daily: today's trending list, everything created in the last few days, and the Daily Papers.

The `expand` parameter and the sort names follow the public Hub API; if the Hub rejects `expand`
we retry without it (the default fields already include likes, downloads, tags and createdAt).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any

from .. import common, config
from ..runner import Chunk

SOURCE = "huggingface"
API = "https://huggingface.co/api"
PAGE_SIZE = 1000
TRENDING_TOP = 300
URL_PREFIX = {"models": "", "datasets": "datasets/", "spaces": "spaces/"}
KIND_NAME = {"models": "model", "datasets": "dataset", "spaces": "space"}
EXPAND = {
    "models": ["downloads", "likes", "createdAt", "tags", "pipeline_tag", "library_name", "trendingScore"],
    "datasets": ["downloads", "likes", "createdAt", "tags", "trendingScore"],
    "spaces": ["likes", "createdAt", "tags", "sdk", "trendingScore"],
}
_NEXT = re.compile(r'<([^>]+)>\s*;\s*rel="next"')


def next_link(headers: dict[str, str]) -> str | None:
    m = _NEXT.search(headers.get("link", ""))
    return m.group(1) if m else None


def parse_repos(rows: list[dict[str, Any]], kind: str, observed_at: str, query: str, stats: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for row in rows:
        repo_id = row.get("id") or row.get("modelId")
        created = row.get("createdAt")
        if not repo_id or not created:
            stats["unparsed"] = stats.get("unparsed", 0) + 1
            continue
        items.append(common.make_item(
            source=SOURCE, kind=KIND_NAME[kind], item_id=repo_id, title=repo_id,
            url=f"https://huggingface.co/{URL_PREFIX[kind]}{repo_id}", created_at=created,
            observed_at=observed_at, tags=[t for t in (row.get("tags") or []) if isinstance(t, str)],
            metrics={"likes": row.get("likes"), "downloads": row.get("downloads"),
                     "trending_score": row.get("trendingScore")},
            extra={"pipeline_tag": row.get("pipeline_tag"), "library_name": row.get("library_name"),
                   "sdk": row.get("sdk")},
            query=query,
        ))
    return items


def parse_papers(rows: list[dict[str, Any]], day: str, observed_at: str) -> list[dict[str, Any]]:
    items = []
    for entry in rows:
        paper = entry.get("paper") or entry
        paper_id = paper.get("id")
        if not paper_id:
            continue
        created = paper.get("publishedAt") or entry.get("publishedAt") or f"{day}T00:00:00Z"
        items.append(common.make_item(
            source=SOURCE, kind="paper", item_id=paper_id, title=paper.get("title") or entry.get("title") or "",
            text=paper.get("summary") or entry.get("summary") or "", url=f"https://huggingface.co/papers/{paper_id}",
            created_at=created, observed_at=observed_at, tags=paper.get("ai_keywords") or [],
            metrics={"upvotes": paper.get("upvotes"), "comments": entry.get("numComments")},
            extra={"daily_papers_date": day}, query="daily_papers",
        ))
    return items


def _list_pages(kind: str, sort: str, stats: dict[str, Any], expand: bool = True):
    """Yield pages (lists of rows) of the listing API, following the `Link: rel=next` cursor."""
    params: dict[str, Any] = {"sort": sort, "direction": "-1", "limit": PAGE_SIZE}
    if expand:
        params["expand[]"] = EXPAND[kind]
    url: str | None = f"{API}/{kind}"
    first = True
    while url:
        try:
            resp = common.get(url, params if first else None, throttle_key=SOURCE,
                              interval=config.MIN_INTERVAL_SECONDS["huggingface"])
        except common.HttpError as err:
            if first and expand and err.status in (400, 422):  # `expand` not accepted: use default fields
                stats["expand"] = False
                yield from _list_pages(kind, sort, stats, expand=False)
                return
            raise
        first = False
        stats["requests"] += 1
        rows = resp.json()
        if not rows:
            return
        yield rows
        url = next_link(resp.headers)


def fetch_new(kind: str, start: date, end: date, *, notable_only: bool, cap: int | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Items of `kind` created in [start, end), newest first, stopping once the listing is older than `start`."""
    stats: dict[str, Any] = {"requests": 0, "scanned": 0, "kept": 0, "capped": False, "expand": True}
    observed_at = common.to_iso(common.utcnow())
    lo, hi = common.to_iso(common.day_start(start)), common.to_iso(common.day_start(end))
    kept: list[dict[str, Any]] = []
    done = False
    for rows in _list_pages(kind, "createdAt", stats):
        for item in parse_repos(rows, kind, observed_at, f"{kind}-created", stats):
            stats["scanned"] += 1
            if item["created_at"] < lo:
                done = True  # listing is newest first, so everything after this is older still
                break
            if item["created_at"] >= hi:
                continue
            m = item["metrics"]
            if notable_only and not (m.get("likes", 0) >= config.HF_NOTABLE_MIN_LIKES
                                     or m.get("downloads", 0) >= config.HF_NOTABLE_MIN_DOWNLOADS):
                continue
            kept.append(item)
            if cap and len(kept) >= cap:
                stats["capped"] = True
                done = True
                break
        if done:
            break
    stats["kept"] = len(kept)
    return kept, stats


def fetch_trending(kind: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stats: dict[str, Any] = {"requests": 0, "capped": False, "expand": True}
    observed_at = common.to_iso(common.utcnow())
    items: list[dict[str, Any]] = []
    for rows in _list_pages(kind, "trendingScore", stats):
        items.extend(parse_repos(rows, kind, observed_at, f"{kind}-trending", stats))
        if len(items) >= TRENDING_TOP:
            break
    for rank, item in enumerate(items[:TRENDING_TOP], start=1):
        item["extra"]["trending_rank"] = rank
    return items[:TRENDING_TOP], stats


def fetch_papers(day: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    resp = common.get(f"{API}/daily_papers", {"date": day.isoformat()}, throttle_key=SOURCE,
                      interval=config.MIN_INTERVAL_SECONDS["huggingface"])
    rows = resp.json()
    observed_at = common.to_iso(common.utcnow())
    items = parse_papers(rows if isinstance(rows, list) else [], day.isoformat(), observed_at)
    return items, {"requests": 1, "capped": False}


def plan(mode: str, since: date, until: date) -> list[Chunk]:
    chunks: list[Chunk] = []
    s, e = since.isoformat(), until.isoformat()
    if mode == "backfill":
        for kind in config.HF_KINDS:
            chunks.append(Chunk(SOURCE, mode, f"{kind}-created", s, e,
                                partial(fetch_new, kind, since, until, notable_only=True, cap=None)))
    else:
        today, tomorrow = until - timedelta(days=1), until
        for kind in config.HF_KINDS:
            chunks.append(Chunk(SOURCE, mode, f"{kind}-trending", today.isoformat(), tomorrow.isoformat(),
                                partial(fetch_trending, kind)))
            chunks.append(Chunk(SOURCE, mode, f"{kind}-created", s, e,
                                partial(fetch_new, kind, since, until, notable_only=False,
                                        cap=config.HF_DAILY_NEW_CAP)))
    for a, b in common.day_chunks(since, until, 1):
        chunks.append(Chunk(SOURCE, mode, "papers", a.isoformat(), b.isoformat(), partial(fetch_papers, a)))
    return chunks
