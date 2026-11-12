"""Bluesky: public posts matching AI search terms, one (query, day) window per chunk.

Stored: post text, time, counts, language. Not stored: author handle, name, avatar, bio.
(The post id is the AT-URI, which contains the author's DID; Bluesky data is public and the
URI is needed to re-check deletions.)

Bluesky's search endpoint may require a login. Set BSKY_IDENTIFIER and BSKY_APP_PASSWORD
(an *app password* from Settings -> Privacy and security) to authenticate.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any

from .. import common, config
from ..runner import AbortSource, Chunk

SOURCE = "bluesky"
PUBLIC_HOST = "https://public.api.bsky.app/xrpc"
PDS_HOST = "https://bsky.social/xrpc"
PAGE_SIZE = 100

_session: dict[str, str] = {}


def _credentials() -> tuple[str, str] | None:
    ident, password = os.environ.get("BSKY_IDENTIFIER"), os.environ.get("BSKY_APP_PASSWORD")
    return (ident, password) if ident and password else None


def _login() -> None:
    creds = _credentials()
    assert creds
    resp = common.fetch(f"{PDS_HOST}/com.atproto.server.createSession", method="POST",
                        json_body={"identifier": creds[0], "password": creds[1]})
    _session["jwt"] = resp.json()["accessJwt"]


def _search(params: dict[str, Any]) -> dict[str, Any]:
    """One searchPosts call; logs in lazily and once more if the token has expired."""
    authed = _credentials() is not None
    for attempt in range(2):
        headers = {}
        if authed:
            if "jwt" not in _session:
                _login()
            headers["Authorization"] = f"Bearer {_session['jwt']}"
        host = PDS_HOST if authed else PUBLIC_HOST
        try:
            resp = common.get(f"{host}/app.bsky.feed.searchPosts", params, headers,
                              throttle_key=SOURCE, interval=config.MIN_INTERVAL_SECONDS["bluesky"])
            return resp.json()
        except common.HttpError as err:
            if err.status in (400, 401) and authed and attempt == 0:
                _session.clear()  # expired token: log in again and retry once
                continue
            if err.status in (401, 403):
                hint = ("login rejected; check BSKY_IDENTIFIER / BSKY_APP_PASSWORD" if authed else
                        "search needs a login; set BSKY_IDENTIFIER and BSKY_APP_PASSWORD")
                raise AbortSource(f"bluesky: HTTP {err.status}: {hint}") from None
            raise
    raise AbortSource("bluesky: could not authenticate")


def _web_url(uri: str) -> str:
    # at://did:plc:xxxx/app.bsky.feed.post/rkey  ->  https://bsky.app/profile/did:plc:xxxx/post/rkey
    parts = uri.removeprefix("at://").split("/")
    return f"https://bsky.app/profile/{parts[0]}/post/{parts[-1]}" if len(parts) >= 3 else uri


def parse_posts(posts: list[dict[str, Any]], observed_at: str, query: str, stats: dict[str, Any]) -> list[dict[str, Any]]:
    items = []
    for post in posts:
        record = post.get("record") or {}
        uri, created = post.get("uri"), record.get("createdAt") or post.get("indexedAt")
        if not uri or not created or not record.get("text"):
            continue
        if record.get("reply"):  # replies are conversation, not topic signals
            stats["replies_skipped"] = stats.get("replies_skipped", 0) + 1
            continue
        try:
            items.append(common.make_item(
                source=SOURCE, kind="post", item_id=uri, title="", text=record["text"], url=_web_url(uri),
                created_at=created, observed_at=observed_at, tags=record.get("tags") or [],
                metrics={"likes": post.get("likeCount"), "reposts": post.get("repostCount"),
                         "replies": post.get("replyCount"), "quotes": post.get("quoteCount")},
                extra={"langs": record.get("langs") or []}, query=query,
            ))
        except ValueError:  # unparseable timestamp: skip the post, keep the window
            stats["unparsed"] = stats.get("unparsed", 0) + 1
    return items


def _fetch_slice(query: str, a: datetime, b: datetime, cap: int, observed_at: str,
                 stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Posts matching `query` created in [a, b), newest first, at most `cap` of them."""
    params: dict[str, Any] = {"q": query, "sort": "latest", "limit": PAGE_SIZE,
                              "since": common.to_iso(a), "until": common.to_iso(b)}
    items: dict[str, dict[str, Any]] = {}
    cursor = None
    while True:
        data = _search({**params, **({"cursor": cursor} if cursor else {})})
        stats["requests"] += 1
        for item in parse_posts(data.get("posts", []), observed_at, query, stats):
            items.setdefault(item["item_id"], item)
        cursor = data.get("cursor")
        if len(items) >= cap:
            stats["capped"] = True
            break
        if not cursor or not data.get("posts"):
            break
    return list(items.values())[:cap]


def _fetch_robust(query: str, a: datetime, b: datetime, cap: int, observed_at: str,
                  stats: dict[str, Any]) -> list[dict[str, Any]]:
    """Like _fetch_slice, but when the server keeps answering 5xx for [a, b) it asks for the two halves instead.

    Seen in practice: a few specific (query, hour range) combinations return 502 every time while their
    neighbours work. Halving down to one hour recovers everything except a truly broken sliver, which is
    recorded in `unavailable_slices` (and so shows up in the run manifest) rather than failing the day.
    """
    try:
        return _fetch_slice(query, a, b, cap, observed_at, stats)
    except common.HttpError as err:
        if err.status < 500:
            raise
    stats["split_after_server_error"] = True
    if b - a <= timedelta(hours=1):
        stats.setdefault("unavailable_slices", []).append(f"{common.to_iso(a)}..{common.to_iso(b)}")
        common.log("WARNING", "slice unavailable after retries", source=SOURCE, query=query,
                   since=common.to_iso(a), until=common.to_iso(b))
        return []
    mid = a + (b - a) / 2
    return (_fetch_robust(query, a, mid, cap, observed_at, stats)
            + _fetch_robust(query, mid, b, cap, observed_at, stats))


def fetch_window(query: str, start: date, end: date) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stats: dict[str, Any] = {"requests": 0, "capped": False, "authenticated": _credentials() is not None}
    observed_at = common.to_iso(common.utcnow())
    found = _fetch_robust(query, common.day_start(start), common.day_start(end),
                          config.BSKY_CAP_PER_WINDOW, observed_at, stats)
    unique = {item["item_id"]: item for item in found}
    items = sorted(unique.values(), key=lambda i: i["created_at"], reverse=True)[: config.BSKY_CAP_PER_WINDOW]
    return items, stats


def plan(mode: str, since: date, until: date) -> list[Chunk]:
    return [
        Chunk(SOURCE, mode, query, s.isoformat(), e.isoformat(), partial(fetch_window, query, s, e))
        for query in config.BSKY_QUERIES
        for s, e in common.day_chunks(since, until, 1)
    ]
