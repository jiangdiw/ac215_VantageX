"""Checks for a Bluesky snapshot before it is pushed or loaded. Reports only; never edits the snapshot.

1. Sanity stats from canonical/<snapshot>/posts_flat.jsonl (empty text, language, duplicates,
   zero-engagement posts, posts per author, date range).
2. Deleted-post check: re-fetches every stored URI with app.bsky.feed.getPosts and lists the
   URIs that no longer come back. Bluesky requires deleting content users have removed.

Usage (after `docker compose build crawl`, from the repo root):
    docker compose run --rm --entrypoint python crawl check_snapshot.py 20261029-bluesky-api
Writes data/checks/<snapshot>.json (git-ignored).
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import bluesky_crawl as bc

BATCH = 25  # getPosts takes a list of AT-URIs; small batches keep URLs short
REQUEST_GAP_S = 0.5


def sanity(can: Path) -> dict:
    with open(can / "posts_flat.jsonl", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    n = len(rows)
    per_author = Counter(r["author"] for r in rows)
    dates = sorted(r["created_at"] for r in rows if r["created_at"])
    return {
        "posts": n,
        "unique_ids": len({r["id"] for r in rows}),
        "empty_text": sum(1 for r in rows if not (r["text"] or "").strip()),
        "no_language": sum(1 for r in rows if not r["lang"]),
        "zero_engagement": sum(1 for r in rows if (r["likes"] + r["reposts"] + r["replies"] + r["quotes"]) == 0),
        "with_media": sum(1 for r in rows if r["has_media"]),
        "with_link": sum(1 for r in rows if r["has_link"]),
        "quotes": sum(1 for r in rows if r["is_quote"]),
        "authors": len(per_author),
        "posts_per_author_min": min(per_author.values()) if per_author else 0,
        "posts_per_author_max": max(per_author.values()) if per_author else 0,
        "top_authors": per_author.most_common(10),
        "first_post": dates[0] if dates else None,
        "last_post": dates[-1] if dates else None,
    }


def deleted_check(uris: list[str]) -> dict:
    """Return the stored URIs that getPosts no longer returns (deleted, hidden or taken down)."""
    missing: list[str] = []
    checked = 0
    for i in range(0, len(uris), BATCH):
        batch = uris[i:i + BATCH]
        params = [("uris", u) for u in batch]
        resp = bc.get_json("/xrpc/app.bsky.feed.getPosts", params)
        returned = {p["uri"] for p in resp.get("posts", [])}
        missing += [u for u in batch if u not in returned]
        checked += len(batch)
        time.sleep(REQUEST_GAP_S)
    return {"checked": checked, "missing_count": len(missing), "missing_uris": missing}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("snapshot")
    args = parser.parse_args()
    can = bc.DATA_DIR / "canonical" / args.snapshot
    if not (can / "posts_flat.jsonl").exists():
        raise SystemExit(f"no canonical snapshot at {can}")

    with open(can / "posts.jsonl", encoding="utf-8") as f:
        uris = [json.loads(line)["uri"] for line in f]
    report = {
        "snapshot": args.snapshot,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "sanity": sanity(can),
        "deleted_check": deleted_check(uris),
    }
    out_dir = bc.DATA_DIR / "checks"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{args.snapshot}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    s, d = report["sanity"], report["deleted_check"]
    print(f"posts {s['posts']}, authors {s['authors']}, empty text {s['empty_text']}, "
          f"zero engagement {s['zero_engagement']}")
    print(f"deleted or hidden since crawl: {d['missing_count']} of {d['checked']}")
    print(f"report: {out}")


if __name__ == "__main__":
    main()
