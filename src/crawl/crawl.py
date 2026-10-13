"""Crawl X posts for a list of accounts and write one data snapshot.

Usage (repo root; needs APIFY_TOKEN in .env):
    make crawl ACCOUNTS=data/accounts/pilot_v1.txt SINCE=2026-04-12 UNTIL=2026-10-12 \\
        PER_ACCOUNT=300 SNAPSHOT=20261012-pilot-backfill
or directly:
    cd src/crawl && uv run python crawl.py backfill --accounts ../../data/accounts/pilot_v1.txt \\
        --since 2026-04-12 --until 2026-10-12 --per-account 300 --snapshot 20261012-pilot-backfill

One search per account: ``from:<handle> since:<since> until:<until> -filter:replies``
(search never returns retweets; pass --include-replies to keep replies). Results come
newest first, so an account with more than --per-account posts keeps the most recent ones.

Output (``DATA_DIR``, default <repo>/data):
    raw/<snapshot>/run-NN.items.jsonl      actor output, unchanged
    raw/<snapshot>/run-NN.run.json         run id, input, cost, run time
    canonical/<snapshot>/posts.jsonl       post.v1 records, one per post id
    canonical/<snapshot>/posts_flat.jsonl  to_pipeline_record rows (ingest input)
    canonical/<snapshot>/manifest.json     parameters, counts, cost, file hashes
A snapshot is never overwritten. Upload with ``make data-push`` (dvc add + dvc push).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import apify_runner
from adapters import xquik
from schema import SCHEMA_VERSION, PostRecord, to_pipeline_record

ACTOR_ID = "xquik/x-tweet-scraper"
PRICE_PER_ITEM_USD = float(os.environ.get("XQUIK_PRICE_PER_ITEM_USD", "0.00016"))  # measured 2026-10-12
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
SNAPSHOT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def read_accounts(path: Path) -> list[str]:
    """One handle per line; '@' prefix, blank lines and '#' comments are allowed. Order kept, duplicates dropped."""
    handles: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        h = line.split("#", 1)[0].strip().lstrip("@")
        if not h:
            continue
        if not HANDLE_RE.match(h):
            raise ValueError(f"{path}: not a valid X handle: {h!r}")
        if h.lower() not in {x.lower() for x in handles}:
            handles.append(h)
    if not handles:
        raise ValueError(f"{path}: no handles found")
    return handles


def search_term(handle: str, since: date, until: date, include_replies: bool) -> str:
    term = f"from:{handle} since:{since.isoformat()} until:{until.isoformat()}"
    return term if include_replies else term + " -filter:replies"


def batch_input(terms: list[str], per_account: int) -> dict[str, Any]:
    return {
        "searchTerms": terms,
        "maxItemsPerTarget": per_account,
        "maxItems": per_account * len(terms),
        "queryType": "Latest",
        "includeSearchTerms": True,
    }


def charge_cap(n_items: int) -> float:
    """Spending cap for one run: expected cost plus 50% headroom, at least $0.05."""
    return round(max(0.05, n_items * PRICE_PER_ITEM_USD * 1.5), 2)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _handle_of(term: str | None) -> str | None:
    m = re.match(r"from:(\S+)", term or "")
    return m.group(1).lower() if m else None


def backfill(args: argparse.Namespace) -> dict[str, Any]:
    if not SNAPSHOT_RE.match(args.snapshot):
        raise SystemExit(f"invalid snapshot name: {args.snapshot!r}")
    raw_dir = DATA_DIR / "raw" / args.snapshot
    can_dir = DATA_DIR / "canonical" / args.snapshot
    if raw_dir.exists() or can_dir.exists():
        raise SystemExit(f"snapshot {args.snapshot!r} already exists; pick a new name (snapshots are immutable)")

    accounts_path = Path(args.accounts).resolve()
    handles = read_accounts(accounts_path)
    since, until = date.fromisoformat(args.since), date.fromisoformat(args.until)
    if since >= until:
        raise SystemExit("--since must be before --until")
    terms = [search_term(h, since, until, args.include_replies) for h in handles]
    batches = [terms[i:i + args.batch_size] for i in range(0, len(terms), args.batch_size)]
    expected = len(terms) * args.per_account
    print(f"[crawl] {len(handles)} accounts, {len(batches)} run(s), up to {expected} posts "
          f"(~${expected * PRICE_PER_ITEM_USD:.2f})", flush=True)

    raw_dir.mkdir(parents=True)
    runs, records = [], {}
    client = apify_runner.get_client()
    for i, batch in enumerate(batches, 1):
        label = f"run-{i:02d}"
        run_input = batch_input(batch, args.per_account)
        cap = args.max_charge or charge_cap(run_input["maxItems"])
        print(f"[crawl] {label}: {len(batch)} accounts, cap ${cap}", flush=True)
        result = apify_runner.run_actor(ACTOR_ID, run_input, max_total_charge_usd=cap, client=client)
        apify_runner.save_run(result, raw_dir, label)
        summary = result.summary()
        runs.append({k: summary[k] for k in ("run_id", "status", "item_count", "cost_usd", "run_time_secs")} | {"label": label})
        print(f"[crawl] {label}: {summary['status']}, {summary['item_count']} items, ${summary['cost_usd']}", flush=True)
        if summary["status"] != "SUCCEEDED":
            print(f"[crawl] WARNING {label} ended with {summary['status']}: {summary['status_message']}", flush=True)

        observed = datetime.fromisoformat((summary["finished_at"] or datetime.now(timezone.utc).isoformat()).replace("Z", "+00:00"))
        for item in result.items:
            if not item.get("id"):
                continue  # diagnostics / empty rows
            rec = xquik.adapt(item, observed_at=observed, run_id=summary["run_id"])
            records[rec.data.id] = rec  # same post twice -> keep the later observation

    return write_canonical(args, handles, accounts_path, runs, records, can_dir)


def write_canonical(args, handles, accounts_path, runs, records: dict[str, PostRecord], can_dir: Path) -> dict[str, Any]:
    can_dir.mkdir(parents=True)
    posts = sorted(records.values(), key=lambda r: (r.data.created_at or datetime.min.replace(tzinfo=timezone.utc), r.data.id))
    with open(can_dir / "posts.jsonl", "w", encoding="utf-8") as f:
        for rec in posts:
            f.write(rec.to_json() + "\n")
    flat = [to_pipeline_record(rec) for rec in posts]
    with open(can_dir / "posts_flat.jsonl", "w", encoding="utf-8") as f:
        for row in flat:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    per_author = Counter((r["author"] or "").lower() for r in flat)
    per_query = Counter(_handle_of(r.collection.source_query) for r in posts)
    manifest = {
        "snapshot": args.snapshot,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "backfill",
        "actor": ACTOR_ID,
        "adapter_version": xquik.ADAPTER_VERSION,
        "schema_version": SCHEMA_VERSION,
        "params": {
            "accounts_file": os.path.relpath(accounts_path, DATA_DIR.parent),
            "accounts_sha256": sha256_file(accounts_path),
            "n_accounts": len(handles),
            "since": args.since, "until": args.until,
            "per_account": args.per_account, "include_replies": args.include_replies,
        },
        "runs": runs,
        "totals": {
            "raw_items": sum(r["item_count"] for r in runs),
            "posts": len(posts),
            "cost_usd": round(sum(r["cost_usd"] or 0 for r in runs), 4),
            "accounts_without_posts": [h for h in handles if per_query[h.lower()] == 0 and per_author[h.lower()] == 0],
            "posts_per_account": dict(sorted(per_author.items())),
        },
        "files": {
            name: {"sha256": sha256_file(can_dir / name), "lines": sum(1 for _ in open(can_dir / name, encoding="utf-8"))}
            for name in ("posts.jsonl", "posts_flat.jsonl")
        },
    }
    (can_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    t = manifest["totals"]
    print(f"[crawl] snapshot {args.snapshot}: {t['posts']} posts, ${t['cost_usd']}, "
          f"{len(t['accounts_without_posts'])} account(s) without posts", flush=True)
    print(f"[crawl] next: make data-push, then commit data/*.dvc", flush=True)
    return manifest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backfill", help="pull each account's posts in a date window")
    b.add_argument("--accounts", required=True, help="text file, one handle per line")
    b.add_argument("--since", required=True, help="YYYY-MM-DD (inclusive)")
    b.add_argument("--until", required=True, help="YYYY-MM-DD (exclusive)")
    b.add_argument("--per-account", type=int, default=300)
    b.add_argument("--snapshot", required=True, help="new snapshot name, e.g. 20261012-pilot-backfill")
    b.add_argument("--include-replies", action="store_true")
    b.add_argument("--batch-size", type=int, default=50, help="accounts per actor run")
    b.add_argument("--max-charge", type=float, help="USD cap per run (default: expected cost + 50%%)")
    args = parser.parse_args(argv)
    if args.cmd == "backfill":
        backfill(args)


if __name__ == "__main__":
    sys.exit(main())
