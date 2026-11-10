"""Feature build: data version -> candidates.parquet, weekly_counts.parquet, names.parquet, data_card.json."""
from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from . import __version__, features
from .config import FEATURES_VERSION, Params
from .load import load


def git_commit() -> str | None:
    if os.environ.get("GIT_COMMIT"):
        return os.environ["GIT_COMMIT"]
    here = Path(__file__).parent
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5,
                              cwd=here).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "."], capture_output=True, text=True,
                               timeout=5, cwd=here.parent).stdout.strip()
        return (head + ("-dirty" if dirty else "")) or None
    except (OSError, subprocess.SubprocessError):
        return None


def data_card(corpus, counts, cands: pd.DataFrame, params: Params, seconds: float) -> dict:
    labeled = cands[cands["labelable"]]
    by_source = {}
    for source in params.candidate_sources:
        part = cands[cands["source"] == source]
        lab = part[part["labelable"]]
        by_source[source] = {"candidates": int(len(part)), "labeled": int(len(lab)),
                             "positive_rate": round(float(lab["y"].astype(float).mean()), 4) if len(lab) else None}
    return {
        "features_version": FEATURES_VERSION,
        "code_version": __version__,
        "git_commit": git_commit(),
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_version": corpus.snapshot,
        "cutoff": corpus.cutoff.isoformat(),
        "null_test": params.null_seed is not None,
        "weeks": {"first": corpus.weeks[0].isoformat(), "last": corpus.weeks[-1].isoformat(), "n": len(corpus.weeks)},
        "cleaning": corpus.cleaning,
        "rows_by_source": corpus.stats,
        "vocabulary": {"names": len(counts.vocab),
                       "rule": f">= {params.min_total_docs} documents in one candidate source"},
        "candidates": {"total": int(len(cands)), "labeled": int(len(labeled)),
                       "positive_rate": round(float(labeled["y"].astype(float).mean()), 4) if len(labeled) else None,
                       "unlabeled_recent": int((~cands["labelable"]).sum()),
                       "first_week": str(cands["week"].min().date()) if len(cands) else None,
                       "last_labeled_week": str(labeled["week"].max().date()) if len(labeled) else None,
                       "by_source": by_source},
        "features": features.FEATURE_COLUMNS,
        "label": {"name": "lasting",
                  "definition": (f"on the source where the name surfaced at week t, in documents per 1,000 of that source: share in weeks "
                                 f"t+{params.label_skip}..t+{params.label_skip + params.label_span - 1} >= "
                                 f"{params.label_keep_fraction} x the burst average (t-{params.recent_weeks}..t-1), "
                                 f">= {params.label_above_pre} x the average before the burst "
                                 f"(t-{params.history_weeks}..t-{params.recent_weeks + 1}), and >= "
                                 f"{params.label_min_weekly} document per week")},
        "params": params.to_dict(),
        "runtime_seconds": round(seconds, 1),
    }


def run(data: str, out: str, params: Params, cache_dir: str | None = None, log=print) -> dict:
    start = time.time()
    log(f"loading {data}" + (f" (null test, seed {params.null_seed})" if params.null_seed is not None else ""))
    corpus = load(data, params, cache_dir)
    for source, stats in corpus.stats.items():
        log(f"  {source}: {stats}")
    counts = features.count(corpus, params)
    log(f"vocabulary: {len(counts.vocab)} names; weeks {corpus.weeks[0]} .. {corpus.weeks[-1]}")
    cands = features.candidates(counts, corpus, params)
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    cands.to_parquet(target / "candidates.parquet", index=False)
    features.weekly_long(counts).to_parquet(target / "weekly_counts.parquet", index=False)
    features.name_table(counts, corpus).to_parquet(target / "names.parquet", index=False)
    card = data_card(corpus, counts, cands, params, time.time() - start)
    (target / "data_card.json").write_text(json.dumps(card, indent=2, default=str) + "\n")
    c = card["candidates"]
    log(f"candidates: {c['total']} ({c['labeled']} labeled, positive rate {c['positive_rate']}); "
        f"wrote {target} in {card['runtime_seconds']} s")
    return card
