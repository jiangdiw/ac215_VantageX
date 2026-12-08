"""Weekly counts, burst scores, candidates, features and the 'lasting' label.

Terms used below (week index i = the week a candidate is judged in):
- counts[s][w, v]: documents in source s, week w, that mention name v.
- burst score z at week i: documents in weeks i-2..i-1 vs the share the name had in weeks i-10..i-3,
  z = (obs - exp) / sqrt(max(exp, 1)); brand-new names have exp ~ 0, so z ~ obs.
- candidate: the first week a name enters a source's weekly top-k bursts (sources in Params.candidate_sources).
- features use weeks < i only; the label uses weeks i+4 .. i+11 only. tests/test_features.py checks both.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import Params
from .load import Corpus

FEATURE_COLUMNS = [
    "z", "log_obs_recent", "log_obs_base", "share_recent_per_mille", "share_base_per_mille", "accel",
    "brand_new_here", "brand_new_anywhere",
    "age_weeks", "n_sources_cross", "n_sources_ever", "first_seen_here", "code_not_social",
    "log_cross_arxiv", "log_cross_hackernews", "log_cross_github", "log_cross_huggingface", "log_cross_bluesky",
    "src_arxiv", "src_hackernews", "src_github", "src_huggingface",
    "has_digit", "name_length", "is_acronym",
]
LABEL_COLUMNS = ["label_pre", "label_burst", "label_later", "label_later_docs", "labelable", "y"]


@dataclass
class Counts:
    weeks: list                       # Monday dates
    vocab: list[str]                  # names that can become candidates
    mats: dict[str, np.ndarray]       # source -> (weeks x vocab) document counts
    docs: dict[str, np.ndarray]       # source -> all kept documents per week (denominator of shares)
    totals: dict[str, np.ndarray]     # source -> total documents per name over the window
    first_week: dict[str, np.ndarray]  # source -> first week index with a document (n_weeks if never)


def count(corpus: Corpus, params: Params) -> Counts:
    n_weeks = len(corpus.weeks)
    totals: dict[str, Counter] = {}
    for source, doc_names in corpus.doc_names.items():
        c = Counter()
        for found in doc_names:
            c.update(found)
        totals[source] = c
    vocab = sorted({name for s in params.candidate_sources for name, n in totals.get(s, {}).items()
                    if n >= params.min_total_docs})
    col = {name: j for j, name in enumerate(vocab)}
    mats, docs, tot, first = {}, {}, {}, {}
    for source in params.sources:
        mat = np.zeros((n_weeks, len(vocab)), dtype=np.int32)
        idx = corpus.week_idx.get(source, np.zeros(0, dtype=np.int32))
        for w, found in zip(idx, corpus.doc_names.get(source, [])):
            for name in found:
                j = col.get(name)
                if j is not None:
                    mat[w, j] += 1
        mats[source] = mat
        docs[source] = corpus.docs_per_week.get(source, np.zeros(n_weeks, dtype=np.int64))
        tot[source] = mat.sum(axis=0)
        seen = mat > 0
        first[source] = np.where(seen.any(axis=0), seen.argmax(axis=0), n_weeks)
    return Counts(weeks=list(corpus.weeks), vocab=vocab, mats=mats, docs=docs, totals=tot, first_week=first)


def _window_sum(arr: np.ndarray, lo: int, hi: int) -> np.ndarray:
    """Sum of rows lo..hi-1 (clipped to the array); works for 1-d and 2-d arrays."""
    lo, hi = max(lo, 0), max(min(hi, arr.shape[0]), 0)
    if hi <= lo:
        return np.zeros(arr.shape[1:], dtype=np.float64) if arr.ndim > 1 else np.float64(0)
    return arr[lo:hi].sum(axis=0).astype(np.float64)


def burst(mat: np.ndarray, docs: np.ndarray, i: int, params: Params) -> tuple[np.ndarray, np.ndarray]:
    """(z, obs) for every name at week i, from weeks i-recent-base .. i-1 only."""
    r, b = params.recent_weeks, params.base_weeks
    obs = _window_sum(mat, i - r, i)
    base = _window_sum(mat, i - r - b, i - r)
    docs_recent = _window_sum(docs, i - r, i)
    docs_base = _window_sum(docs, i - r - b, i - r)
    share = base / docs_base if docs_base > 0 else np.zeros_like(base)
    exp = share * docs_recent
    return (obs - exp) / np.sqrt(np.maximum(exp, 1.0)), obs


def features_at(counts: Counts, source: str, j: int, i: int, z: float, params: Params) -> dict:
    """Features of name j surfacing in `source` at week i. Reads weeks < i only."""
    mat = counts.mats[source]
    r, b, c = params.recent_weeks, params.base_weeks, params.cross_weeks
    obs = _window_sum(mat[:, j], i - r, i)
    base = _window_sum(mat[:, j], i - r - b, i - r)
    docs_recent = _window_sum(counts.docs[source], i - r, i)
    firsts = {s: int(f[j]) for s, f in counts.first_week.items() if f[j] < i}   # sources seen before week i
    first_any = min(firsts.values()) if firsts else i
    cross = {s: _window_sum(counts.mats[s][:, j], i - c, i) for s in counts.mats}
    name = counts.vocab[j]
    row = {
        "z": float(z),
        "log_obs_recent": float(np.log1p(obs)),
        "log_obs_base": float(np.log1p(base)),
        "share_recent_per_mille": float(1000 * obs / docs_recent) if docs_recent else 0.0,
        "share_base_per_mille": _share(mat[:, j], counts.docs[source], i - r - b, i - r),
        "accel": float(mat[i - 1, j] - mat[i - 2, j]) if i >= 2 else 0.0,
        "brand_new_here": int(firsts.get(source, i) >= i - r),
        "brand_new_anywhere": int(first_any >= i - r),
        "age_weeks": float(i - first_any),
        "n_sources_cross": int(sum(v > 0 for v in cross.values())),
        "n_sources_ever": len(firsts),
        "first_seen_here": int(firsts.get(source, i) == first_any),
        "code_not_social": int((cross.get("github", 0) + cross.get("huggingface", 0)) > 0 and cross.get("bluesky", 0) == 0),
        "has_digit": int(any(ch.isdigit() for ch in name)),
        "name_length": len(name),
    }
    for s in ("arxiv", "hackernews", "github", "huggingface", "bluesky"):
        row[f"log_cross_{s}"] = float(np.log1p(cross.get(s, 0.0)))
    for s in ("arxiv", "hackernews", "github", "huggingface"):
        row[f"src_{s}"] = int(source == s)
    return row


def _share(mat: np.ndarray, docs: np.ndarray, lo: int, hi: int) -> float:
    """Documents mentioning the name per 1,000 documents of the source, over weeks lo..hi-1."""
    total = _window_sum(docs, lo, hi)
    return float(1000 * _window_sum(mat, lo, hi) / total) if total > 0 else 0.0


def label_at(counts: Counts, source: str, j: int, i: int, params: Params) -> dict:
    """'Lasting' label of name j surfacing in `source` at week i. Reads weeks i+label_skip .. on (and the burst).

    The three averages are shares (per 1,000 documents of the source), not raw counts: how many items a source
    yields per week changes over the window (GitHub tripled between December and March, Hugging Face jumped in
    October), and raw counts would call every name of a growing source 'lasting'. The minimum activity check
    (label_min_weekly) stays in documents per week.
    """
    mat, docs = counts.mats[source][:, j], counts.docs[source]
    n_weeks = mat.shape[0]
    r, b = params.recent_weeks, params.base_weeks
    lo, hi = i + params.label_skip, i + params.label_skip + params.label_span
    burst = _share(mat, docs, i - r, i)
    pre = _share(mat, docs, i - r - b, i - r)
    if hi > n_weeks:
        return {"label_pre": pre, "label_burst": burst, "label_later": np.nan, "label_later_docs": np.nan,
                "labelable": False, "y": pd.NA}
    later = _share(mat, docs, lo, hi)
    later_docs = _window_sum(mat, lo, hi) / params.label_span
    y = (later >= params.label_keep_fraction * burst and later >= params.label_above_pre * pre
         and later_docs >= params.label_min_weekly)
    return {"label_pre": pre, "label_burst": burst, "label_later": later, "label_later_docs": later_docs,
            "labelable": True, "y": int(y)}


def display_name(corpus: Corpus, name: str) -> str:
    spellings = corpus.spellings.get(name)
    return spellings.most_common(1)[0][0] if spellings else name


def candidates(counts: Counts, corpus: Corpus, params: Params) -> pd.DataFrame:
    """One row per (source, name) at the first week the name enters that source's weekly top-k bursts.

    Weeks run up to n_weeks inclusive: week n_weeks is "now" (judged on all complete weeks), unlabeled.
    """
    n_weeks = len(counts.weeks)
    rows = []
    for source in params.candidate_sources:
        if source not in counts.mats:
            continue
        eligible = counts.totals[source] >= params.min_total_docs
        seen = np.zeros(len(counts.vocab), dtype=bool)
        for i in range(params.history_weeks, n_weeks + 1):
            z, obs = burst(counts.mats[source], counts.docs[source], i, params)
            ok = eligible & (obs >= params.min_obs) & np.isfinite(z) & (z > 0)
            if not ok.any():
                continue
            pool = np.flatnonzero(ok)
            top = pool[np.argsort(-z[pool], kind="stable")[: params.top_k]]
            for j in top:
                if seen[j]:
                    continue
                seen[j] = True
                name = counts.vocab[j]
                week = counts.weeks[i] if i < n_weeks else counts.weeks[-1] + pd.Timedelta(days=7)
                row = {"source": source, "name": name, "display": display_name(corpus, name),
                       "week": pd.Timestamp(week), "week_idx": i}
                row.update(features_at(counts, source, j, i, z[j], params))
                row["is_acronym"] = int(row["display"].isupper() and len(row["display"]) >= 2)
                row.update(label_at(counts, source, j, i, params))
                rows.append(row)
    columns = ["source", "name", "display", "week", "week_idx"] + FEATURE_COLUMNS + LABEL_COLUMNS
    out = pd.DataFrame(rows, columns=columns)
    out["y"] = out["y"].astype("Int8")
    out["labelable"] = out["labelable"].astype(bool)
    return out.sort_values(["week_idx", "source", "z"], ascending=[True, True, False]).reset_index(drop=True)


def weekly_long(counts: Counts) -> pd.DataFrame:
    """Non-zero weekly counts as a long table (source, week, name, docs) for scoring and display."""
    parts = []
    for source, mat in counts.mats.items():
        w, j = np.nonzero(mat)
        parts.append(pd.DataFrame({"source": source, "week": pd.to_datetime([counts.weeks[k] for k in w]),
                                   "name": [counts.vocab[k] for k in j], "docs": mat[w, j]}))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["source", "week", "name", "docs"])


def name_table(counts: Counts, corpus: Corpus) -> pd.DataFrame:
    n_weeks = len(counts.weeks)
    data = {"name": counts.vocab, "display": [display_name(corpus, n) for n in counts.vocab]}
    for source in counts.mats:
        data[f"total_{source}"] = counts.totals[source]
    first = np.min(np.vstack([counts.first_week[s] for s in counts.mats]), axis=0)
    data["first_week"] = [pd.Timestamp(counts.weeks[f]) if f < n_weeks else pd.NaT for f in first]
    return pd.DataFrame(data)
