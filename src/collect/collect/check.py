"""Health checks: is each source fresh, did the last runs succeed, is the backfill complete, is a recent freeze there?"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from . import common, config
from .freeze import SOURCES, latest


def _run_reports(store: Any) -> list[dict[str, Any]]:
    return [store.get_json(k) for k in store.list("runs/") if k.endswith(".json")]


def source_status(reports: list[dict[str, Any]], now: datetime, max_age_hours: dict[str, float]) -> dict[str, dict[str, Any]]:
    """For each source: time of the last clean daily run, and any errors in the newest daily run."""
    out: dict[str, dict[str, Any]] = {}
    daily = sorted((r for r in reports if "daily" in r.get("modes", [])), key=lambda r: r["finished_at"])
    for source in SOURCES:
        runs = [r for r in daily if source in r.get("sources", [])]
        clean = [r for r in runs if not any(e.get("source") == source for e in r.get("errors", []))
                 and not any(c["source"] == source and c["status"] != "ok" for c in r["chunks"])]
        last_ok = clean[-1]["finished_at"] if clean else None
        last_errors = [e for e in (runs[-1].get("errors", []) if runs else []) if e.get("source") == source]
        age_h = None
        if last_ok:
            age_h = (now - datetime.fromisoformat(last_ok.replace("Z", "+00:00"))).total_seconds() / 3600
        problems = []
        if last_ok is None:
            problems.append("no successful daily run")
        elif age_h > max_age_hours[source]:
            problems.append(f"last success {age_h:.0f}h ago (limit {max_age_hours[source]:.0f}h)")
        if last_errors:
            problems.append(f"newest run had {len(last_errors)} error(s): {last_errors[0].get('error', '')[:120]}")
        out[source] = {"last_ok": last_ok, "age_hours": None if age_h is None else round(age_h, 1), "problems": problems}
    return out


def missing_backfill(store: Any, since: date, until: date) -> dict[str, dict[str, Any]]:
    from .cli import plan_all

    result: dict[str, dict[str, Any]] = {}
    for chunk in plan_all("backfill", since, until, SOURCES):
        entry = result.setdefault(chunk.source, {"planned": 0, "missing": 0, "examples": []})
        entry["planned"] += 1
        if not store.exists(chunk.key("-")):
            entry["missing"] += 1
            if len(entry["examples"]) < 3:
                entry["examples"].append(f"{chunk.variant} {chunk.start}..{chunk.end}")
    return result


def run_check(store: Any, *, max_age_hours: float | None = None, backfill_since: date | None = None,
              backfill_until: date | None = None, now: datetime | None = None) -> tuple[dict[str, Any], bool]:
    now = now or common.utcnow()
    limits = {s: (max_age_hours if max_age_hours else config.STALE_HOURS[s]) for s in SOURCES}
    report: dict[str, Any] = {"checked_at": common.to_iso(now),
                              "sources": source_status(_run_reports(store), now, limits)}
    problems = [f"{s}: {p}" for s, info in report["sources"].items() for p in info["problems"]]
    last = latest(store)
    if last is None:
        problems.append("freeze: no frozen snapshot yet")
    else:
        age_days = (now - datetime.fromisoformat(last["created_at"].replace("Z", "+00:00"))).days
        report["latest_snapshot"] = {**last, "age_days": age_days}
        if age_days > config.FREEZE_MAX_AGE_DAYS:
            problems.append(f"freeze: newest snapshot {last['snapshot']} is {age_days} days old")
    if backfill_since:
        gaps = missing_backfill(store, backfill_since, backfill_until or now.date())
        report["backfill"] = gaps
        problems += [f"backfill {s}: {g['missing']} of {g['planned']} chunks missing" for s, g in gaps.items() if g["missing"]]
    report["partial_chunks"] = [
        {"source": c["source"], "variant": c["variant"], "start": c["start"], "unavailable": c["meta"]["unavailable_slices"]}
        for r in _run_reports(store) for c in r.get("chunks", [])
        if c.get("status") == "ok" and c.get("meta", {}).get("unavailable_slices")
    ]
    report["problems"] = problems
    return report, not problems
