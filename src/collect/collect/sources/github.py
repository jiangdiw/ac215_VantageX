"""GitHub: repositories by topic (created in a window), with their current stars, via the REST search API.

Needs a token in GITHUB_TOKEN (without one the search API allows only 10 requests per minute).
Stars are always the value *at observation time*; history comes from observing every day.
"""
from __future__ import annotations

import math
import os
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any

from .. import common, config
from ..runner import Chunk

SOURCE = "github"
API = "https://api.github.com/search/repositories"
PER_PAGE = 100
MAX_RESULTS = 1000  # the search API never returns more than this per query


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _interval() -> float:
    if os.environ.get("GITHUB_TOKEN"):
        return config.MIN_INTERVAL_SECONDS["github_token"]
    return config.MIN_INTERVAL_SECONDS["github_anon"]


def parse_repos(rows: list[dict[str, Any]], observed_at: str, topic: str) -> list[dict[str, Any]]:
    items = []
    for repo in rows:
        items.append(common.make_item(
            source=SOURCE, kind="repo", item_id=repo["full_name"], title=repo["full_name"],
            text=repo.get("description") or "", url=repo["html_url"], created_at=repo["created_at"],
            observed_at=observed_at, tags=repo.get("topics") or [],
            metrics={"stars": repo.get("stargazers_count"), "forks": repo.get("forks_count"),
                     "open_issues": repo.get("open_issues_count")},
            extra={"language": repo.get("language"), "pushed_at": common.to_iso(repo.get("pushed_at")),
                   "archived": bool(repo.get("archived"))},
            query=topic,
        ))
    return items


def _search(topic: str, a: datetime, b: datetime, page: int) -> dict[str, Any]:
    last = b - timedelta(seconds=1)
    q = (f"topic:{topic} fork:false stars:>={config.GITHUB_MIN_STARS} "
         f"created:{common.to_iso(a)}..{common.to_iso(last)}")
    resp = common.get(API, {"q": q, "sort": "stars", "order": "desc", "per_page": PER_PAGE, "page": page},
                      _headers(), throttle_key=SOURCE, interval=_interval())
    return resp.json()


def _fetch_range(topic: str, a: datetime, b: datetime, observed_at: str, meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Repos with `topic` created in [a, b). Splits the window in half when it holds more than 1000 repos."""
    data = _search(topic, a, b, 1)
    meta["requests"] += 1
    total = data.get("total_count", 0)
    if total > MAX_RESULTS and b - a > timedelta(hours=1):
        mid = a + (b - a) / 2
        mid = mid.replace(microsecond=0)
        return _fetch_range(topic, a, mid, observed_at, meta) + _fetch_range(topic, mid, b, observed_at, meta)
    if total > MAX_RESULTS:
        meta["capped"] = True
    if data.get("incomplete_results"):
        meta["incomplete"] = True
    items = parse_repos(data.get("items", []), observed_at, topic)
    for page in range(2, math.ceil(min(total, MAX_RESULTS) / PER_PAGE) + 1):
        more = _search(topic, a, b, page)
        meta["requests"] += 1
        items.extend(parse_repos(more.get("items", []), observed_at, topic))
    return items


def fetch_window(topic: str, start: date, end: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    meta: dict[str, Any] = {"requests": 0, "capped": False, "authenticated": bool(os.environ.get("GITHUB_TOKEN"))}
    observed_at = common.to_iso(common.utcnow())
    items = _fetch_range(topic, common.day_start(start), common.day_start(end), observed_at, meta)
    return items, meta


def plan(mode: str, since: date, until: date) -> list[Chunk]:
    return [
        Chunk(SOURCE, mode, topic, s.isoformat(), e.isoformat(), partial(fetch_window, topic, s, e))
        for topic in config.GITHUB_TOPICS
        for s, e in common.day_chunks(since, until, 7)
    ]
