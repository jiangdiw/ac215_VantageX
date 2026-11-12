"""Weekly freeze: turn all raw files into one immutable, deduplicated data version.

A snapshot is a folder `frozen/<snapshot>/` holding, per source,
  <source>.jsonl.gz          one row per item (the latest observation + first/last seen)
  <source>.history.jsonl.gz  metric values over time for items observed on more than one day
and a `manifest.json` (checksums, counts, coverage, what is new since the previous snapshot).
A snapshot is never overwritten. `frozen/LATEST.json` points at the newest one.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
from collections import Counter
from datetime import date, timedelta
from typing import Any

from . import __version__, clean, common, config
from .common import log

SOURCES = ["arxiv", "hackernews", "github", "huggingface", "bluesky"]
_RUN_DATE = re.compile(r"run_date=(\d{4}-\d{2}-\d{2})/")


def _raw_keys(store: Any, source: str, cutoff: date) -> list[str]:
    """Backfill files first, then daily files in run-date order; daily runs after `cutoff` are left out."""
    backfill, daily = [], []
    for key in store.list(f"raw/{source}/"):
        if not key.endswith(".jsonl.gz"):
            continue
        m = _RUN_DATE.search(key)
        if m is None:
            backfill.append(key)
        elif date.fromisoformat(m.group(1)) <= cutoff:
            daily.append((m.group(1), key))
    return sorted(backfill) + [k for _, k in sorted(daily)]


def _add_observation(row: dict[str, Any], day: str, observed_at: str, metrics: dict[str, Any]) -> None:
    """Track the last observation of each day. Items seen on one day only keep a single tuple (saves memory)."""
    days = row.get("_days")
    if days is None:
        one = row.get("_one")
        if one is None or one[0] == day:
            if one is None or observed_at >= one[1]:
                row["_one"] = (day, observed_at, metrics)
            return
        row["_days"] = {one[0]: (one[1], one[2]), day: (observed_at, metrics)}
        row["_one"] = None
        return
    prev = days.get(day)
    if prev is None or observed_at >= prev[0]:
        days[day] = (observed_at, metrics)


def _shard_of(key: str, shards: int) -> int:
    return int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) % shards  # stable across runs (unlike hash())


class _GzLines:
    """Gzipped JSON lines built row by row (the compressed bytes are far smaller than the text)."""

    def __init__(self) -> None:
        self._buf = io.BytesIO()
        self._gz = gzip.GzipFile(fileobj=self._buf, mode="wb", mtime=0)
        self.count = 0

    def write(self, row: dict[str, Any]) -> None:
        self._gz.write((json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
        self.count += 1

    def finish(self) -> bytes:
        self._gz.close()
        return self._buf.getvalue()


def _merge_source(store: Any, keys: list[str], shard: int = 0, shards: int = 1) -> dict[str, dict[str, Any]]:
    """Fold every observation of an item into one row: newest content, first/last seen, queries that found it."""
    merged: dict[str, dict[str, Any]] = {}
    for raw_key in keys:
        for item in store.iter_jsonl_gz(raw_key):
            key = common.item_key(item)
            if shards > 1 and _shard_of(key, shards) != shard:
                continue
            query = item.get("query")
            cur = merged.get(key)
            if cur is None:
                row = {k: v for k, v in item.items() if k != "query"}
                row.update(queries={query} if query else set(), first_observed_at=item["observed_at"],
                           last_observed_at=item["observed_at"])
                _add_observation(row, item["observed_at"][:10], item["observed_at"], item["metrics"])
                merged[key] = row
                continue
            if query:
                cur["queries"].add(query)
            cur["first_observed_at"] = min(cur["first_observed_at"], item["observed_at"])
            _add_observation(cur, item["observed_at"][:10], item["observed_at"], item["metrics"])
            if item["observed_at"] >= cur["last_observed_at"]:  # newer observation: its content wins
                carry = {k: cur[k] for k in ("queries", "first_observed_at", "_one", "_days") if k in cur}
                row = {k: v for k, v in item.items() if k != "query"}
                row.update(carry, last_observed_at=item["observed_at"])
                merged[key] = row
    return merged


def _final_rows(merged: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for key in sorted(merged, key=lambda k: (merged[k]["created_at"], k)):
        row = {k: v for k, v in merged[key].items() if not k.startswith("_")}
        row["queries"] = sorted(row["queries"])
        row["n_observation_days"] = len(merged[key]["_days"]) if merged[key].get("_days") else 1
        rows.append(row)
    return rows


def _history_rows(merged: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Metric values per observation day, only for items seen on more than one day."""
    return [
        {"key": key, "day": day, "observed_at": obs[0], "metrics": obs[1]}
        for key in sorted(merged) if merged[key].get("_days")
        for day, obs in sorted(merged[key]["_days"].items())
    ]


def _apply_clean(merged: dict[str, dict[str, Any]], dropped: Counter[str]) -> None:
    """Remove rows that fail the cleaning rules (and with them their history); tag the kept ones with `lang`."""
    for key in list(merged):
        lang, reason = clean.judge(merged[key])
        if reason:
            dropped[reason] += 1
            del merged[key]
        elif lang:
            merged[key]["lang"] = lang


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def latest(store: Any) -> dict[str, Any] | None:
    return store.get_json("frozen/LATEST.json") if store.exists("frozen/LATEST.json") else None


def freeze(store: Any, snapshot: str | None = None, cutoff: date | None = None,
           sources: list[str] | None = None, apply_clean: bool = True) -> dict[str, Any]:
    """Write a new version. With `apply_clean` (default) non-English and off-topic rows are left out of it."""
    now = common.utcnow()
    cutoff = cutoff or now.date()
    snapshot = snapshot or cutoff.strftime("%Y%m%d")
    base = f"frozen/{snapshot}"
    if store.exists(f"{base}/manifest.json"):
        raise SystemExit(f"snapshot {snapshot} already exists and is immutable; pick another --snapshot")
    parent = latest(store)
    parent_name = parent["snapshot"] if parent else None
    parent_manifest = store.get_json(f"frozen/{parent_name}/manifest.json") if parent_name else None

    manifest: dict[str, Any] = {
        "snapshot": snapshot, "created_at": common.to_iso(now), "cutoff": cutoff.isoformat(),
        "parent": parent_name, "item_schema": common.SCHEMA_VERSION, "collector_version": __version__,
        "sources": {}, "warnings": [],
        "cleaning": {"version": config.CLEAN_VERSION,
                     "applied": apply_clean, "keep_unknown_language": config.KEEP_UNKNOWN_LANGUAGE,
                     "language_filter_sources": config.LANGUAGE_FILTER_SOURCES} if apply_clean else {"applied": False},
    }
    for source in sources or SOURCES:
        keys = _raw_keys(store, source, cutoff)
        if not keys:
            manifest["warnings"].append(f"{source}: no raw files found")
            log("WARNING", "no raw files", source=source)
            continue
        shards = config.FREEZE_SHARDS.get(source, 1)
        old = None
        if parent_manifest and source in parent_manifest.get("sources", {}):
            old = {common.item_key(r) for r in store.iter_jsonl_gz(f"frozen/{parent_name}/{source}.jsonl.gz")}
        items_out, history_out = _GzLines(), _GzLines()
        by_month: Counter[str] = Counter()
        dropped: Counter[str] = Counter()
        created_min = created_max = last_observed = None
        new_items = 0
        for shard in range(shards):  # one hash bucket at a time keeps memory flat
            merged = _merge_source(store, keys, shard, shards)
            if apply_clean:
                _apply_clean(merged, dropped)
            for row in _final_rows(merged):
                items_out.write(row)
                by_month[row["created_at"][:7]] += 1
                created_min = row["created_at"] if created_min is None else min(created_min, row["created_at"])
                created_max = row["created_at"] if created_max is None else max(created_max, row["created_at"])
                last_observed = row["last_observed_at"] if last_observed is None else max(last_observed, row["last_observed_at"])
            for row in _history_rows(merged):
                history_out.write(row)
            if old is not None:
                new_items += sum(1 for k in merged if k not in old)
            del merged
        data, hist_data = items_out.finish(), history_out.finish()
        store.put_bytes(f"{base}/{source}.jsonl.gz", data)
        store.put_bytes(f"{base}/{source}.history.jsonl.gz", hist_data)
        count, hist_count = items_out.count, history_out.count
        info: dict[str, Any] = {
            "file": f"{source}.jsonl.gz", "sha256": _sha(data), "bytes": len(data), "items": count,
            "history_file": f"{source}.history.jsonl.gz", "history_sha256": _sha(hist_data),
            "history_rows": hist_count, "raw_files": len(keys),
            "raw_keys_sha256": _sha("\n".join(keys).encode()),
            "created_min": created_min, "created_max": created_max, "last_observed_at": last_observed,
            "items_by_month": dict(sorted(by_month.items())), "shards": shards,
        }
        if old is not None:
            info["new_items_since_parent"] = new_items
        if apply_clean:
            info["excluded"] = dict(sorted(dropped.items()))
        manifest["sources"][source] = info
        if info["last_observed_at"] and info["last_observed_at"] < common.to_iso(now - timedelta(days=config.FREEZE_MAX_AGE_DAYS)):
            manifest["warnings"].append(f"{source}: newest observation is older than {config.FREEZE_MAX_AGE_DAYS} days")
        log("INFO", "source frozen", source=source, items=count, history_rows=hist_count, snapshot=snapshot)
    store.put_json(f"{base}/manifest.json", manifest)
    store.put_json("frozen/LATEST.json", {"snapshot": snapshot, "created_at": manifest["created_at"],
                                          "cutoff": manifest["cutoff"]})
    return manifest


def version_row(manifest: dict[str, Any]) -> str:
    """One markdown table row for data/DATA_VERSION.md."""
    counts = ", ".join(f"{s} {i['items']:,}" for s, i in manifest["sources"].items())
    return f"| {manifest['snapshot']} | {manifest['cutoff']} | {manifest['parent'] or '-'} | {counts} |"


def export(store: Any, snapshot: str, dest: str) -> list[str]:
    """Copy one frozen snapshot to a local folder (for `dvc add`)."""
    from pathlib import Path

    prefix = f"frozen/{snapshot}/"
    keys = store.list(prefix)
    if not keys:
        raise SystemExit(f"no snapshot named {snapshot}")
    out = []
    for key in keys:
        target = Path(dest) / key[len(prefix):]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(store.get_bytes(key))
        out.append(str(target))
    return out
