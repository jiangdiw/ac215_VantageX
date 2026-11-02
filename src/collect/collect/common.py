"""Shared pieces: the item schema, time helpers, HTTP with retries, structured logging."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterator

SCHEMA_VERSION = "item.v1"
UTC = timezone.utc


# --- logging -----------------------------------------------------------------------------------
def log(severity: str, message: str, **fields: Any) -> None:
    """One JSON object per line; Cloud Logging reads `severity` and `message` automatically."""
    print(json.dumps({"severity": severity, "message": message, **fields}, default=str), flush=True)


# --- time helpers ------------------------------------------------------------------------------
_ISO = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?$"
)


def to_iso(value: str | datetime | None) -> str | None:
    """Normalise a timestamp to UTC `YYYY-MM-DDTHH:MM:SSZ`. Returns None for empty input."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=UTC)
        return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    m = _ISO.match(str(value).strip())
    if not m:
        raise ValueError(f"unrecognised timestamp: {value!r}")
    y, mo, d, hh, mm, ss, tz = m.groups()
    dt = datetime(int(y), int(mo), int(d), int(hh or 0), int(mm or 0), int(ss or 0), tzinfo=UTC)
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1
        digits = tz[1:].replace(":", "")
        dt -= sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def utcnow() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def parse_day(text: str) -> date:
    return date.fromisoformat(text)


def day_chunks(since: date, until: date, days: int) -> Iterator[tuple[date, date]]:
    """Half-open windows [start, end) of at most `days` days covering [since, until)."""
    start = since
    while start < until:
        end = min(start + timedelta(days=days), until)
        yield start, end
        start = end


def day_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


# --- the item schema ---------------------------------------------------------------------------
def make_item(
    *,
    source: str,
    kind: str,
    item_id: str,
    title: str,
    url: str,
    created_at: str | datetime,
    observed_at: str,
    text: str = "",
    tags: list[str] | None = None,
    metrics: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Build one `item.v1` record. Only counts and public text; no author names or profiles."""
    if not item_id:
        raise ValueError("item_id is required")
    created = to_iso(created_at)
    if created is None:
        raise ValueError(f"{source}:{item_id} has no creation time")
    clean_metrics = {
        k: v for k, v in (metrics or {}).items()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "kind": kind,
        "item_id": str(item_id),
        "title": " ".join((title or "").split()),
        "text": " ".join((text or "").split()),
        "url": url,
        "created_at": created,
        "observed_at": observed_at,
        "tags": sorted({t for t in (tags or []) if t}),
        "metrics": clean_metrics,
        "extra": extra or {},
        "query": query,
    }


def item_key(item: dict[str, Any]) -> str:
    return f"{item['source']}:{item['kind']}:{item['item_id']}"


# --- HTTP --------------------------------------------------------------------------------------
class HttpError(Exception):
    def __init__(self, status: int, url: str, headers: dict[str, str] | None = None, body: bytes = b""):
        super().__init__(f"HTTP {status} for {url}")
        self.status = status
        self.url = url
        self.headers = headers or {}
        self.body = body


@dataclass
class Response:
    status: int
    headers: dict[str, str]  # keys lower-cased
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


def user_agent() -> str:
    contact = os.environ.get("COLLECT_CONTACT", "set-COLLECT_CONTACT@example.com")
    return f"vantagex-collect/0.1 (AC215 course project; contact: {contact})"


def fetch(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    json_body: Any = None,
    timeout: float = 60,
) -> Response:
    """One HTTP attempt. Raises HttpError on a non-2xx answer. Tests replace this function."""
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
    all_headers = {"User-Agent": user_agent(), "Accept": "application/json", **(headers or {})}
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        all_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=all_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return Response(resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read())
    except urllib.error.HTTPError as err:
        raise HttpError(err.code, url, {k.lower(): v for k, v in err.headers.items()}, err.read()) from None


def sleep(seconds: float) -> None:
    """Wrapper so tests can skip real waiting."""
    time.sleep(seconds)


_last_call: dict[str, float] = {}


def _throttle(key: str, interval: float) -> None:
    wait = _last_call.get(key, 0.0) + interval - time.monotonic()
    if wait > 0:
        sleep(wait)
    _last_call[key] = time.monotonic()


def _retry_wait(err: HttpError, attempt: int) -> float | None:
    """Seconds to wait before retrying, or None if the error should not be retried."""
    retry_after = err.headers.get("retry-after")
    if err.status in (429, 500, 502, 503, 504):
        if retry_after and retry_after.isdigit():
            return min(float(retry_after), 300.0)
        if err.status == 429:  # rate limited: back off for minutes, not seconds (arXiv blocks last a while)
            return min(2.0 ** attempt * 10, 300.0)
        return min(2.0 ** attempt * 2, 60.0)
    if err.status == 403:  # GitHub reports rate limits as 403
        if retry_after and retry_after.isdigit():
            return min(float(retry_after), 300.0)
        reset = err.headers.get("x-ratelimit-reset")
        if err.headers.get("x-ratelimit-remaining") == "0" and reset and reset.isdigit():
            wait = float(reset) - time.time() + 1
            return wait if 0 <= wait <= 300 else None
    return None


def get(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    *,
    throttle_key: str | None = None,
    interval: float = 0.0,
    retries: int = 5,
    timeout: float = 60,
) -> Response:
    """GET with a polite minimum gap between calls and retries on rate limits and server errors."""
    attempt = 0
    while True:
        if throttle_key:
            _throttle(throttle_key, interval)
        try:
            return fetch(url, params=params, headers=headers, timeout=timeout)
        except HttpError as err:
            wait = _retry_wait(err, attempt)
            if wait is None or attempt >= retries:
                raise
            reason = f"HTTP {err.status}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
            if attempt >= retries:
                raise
            wait, reason = min(2.0 ** attempt * 2, 60.0), repr(err)[:120]
        log("WARNING", "retrying request", url=url, reason=reason, wait_seconds=round(wait, 1), attempt=attempt + 1)
        sleep(wait)
        attempt += 1


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "x"
