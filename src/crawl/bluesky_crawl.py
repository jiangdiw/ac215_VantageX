"""Crawl Bluesky posts for a list of accounts and write one immutable post.v2 snapshot.

Usage (repo root):
    cd src/crawl && python bluesky_crawl.py backfill --accounts ../../data/accounts/bluesky_50.txt \\
        --since 2026-06-28 --until 2026-10-29 --cap 200 --snapshot 20261029-bluesky

No login is needed: the public AppView serves app.bsky.actor.getProfile and
app.bsky.feed.getAuthorFeed. Replies and reposts are dropped, as are posts outside
[since, until). Results come newest first and stop at the cap or the start date.

Output (DATA_DIR, default <repo>/data):
    raw/<snapshot>/<handle>.pages.jsonl   one API response per line, unchanged
    canonical/<snapshot>/posts.jsonl      post.v2 records
    canonical/<snapshot>/posts_flat.jsonl flat rows for ingest
    canonical/<snapshot>/accounts.jsonl   profile counts at crawl time
    canonical/<snapshot>/manifest.json    parameters, counts, errors, file hashes
A snapshot is never overwritten. Upload with `make data-push` (dvc add + dvc push).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import bluesky as bsky

PUBLIC_API = os.environ.get("BSKY_API", "https://public.api.bsky.app")
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
ENDPOINT_HOST = PUBLIC_API
HANDLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{1,252}$")
SNAPSHOT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
PAGE_SIZE = 100
MAX_PAGES_PER_ACCOUNT = 30
REQUEST_GAP_S = 0.5  # about 2 requests per second
MAX_RETRIES = 5
USER_AGENT = "vantagex-crawl/0.1 (academic research, AC215 course project)"


def read_accounts(path: Path) -> list[str]:
    """One handle per line; '@', blank lines and '#' comments allowed. Order kept, duplicates dropped."""
    handles: list[str] = []
    seen: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        h = line.split("#", 1)[0].strip().lstrip("@")
        if not h:
            continue
        if not HANDLE_RE.match(h):
            raise ValueError(f"{path}: not a valid Bluesky handle: {h!r}")
        if h.lower() not in seen:
            seen.add(h.lower())
            handles.append(h)
    if not handles:
        raise ValueError(f"{path}: no handles found")
    return handles


def get_json(path: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET from the public AppView with backoff on 429 and 5xx responses."""
    url = f"{PUBLIC_API}{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(MAX_RETRIES):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES - 1:
                try:
                    wait = float(e.headers.get("Retry-After") or 0)
                except ValueError:
                    wait = 0.0
                wait = wait or 2 ** (attempt + 1)
                print(f"[bsky] HTTP {e.code} on {path}; waiting {wait:.0f}s", flush=True)
                time.sleep(wait)
                continue
            raise
        except urllib.error.URLError:
            if attempt < MAX_RETRIES - 1:
                time.sleep(2 ** (attempt + 1))
                continue
            raise
    raise RuntimeError(f"gave up on {path} after {MAX_RETRIES} attempts")


def fetch_profile(handle: str) -> dict[str, Any]:
    return get_json("/xrpc/app.bsky.actor.getProfile", {"actor": handle})


def fetch_posts(handle: str, since: datetime, until: datetime, cap: int, pages_out) -> list[dict[str, Any]]:
    """Newest-first pages for one account, keeping original posts in [since, until) up to cap."""
    kept: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(MAX_PAGES_PER_ACCOUNT):
        params: dict[str, Any] = {"actor": handle, "limit": PAGE_SIZE, "filter": "posts_no_replies"}
        if cursor:
            params["cursor"] = cursor
        page = get_json("/xrpc/app.bsky.feed.getAuthorFeed", params)
        pages_out.write(json.dumps(page, ensure_ascii=False) + "\n")
        feed = page.get("feed") or []
        stop = not feed
        for item in feed:
            created = bsky.parse_ts(item["post"]["record"].get("createdAt"))
            if created is None:
                continue
            # Reposts carry the original post's createdAt, which can be older than the window
            # while the feed keeps going, so skip them before the date stop.
            if bsky.is_repost(item) or bsky.is_reply(item):
                continue
            if created < since:
                stop = True
                break
            if created >= until:
                continue
            kept.append(item)
            if len(kept) >= cap:
                stop = True
                break
        cursor = page.get("cursor")
        if stop or not cursor:
            break
        time.sleep(REQUEST_GAP_S)
    return kept


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def count_lines(path: Path) -> int:
    """Number of lines in a text file, closing the file afterwards (used for the manifest's per-file line counts)."""
    with open(path, encoding="utf-8") as f:
        return sum(1 for _ in f)


def day_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def backfill(args: argparse.Namespace) -> dict[str, Any]:
    if not SNAPSHOT_RE.match(args.snapshot):
        raise SystemExit(f"invalid snapshot name: {args.snapshot!r}")
    raw_dir = DATA_DIR / "raw" / args.snapshot
    can_dir = DATA_DIR / "canonical" / args.snapshot
    if raw_dir.exists() or can_dir.exists():
        raise SystemExit(f"snapshot {args.snapshot!r} already exists; pick a new name (snapshots are immutable)")

    accounts_path = Path(args.accounts).resolve()
    handles = read_accounts(accounts_path)
    since_d, until_d = date.fromisoformat(args.since), date.fromisoformat(args.until)
    if since_d >= until_d:
        raise SystemExit("--since must be before --until")
    since, until = day_start(since_d), day_start(until_d)
    observed = datetime.now(timezone.utc)
    endpoint = f"{ENDPOINT_HOST}/xrpc/app.bsky.feed.getAuthorFeed"
    print(f"[bsky] {len(handles)} accounts, window [{since_d}, {until_d}), cap {args.cap}", flush=True)

    raw_dir.mkdir(parents=True)
    can_dir.mkdir(parents=True)
    records: dict[str, bsky.PostRecordV2] = {}
    profiles: dict[str, dict[str, Any]] = {}
    per_account: dict[str, int] = {}
    errors: list[dict[str, str]] = []

    for i, handle in enumerate(handles, 1):
        try:
            profile = fetch_profile(handle)
            profiles[handle] = profile
            with open(raw_dir / f"{handle}.pages.jsonl", "w", encoding="utf-8") as pages_out:
                items = fetch_posts(handle, since, until, args.cap, pages_out)
        except Exception as exc:  # keep going; the error is recorded in the manifest
            errors.append({"handle": handle, "error": f"{type(exc).__name__}: {exc}"})
            print(f"[bsky] {i}/{len(handles)} {handle}: ERROR {exc}", flush=True)
            continue
        for item in items:
            rec = bsky.adapt(
                item, observed_at=observed, endpoint=endpoint,
                window_start=since_d.isoformat(), window_end=until_d.isoformat(),
                cap=args.cap, profile=profile,
            )
            records[rec.uri] = rec  # the same post twice keeps one copy
        per_account[handle] = len(items)
        print(f"[bsky] {i}/{len(handles)} {handle}: {len(items)} posts", flush=True)
        time.sleep(REQUEST_GAP_S)

    return write_canonical(args, handles, accounts_path, records, profiles, per_account, errors, can_dir, endpoint)


def write_canonical(args, handles, accounts_path, records, profiles, per_account, errors, can_dir, endpoint) -> dict[str, Any]:
    posts = sorted(records.values(), key=lambda r: (r.created_at or datetime.min.replace(tzinfo=timezone.utc), r.uri))
    with open(can_dir / "posts.jsonl", "w", encoding="utf-8") as f:
        for rec in posts:
            f.write(rec.model_dump_json() + "\n")
    with open(can_dir / "posts_flat.jsonl", "w", encoding="utf-8") as f:
        for rec in posts:
            f.write(json.dumps(bsky.to_pipeline_record(rec), ensure_ascii=False) + "\n")
    with open(can_dir / "accounts.jsonl", "w", encoding="utf-8") as f:
        for handle, p in profiles.items():
            row = {"handle": handle, "did": p.get("did"), "display_name": p.get("displayName"),
                   "followers_count": p.get("followersCount"), "follows_count": p.get("followsCount"),
                   "posts_count": p.get("postsCount")}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    by_author = Counter(r.handle for r in posts)
    manifest = {
        "snapshot": args.snapshot,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": bsky.SOURCE,
        "schema_version": bsky.SCHEMA_VERSION,
        "adapter_version": bsky.ADAPTER_VERSION,
        "endpoint": endpoint,
        "params": {
            "accounts_file": os.path.relpath(accounts_path, DATA_DIR.parent),
            "accounts_sha256": sha256_file(accounts_path),
            "n_accounts": len(handles),
            "since": args.since, "until": args.until,
            "cap_per_account": args.cap,
            "filter": "posts_no_replies",
            "excludes": ["replies", "reposts"],
        },
        "totals": {
            "posts": len(posts),
            "unique_uris": len({r.uri for r in posts}),
            "accounts_requested": len(handles),
            "accounts_with_posts": sum(1 for h in handles if by_author[h] > 0),
            "accounts_without_posts": [h for h in handles if by_author[h] == 0 and h in profiles],
            "accounts_capped": [h for h, n in per_account.items() if n >= args.cap],
            "posts_per_account": dict(sorted(by_author.items())),
        },
        "errors": errors,
        "files": {
            name: {"sha256": sha256_file(can_dir / name),
                   "lines": count_lines(can_dir / name)}
            for name in ("posts.jsonl", "posts_flat.jsonl", "accounts.jsonl")
        },
    }
    (can_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    t = manifest["totals"]
    print(f"[bsky] snapshot {args.snapshot}: {t['posts']} posts from {t['accounts_with_posts']} accounts, "
          f"{len(errors)} error(s)", flush=True)
    print("[bsky] next: make data-push, then commit data/*.dvc", flush=True)
    return manifest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backfill", help="pull each account's original posts in a date window")
    b.add_argument("--accounts", required=True, help="text file, one handle per line")
    b.add_argument("--since", required=True, help="YYYY-MM-DD (inclusive)")
    b.add_argument("--until", required=True, help="YYYY-MM-DD (exclusive)")
    b.add_argument("--cap", type=int, default=200, help="max posts kept per account")
    b.add_argument("--snapshot", required=True, help="new snapshot name, e.g. 20261029-bluesky")
    args = parser.parse_args(argv)
    if args.cmd == "backfill":
        backfill(args)


if __name__ == "__main__":
    main()
