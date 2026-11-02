"""Command line: python -m collect {backfill,daily,freeze,export,check}."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from typing import Callable

from . import check, common, config, freeze, runner
from .runner import Chunk
from .storage import open_store
from .sources import arxiv, bluesky, github, hackernews, huggingface

PLANNERS: dict[str, Callable[[str, date, date], list[Chunk]]] = {
    "arxiv": arxiv.plan, "hackernews": hackernews.plan, "github": github.plan,
    "huggingface": huggingface.plan, "bluesky": bluesky.plan,
}


def plan_all(mode: str, since: date, until: date, sources: list[str]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for name in sources:
        chunks.extend(PLANNERS[name](mode, since, until))
    return chunks


def _date(text: str) -> date:
    return date.fromisoformat(text)


def _sources(args: argparse.Namespace) -> list[str]:
    return args.source or list(PLANNERS)


def cmd_backfill(args: argparse.Namespace, store) -> int:
    today = common.utcnow().date()
    until = args.until or today                      # today is left to the daily job
    since = args.since or (today - timedelta(days=365))
    chunks = plan_all("backfill", since, until, _sources(args))
    common.log("INFO", "backfill planned", since=since, until=until, chunks=len(chunks))
    report = runner.execute(store, chunks, run_date=today.isoformat(), force=args.force, max_chunks=args.max_chunks)
    return 0 if report["failed"] == 0 else 1


def cmd_daily(args: argparse.Namespace, store) -> int:
    run_date = args.date or common.utcnow().date()
    until = run_date + timedelta(days=1)
    chunks: list[Chunk] = []
    for name in _sources(args):
        since = until - timedelta(days=config.DAILY_LOOKBACK_DAYS[name])
        chunks.extend(PLANNERS[name]("daily", since, until))
    report = runner.execute(store, chunks, run_date=run_date.isoformat(), force=args.force)
    return 0 if report["failed"] == 0 else 1


def cmd_freeze(args: argparse.Namespace, store) -> int:
    manifest = freeze.freeze(store, snapshot=args.snapshot, cutoff=args.cutoff, sources=args.source,
                             apply_clean=not args.no_clean)
    print(json.dumps(manifest, indent=2))
    print("\nAdd this row to data/DATA_VERSION.md:\n" + freeze.version_row(manifest))
    return 0


def cmd_export(args: argparse.Namespace, store) -> int:
    files = freeze.export(store, args.snapshot, args.dest)
    print("\n".join(files))
    return 0


def cmd_check(args: argparse.Namespace, store) -> int:
    report, ok = check.run_check(store, max_age_hours=args.max_age_hours, backfill_since=args.backfill_since,
                                  backfill_until=args.backfill_until)
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m collect", description="VantageX trend data collection")
    parser.add_argument("--store", default=os.environ.get("COLLECT_STORE", "data/trends_store"),
                        help="local folder or gs://bucket/prefix (env COLLECT_STORE)")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_sources(p):
        p.add_argument("--source", action="append", choices=list(PLANNERS), help="repeatable; default all five")

    p = sub.add_parser("backfill", help="fetch history (default: the last 365 days); safe to re-run, skips finished chunks")
    add_sources(p)
    p.add_argument("--since", type=_date)
    p.add_argument("--until", type=_date, help="exclusive; default today")
    p.add_argument("--force", action="store_true", help="re-fetch chunks that already exist")
    p.add_argument("--max-chunks", type=int, help="stop after this many chunks (for smoke tests)")
    p.set_defaults(func=cmd_backfill)

    p = sub.add_parser("daily", help="incremental refresh: recent window per source")
    add_sources(p)
    p.add_argument("--date", type=_date, help="run date (default today, UTC)")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_daily)

    p = sub.add_parser("freeze", help="write a new immutable data version from all raw files")
    add_sources(p)
    p.add_argument("--snapshot", help="name, default YYYYMMDD of the cutoff")
    p.add_argument("--cutoff", type=_date, help="include daily runs up to this date (default today)")
    p.add_argument("--no-clean", action="store_true",
                   help="keep every row (no English-only / on-topic filter), like version 20261102")
    p.set_defaults(func=cmd_freeze)

    p = sub.add_parser("export", help="copy a frozen snapshot to a local folder (then `dvc add` it)")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--dest", required=True)
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("check", help="freshness / completeness report; exit 1 if something is wrong")
    p.add_argument("--max-age-hours", type=float)
    p.add_argument("--backfill-since", type=_date, help="also list backfill chunks missing since this date")
    p.add_argument("--backfill-until", type=_date, help="end (exclusive) of that backfill; use the same value as the backfill run")
    p.set_defaults(func=cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    store = open_store(args.store)
    return args.func(args, store)


if __name__ == "__main__":
    sys.exit(main())
