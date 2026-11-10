"""Score the names that surfaced recently and write trends.json, the file the trend API serves.

Which rows: candidates whose label is not known yet (the last label_skip + label_span weeks plus week "now"),
i.e. names that surfaced in the last ~3 months. Each gets the saved model's lasting score.

What trends.json holds (schema trends.v1; no text of any item, only names, counts and scores):
- meta: as-of week, data / features / model versions, gate result and evaluation summary, score meaning.
- items: one row per (name, source, detected week), ranked by lasting score, with the strongest reasons
  (logistic-regression contribution of each standardized feature) and the cross-platform signals.
- series: weekly document counts per source for each scored name over the last `series_weeks` weeks.

The lasting score ranks names; it is not a calibrated probability (the model is trained with balanced class
weights, so scores sit higher than the ~10-15% base rate). Use the rank, or compare with meta.evaluation.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from .build import git_commit

SCHEMA = "trends.v1"
SOURCES = ["arxiv", "hackernews", "github", "huggingface", "bluesky"]

# feature -> (text when the value is high / true, text when it is low / false)
REASONS = {
    "n_sources_cross": ("mentioned on many sources in the last 4 weeks", "mentioned on few sources in the last 4 weeks"),
    "n_sources_ever": ("has appeared on many sources", "has appeared on few sources"),
    "first_seen_here": ("first seen on this source", "spread here from another source"),
    "code_not_social": ("on GitHub / Hugging Face but not on Bluesky", "discussed on Bluesky or not on code sites"),
    "log_cross_arxiv": ("many arXiv mentions in the last 4 weeks", "few arXiv mentions in the last 4 weeks"),
    "log_cross_hackernews": ("many Hacker News mentions in the last 4 weeks", "few Hacker News mentions in the last 4 weeks"),
    "log_cross_github": ("many GitHub mentions in the last 4 weeks", "few GitHub mentions in the last 4 weeks"),
    "log_cross_huggingface": ("many Hugging Face mentions in the last 4 weeks",
                              "few Hugging Face mentions in the last 4 weeks"),
    "log_cross_bluesky": ("many Bluesky mentions in the last 4 weeks", "few Bluesky mentions in the last 4 weeks"),
    "src_arxiv": ("surfaced on arXiv", "did not surface on arXiv"),
    "src_hackernews": ("surfaced on Hacker News", "did not surface on Hacker News"),
    "src_github": ("surfaced on GitHub", "did not surface on GitHub"),
    "src_huggingface": ("surfaced on Hugging Face", "did not surface on Hugging Face"),
    "has_digit": ("name contains a number (version, size)", "name has no number"),
    "name_length": ("long name", "short name"),
    "is_acronym": ("name is an acronym", "name is not an acronym"),
}


class ScoreError(RuntimeError):
    pass


def contributions(model, X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray] | None:
    """Standardized features and their contribution to the logit, for a StandardScaler + LogisticRegression
    pipeline (None for other models)."""
    steps = getattr(model, "steps", None)
    if not steps or len(steps) != 2 or not hasattr(steps[-1][1], "coef_"):
        return None
    std = steps[0][1].transform(X)
    return std, std * steps[-1][1].coef_[0]


def reasons(row_contrib: np.ndarray, row_std: np.ndarray, cols: list[str], top: int = 3) -> list[dict]:
    """The features that move this row's score most; the text describes the row's own value (above or below
    the training average), the effect says which way it moves the score."""
    order = np.argsort(-np.abs(row_contrib))[:top]
    out = []
    for j in order:
        if abs(row_contrib[j]) <= 1e-9:
            continue
        high, low = REASONS.get(cols[j], (f"high {cols[j]}", f"low {cols[j]}"))
        out.append({"feature": cols[j], "label": high if row_std[j] > 0 else low,
                    "effect": "raises" if row_contrib[j] > 0 else "lowers",
                    "contribution": round(float(row_contrib[j]), 3)})
    return out


def run(features_dir: str, model_dir: str, out: str, series_weeks: int = 16, allow_failed_gate: bool = False,
        log=print) -> dict:
    fdir, mdir = Path(features_dir), Path(model_dir)
    card = json.loads((fdir / "data_card.json").read_text())
    saved = joblib.load(mdir / "model.joblib")
    metrics = json.loads((mdir / "metrics.json").read_text())
    if card.get("null_test"):
        raise ScoreError(f"{fdir} is a null-test feature build; score real data")
    if saved["features_version"] != card["features_version"]:
        raise ScoreError(f"model expects features {saved['features_version']}, got {card['features_version']}")
    if not saved["gate"]["passed"] and not allow_failed_gate:
        raise ScoreError("the model did not pass its evaluation gate; refusing to publish its scores")

    cands = pd.read_parquet(fdir / "candidates.parquet")
    cols = saved["features"]
    missing = [c for c in cols if c not in cands]
    if missing:
        raise ScoreError(f"features missing from candidates: {missing}")
    rows = cands[~cands["labelable"].astype(bool)].copy()
    n_weeks = card["weeks"]["n"]
    as_of = pd.Timestamp(card["weeks"]["last"]) + timedelta(weeks=1)     # week "now" (week_idx == n_weeks)
    model = saved["model"]
    rows["lasting_score"] = model.predict_proba(rows[cols])[:, 1] if len(rows) else []
    parts = contributions(model, rows[cols]) if len(rows) else None
    rows["reasons"] = [reasons(parts[1][i], parts[0][i], cols) if parts is not None else [] for i in range(len(rows))]
    rows = rows.sort_values(["lasting_score", "name"], ascending=[False, True]).reset_index(drop=True)

    items = []
    for i, r in enumerate(rows.itertuples(index=False)):
        recent = [s for s in SOURCES if getattr(r, f"log_cross_{s}", 0) > 0]
        items.append({
            "rank": i + 1, "name": r.name, "display": r.display, "source": r.source,
            "detected_week": pd.Timestamp(r.week).date().isoformat(), "weeks_ago": int(n_weeks - r.week_idx),
            "lasting_score": round(float(r.lasting_score), 4), "burst_z": round(float(r.z), 2),
            "n_sources_last_4_weeks": int(r.n_sources_cross), "sources_last_4_weeks": recent,
            "reasons": r.reasons})

    weekly = pd.read_parquet(fdir / "weekly_counts.parquet")
    weeks = [pd.Timestamp(card["weeks"]["last"]) - timedelta(weeks=series_weeks - 1 - k) for k in range(series_weeks)]
    weekly = weekly[weekly["name"].isin(set(rows["name"])) & weekly["week"].isin(weeks)]
    series = {}
    for name, g in weekly.groupby("name"):
        table = g.pivot_table(index="week", columns="source", values="docs", aggfunc="sum").reindex(weeks).fillna(0)
        series[name] = {s: [int(v) for v in table[s]] for s in SOURCES if s in table and table[s].sum() > 0}

    best = saved["kind"]
    real = metrics["real"][best]
    gate = saved["gate"]
    meta = {
        "schema": SCHEMA,
        "as_of_week": as_of.date().isoformat(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_version": card["data_version"], "features_version": card["features_version"],
        "model": {"version": saved["model_version"], "kind": best, "feature_set": saved["feature_set"],
                  "trained_on_data_version": saved["data_version"], "trained_at": saved.get("trained_at"),
                  "wandb_run": metrics.get("wandb_run")},
        "gate": {k: gate.get(k) for k in ("passed", "roc_auc", "p_value", "null_roc_auc_mean", "null_roc_auc_sd",
                                          "gap_in_null_sd")},
        "evaluation": {"test_rows": metrics["evaluation"]["test_rows"], "base_rate": metrics["evaluation"]["base_rate"],
                       "roc_auc": real["roc_auc"], "roc_auc_ci95": real["roc_auc_ci95"],
                       "precision_at_5": real["precision_at_5"], "precision_at_10": real["precision_at_10"]},
        "label": "lasting: the name's share of its source in weeks t+4..t+11 is at least half its burst share and "
                 "twice its earlier share (see src/trends/README.md)",
        "score_note": "lasting_score ranks names; it is not a calibrated probability. On held-out weeks about "
                      f"{real['precision_at_5']:.0%} of each week's top-5 names lasted, vs a base rate of "
                      f"{metrics['evaluation']['base_rate']:.0%}.",
        "series_weeks": [w.date().isoformat() for w in weeks],
        "counts": {"items": len(items), "names": int(rows["name"].nunique()),
                   "new_this_week": int((rows["week_idx"] == n_weeks).sum())},
        "git_commit": git_commit(),
    }
    doc = {"meta": meta, "items": items, "series": series}
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, indent=1) + "\n")
    log(f"scored {len(items)} recent candidates ({meta['counts']['names']} names, "
        f"{meta['counts']['new_this_week']} new this week, as of {meta['as_of_week']}); wrote {target}")
    return meta
