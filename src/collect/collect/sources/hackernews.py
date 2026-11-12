"""Hacker News: AI-related stories with at least HN_MIN_POINTS points, via the official Algolia search API."""
from __future__ import annotations

from datetime import date, datetime
from functools import partial
from typing import Any

from .. import common, config
from ..runner import Chunk

SOURCE = "hackernews"
API = "https://hn.algolia.com/api/v1/search_by_date"
MAX_HITS = 1000  # Algolia never returns more than this for one query


def parse_hits(hits: list[dict[str, Any]], observed_at: str, stats: dict[str, int]) -> list[dict[str, Any]]:
    items = []
    for hit in hits:
        stats["candidates"] += 1
        title = hit.get("title") or ""
        story_text = hit.get("story_text") or ""
        link = hit.get("url") or ""
        if not title or not config.AI_PATTERN.search(f"{title} {story_text} {link}"):
            continue
        object_id = str(hit["objectID"])
        discussion = f"https://news.ycombinator.com/item?id={object_id}"
        items.append(common.make_item(
            source=SOURCE, kind="story", item_id=object_id, title=title, text=story_text,
            url=link or discussion,
            created_at=datetime.fromtimestamp(hit["created_at_i"], common.UTC),
            observed_at=observed_at,
            metrics={"points": hit.get("points"), "comments": hit.get("num_comments")},
            extra={"discussion_url": discussion},
        ))
        stats["kept"] += 1
    return items


def _fetch_range(a: int, b: int, observed_at: str, stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Stories created in [a, b) (unix seconds). Splits the range when Algolia's 1000-hit limit would cut it."""
    params = {
        "tags": "story",
        "numericFilters": f"created_at_i>={a},created_at_i<{b},points>={config.HN_MIN_POINTS}",
        "hitsPerPage": MAX_HITS,
        "page": 0,
    }
    resp = common.get(API, params, throttle_key=SOURCE, interval=config.MIN_INTERVAL_SECONDS["hackernews"])
    stats["requests"] += 1
    data = resp.json()
    if data.get("nbHits", 0) > MAX_HITS and b - a > 3600:
        mid = (a + b) // 2
        return _fetch_range(a, mid, observed_at, stats) + _fetch_range(mid, b, observed_at, stats)
    if data.get("nbHits", 0) > MAX_HITS:
        stats["capped"] = True
    return parse_hits(data.get("hits", []), observed_at, stats)


def fetch_window(start: date, end: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stats: dict[str, Any] = {"requests": 0, "candidates": 0, "kept": 0, "capped": False}
    observed_at = common.to_iso(common.utcnow())
    a, b = int(common.day_start(start).timestamp()), int(common.day_start(end).timestamp())
    items = _fetch_range(a, b, observed_at, stats)
    return items, stats


def plan(mode: str, since: date, until: date) -> list[Chunk]:
    return [
        Chunk(SOURCE, mode, "stories", s.isoformat(), e.isoformat(), partial(fetch_window, s, e))
        for s, e in common.day_chunks(since, until, 1)
    ]
