"""Train and evaluate the 'lasting vs spike' model on a candidates table (output of `python -m trends features`).

Evaluation (no random shuffles; time only moves forward):
- Rolling origin: test on 4-week blocks; for a block starting at week T, train only on candidates whose label
  window has ended before T (week_idx + label_skip + label_span <= T). This embargo keeps the test period's
  weeks out of every training label.
- Out-of-fold predictions of all blocks are pooled; ROC-AUC (bootstrap 95% interval, permutation p-value),
  PR-AUC and the share of truly lasting names among each week's top 5 / top 10 are reported.
- The same evaluation runs on several null versions (document weeks shuffled with different seeds).

What the null runs showed on 20261102: burst-size features (z, counts and shares before and during the burst)
predict the label about as well on shuffled data (mean ROC-AUC 0.58) as on real data (0.61). They capture
statistical regression to the mean, not trends. Cross-platform and name features score 0.66 on real data and
0.53 ± 0.06 on shuffled data. So the model uses the `cross_name` feature set by default; `all` is kept as a
comparison scorer.

Gate (all must hold for the chosen model):
- ROC-AUC >= min_auc;
- permutation p-value < max_p_value / number of candidate models (Bonferroni: the best model is picked);
- with >= 2 null runs: real ROC-AUC >= null mean + min_null_gap_sd x null sd; with one: null <= max_null_auc.
On synthetic pure noise an AUC of 0.55 alone passed 2 of 5 runs; the p-value condition (labels shuffled within
each test block) lets about 1 in 10 through, and the null-gap condition is the stricter check on real data.
The final model is refit on every labeled candidate and saved for scoring.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import __version__
from .build import git_commit
from .categorize import CATEGORY_COLUMNS, add_features
from .features import FEATURE_COLUMNS

MODEL_VERSION = "lasting.v1"

CROSS_PLATFORM = ["n_sources_cross", "n_sources_ever", "first_seen_here", "code_not_social", "log_cross_arxiv",
                  "log_cross_hackernews", "log_cross_github", "log_cross_huggingface", "log_cross_bluesky"]
NAME = ["src_arxiv", "src_hackernews", "src_github", "src_huggingface", "has_digit", "name_length", "is_acronym"]
FEATURE_SETS = {"cross_name": CROSS_PLATFORM + NAME, "all": list(FEATURE_COLUMNS),
                # + name category from a local LLM (python -m trends categorize); needs --categories
                "cross_name_cat": CROSS_PLATFORM + NAME + CATEGORY_COLUMNS}


@dataclass(frozen=True)
class TrainParams:
    feature_set: str = "cross_name"
    block_weeks: int = 4          # test block length
    min_train_weeks: int = 8      # first block starts once this many weeks of training candidates exist
    embargo_weeks: int | None = None   # default: label_skip + label_span from the data card (12)
    lr_c: float = 0.3
    gb_max_depth: int = 3
    gb_learning_rate: float = 0.05
    gb_max_iter: int = 200
    bootstrap: int = 1000
    min_auc: float = 0.55
    max_p_value: float = 0.05
    min_null_gap_sd: float = 2.0  # with several null runs
    max_null_auc: float = 0.60    # with a single null run
    seed: int = 0


def _logreg(p: TrainParams):
    return make_pipeline(StandardScaler(), LogisticRegression(C=p.lr_c, class_weight="balanced", max_iter=5000))


def _gbdt(p: TrainParams):
    return HistGradientBoostingClassifier(max_depth=p.gb_max_depth, learning_rate=p.gb_learning_rate,
                                          max_iter=p.gb_max_iter, class_weight="balanced", random_state=p.seed)


MODELS: dict[str, Callable[[TrainParams], Any]] = {"logistic_regression": _logreg, "gradient_boosting": _gbdt}
COMPARISON = "logistic_regression_all_features"   # reported, never chosen


def baseline_scores(test: pd.DataFrame, rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Rules that need no training. 'burst' and 'growth' are what a naive trend radar would rank by."""
    recent, base = test["share_recent_per_mille"].clip(lower=0), test["share_base_per_mille"].clip(lower=0)
    growth = np.log((recent + 0.01) / (base + 0.01))
    return {"random": rng.random(len(test)), "baseline_burst_z": test["z"].to_numpy(),
            "baseline_growth_rate": growth.to_numpy(),
            "baseline_cross_platform": test["n_sources_cross"].to_numpy() + 0.01 * test["log_obs_base"].to_numpy()}


def scorer_names() -> list[str]:
    dummy = pd.DataFrame({c: [0.0] for c in FEATURE_COLUMNS})
    return list(MODELS) + [COMPARISON] + list(baseline_scores(dummy, np.random.default_rng(0)))


# --- evaluation -----------------------------------------------------------------------------------------------

def folds(week_idx: np.ndarray, embargo: int, p: TrainParams) -> list[tuple[int, np.ndarray, np.ndarray]]:
    """(test start week, train mask, test mask) for each rolling block."""
    lo, hi = int(week_idx.min()), int(week_idx.max())
    out, start = [], lo + p.min_train_weeks + embargo
    while start <= hi:
        test = (week_idx >= start) & (week_idx < start + p.block_weeks)
        train = week_idx + embargo <= start
        if test.any() and train.any():
            out.append((start, train, test))
        start += p.block_weeks
    return out


def bootstrap_auc(y: np.ndarray, s: np.ndarray, n: int, seed: int) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n):
        idx = rng.integers(0, len(y), len(y))
        if 0 < y[idx].sum() < len(idx):
            vals.append(roc_auc_score(y[idx], s[idx]))
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))) if vals else (np.nan, np.nan)


def permutation_p(y: np.ndarray, s: np.ndarray, n: int, seed: int, groups: np.ndarray | None = None) -> float:
    """One-sided p-value of the pooled ROC-AUC: how often shuffled labels score at least as high.

    Labels are shuffled within each group (test block), so differences between blocks (each block has its own
    model and base rate) stay as they are and only the ranking inside a block is tested.
    """
    rng = np.random.default_rng(seed)
    observed = roc_auc_score(y, s)
    blocks = [np.flatnonzero(groups == g) for g in np.unique(groups)] if groups is not None else [np.arange(len(y))]
    hits = 0
    for _ in range(n):
        perm = y.copy()
        for idx in blocks:
            perm[idx] = rng.permutation(y[idx])
        hits += roc_auc_score(perm, s) >= observed
    return float((hits + 1) / (n + 1))


def precision_at_k(frame: pd.DataFrame, score: str, k: int) -> float:
    """Share of lasting names among each week's top k, averaged over weeks with at least k candidates."""
    vals = [g.nlargest(k, score)["y"].mean() for _, g in frame.groupby("week_idx") if len(g) >= k]
    return float(np.mean(vals)) if vals else float("nan")


def summarize(frame: pd.DataFrame, names: list[str], p: TrainParams, full: bool = True) -> dict[str, dict]:
    y = frame["y"].to_numpy()
    out = {}
    for name in names:
        s = frame[name].to_numpy()
        row = {"roc_auc": float(roc_auc_score(y, s)), "pr_auc": float(average_precision_score(y, s))}
        if full:
            lo, hi = bootstrap_auc(y, s, p.bootstrap, p.seed)
            groups = frame["test_block"].to_numpy() if "test_block" in frame else None
            row.update({"roc_auc_ci95": [lo, hi], "roc_auc_p_value": permutation_p(y, s, p.bootstrap, p.seed, groups),
                        "roc_auc_mean_over_blocks": float(np.nanmean([
                            roc_auc_score(g["y"], g[name]) if g["y"].nunique() == 2 else np.nan
                            for _, g in frame.groupby("test_block")])) if groups is not None else None,
                        "precision_at_5": precision_at_k(frame, name, 5),
                        "precision_at_10": precision_at_k(frame, name, 10)})
        out[name] = row
    return out


def _labeled(cands: pd.DataFrame) -> pd.DataFrame:
    lab = cands[cands["labelable"]].copy()
    lab["y"] = lab["y"].astype(int)
    return lab


def evaluate(cands: pd.DataFrame, embargo: int, p: TrainParams) -> tuple[pd.DataFrame, list[dict]]:
    """Out-of-fold scores of every scorer for the labeled candidates in the test blocks."""
    lab = _labeled(cands)
    cols = FEATURE_SETS[p.feature_set]
    rng = np.random.default_rng(p.seed)
    parts, fold_info = [], []
    for start, train_mask, test_mask in folds(lab["week_idx"].to_numpy(), embargo, p):
        train, test = lab[train_mask], lab[test_mask].copy()
        test["test_block"] = start
        info = {"test_start_week": start, "train_rows": int(len(train)), "train_positives": int(train["y"].sum()),
                "test_rows": int(len(test)), "test_positives": int(test["y"].sum())}
        for name, scores in baseline_scores(test, rng).items():
            test[name] = scores
        trainable = train["y"].nunique() == 2
        for name, make in MODELS.items():
            test[name] = make(p).fit(train[cols], train["y"]).predict_proba(test[cols])[:, 1] if trainable else 0.5
        test[COMPARISON] = (_logreg(p).fit(train[FEATURE_COLUMNS], train["y"]).predict_proba(
            test[FEATURE_COLUMNS])[:, 1] if trainable else 0.5)
        for name in MODELS:
            info[f"{name}_roc_auc"] = (float(roc_auc_score(test["y"], test[name]))
                                       if test["y"].nunique() == 2 else None)
        fold_info.append(info)
        parts.append(test)
    return (pd.concat(parts) if parts else lab.iloc[:0]), fold_info


def read_candidates(folder: str | Path, categories: pd.DataFrame | None = None) -> pd.DataFrame:
    cands = pd.read_parquet(Path(folder) / "candidates.parquet")
    return add_features(cands, categories) if categories is not None else cands


def null_summary(null_dirs: list[str], embargo: int, p: TrainParams,
                 categories: pd.DataFrame | None = None) -> dict | None:
    """ROC-AUC of every scorer on each null version, with mean and standard deviation."""
    runs = []
    for folder in null_dirs:
        oof, _ = evaluate(read_candidates(folder, categories), embargo, p)
        if len(oof) and oof["y"].nunique() == 2:
            runs.append({n: v["roc_auc"] for n, v in summarize(oof, scorer_names(), p, full=False).items()})
    if not runs:
        return None
    return {name: {"roc_auc_mean": float(np.mean([r[name] for r in runs])),
                   "roc_auc_sd": float(np.std([r[name] for r in runs], ddof=1)) if len(runs) > 1 else None,
                   "roc_auc_runs": [r[name] for r in runs]} for name in runs[0]}


def gate_check(real: dict, null: dict | None, best: str, p: TrainParams) -> dict:
    auc, p_value = real[best]["roc_auc"], real[best]["roc_auc_p_value"]
    threshold = p.max_p_value / len(MODELS)
    gate = {"model": best, "feature_set": p.feature_set, "roc_auc": auc, "p_value": p_value,
            "p_value_threshold": threshold, "min_auc": p.min_auc}
    null_ok = True
    if null:
        n = null[best]
        gate.update({"null_runs": len(n["roc_auc_runs"]), "null_roc_auc_mean": n["roc_auc_mean"],
                     "null_roc_auc_sd": n["roc_auc_sd"]})
        if n["roc_auc_sd"] is not None:
            gate["gap_in_null_sd"] = (auc - n["roc_auc_mean"]) / n["roc_auc_sd"] if n["roc_auc_sd"] > 0 else None
            gate["min_null_gap_sd"] = p.min_null_gap_sd
            null_ok = auc >= n["roc_auc_mean"] + p.min_null_gap_sd * n["roc_auc_sd"]
        else:
            gate["max_null_auc"] = p.max_null_auc
            null_ok = n["roc_auc_mean"] <= p.max_null_auc
    baselines = [k for k in real if k.startswith("baseline_")]
    gate["best_baseline"] = max(baselines, key=lambda k: real[k]["roc_auc"])
    gate["beats_best_baseline"] = auc > real[gate["best_baseline"]]["roc_auc"]
    gate["passed"] = bool(auc >= p.min_auc and p_value < threshold and null_ok)
    return gate


# --- tracking -------------------------------------------------------------------------------------------------

class TrackingUnavailable(RuntimeError):
    """Tracking was asked for (no --no-track) but cannot work at all: the wandb package is not installed."""


class Tracker:
    """Weights & Biases run for one training: no-op when disabled (--no-track); offline mode when no API key is set
    (local runs, synced later with `wandb sync`); raises TrackingUnavailable when tracking is on but wandb is missing,
    so a model is never trained and published without its experiment record. On Vertex AI the key comes from
    Secret Manager (cloud.load_wandb_key), so cloud runs log online."""

    def __init__(self, enabled: bool, project: str, config: dict, tags: list[str], log=print):
        self.run = None
        if not enabled:
            return
        try:
            import wandb
        except ImportError as exc:
            raise TrackingUnavailable(
                "W&B tracking is on but the wandb package is not installed. Install it with "
                "`uv sync --extra track` (the trends image already has it), or pass --no-track to train without tracking."
            ) from exc
        mode = os.environ.get("WANDB_MODE") or ("online" if os.environ.get("WANDB_API_KEY") else "offline")
        self.wandb = wandb
        self.run = wandb.init(project=project, entity=os.environ.get("WANDB_ENTITY") or None, config=config,
                              tags=tags, job_type="train", mode=mode, dir=os.environ.get("WANDB_DIR"))

    def log(self, data: dict) -> None:
        if self.run:
            self.run.log(data)

    def summary(self, data: dict) -> None:
        if self.run:
            self.run.summary.update(data)

    def table(self, key: str, frame: pd.DataFrame) -> None:
        if self.run:
            self.run.log({key: self.wandb.Table(dataframe=frame)})

    def artifact(self, name: str, kind: str, folder: Path, metadata: dict) -> None:
        if self.run:
            art = self.wandb.Artifact(name, type=kind, metadata=metadata)
            art.add_dir(str(folder))
            self.run.log_artifact(art)

    def finish(self) -> str | None:
        if not self.run:
            return None
        url = getattr(self.run, "url", None)
        self.run.finish()
        return url


def _flat(prefix: str, metrics: dict[str, dict]) -> dict[str, float]:
    out = {}
    for model, vals in metrics.items():
        for k, v in vals.items():
            if isinstance(v, list) and len(v) == 2 and k.endswith("ci95"):
                out[f"{prefix}/{model}/{k}_low"], out[f"{prefix}/{model}/{k}_high"] = v
            elif not isinstance(v, list) and v is not None:
                out[f"{prefix}/{model}/{k}"] = v
    return out


# --- main -----------------------------------------------------------------------------------------------------

def run(features_dir: str, out: str, null_dirs: list[str] | str | None = None, p: TrainParams = TrainParams(),
        track: bool = True, project: str = "vantagex-trends", log=print, categories: str | None = None) -> dict:
    started = time.time()
    if isinstance(null_dirs, str):
        null_dirs = [null_dirs]
    null_dirs = list(null_dirs or [])
    fdir = Path(features_dir)
    card = json.loads((fdir / "data_card.json").read_text())
    label = card["params"]
    embargo = p.embargo_weeks if p.embargo_weeks is not None else label["label_skip"] + label["label_span"]
    cols = FEATURE_SETS[p.feature_set]
    cat_table, cat_card = None, None
    if categories:
        cat_table = pd.read_parquet(Path(categories) / "categories.parquet")
        card_path = Path(categories) / "category_card.json"
        cat_card = json.loads(card_path.read_text()) if card_path.exists() else {}
    elif set(CATEGORY_COLUMNS) & set(cols):
        raise ValueError(f"feature set '{p.feature_set}' needs --categories (python -m trends categorize)")
    cands = read_candidates(fdir, cat_table)
    names = scorer_names()
    config = {"model_version": MODEL_VERSION, "data_version": card["data_version"],
              "features_version": card["features_version"],
              "cleaning": card["cleaning"].get("applied_here") or "pre-cleaned", "git_commit": git_commit(),
              "train": asdict(p), "embargo_weeks": embargo, "features": cols, "null_runs": len(null_dirs),
              "label": card["label"], "feature_params": label,
              "categories": {k: cat_card.get(k) for k in ("category_version", "model", "max_context")}
              if cat_card is not None else None}
    tracker = Tracker(track, project, config, tags=[card["data_version"], MODEL_VERSION, p.feature_set], log=log)

    log(f"evaluating on {card['data_version']}: {int(cands['labelable'].sum())} labeled candidates, "
        f"features '{p.feature_set}' ({len(cols)}), embargo {embargo} weeks, {len(null_dirs)} null runs")
    oof, fold_info = evaluate(cands, embargo, p)
    real = summarize(oof, names, p)
    for info in fold_info:
        tracker.log({f"fold/{k}": v for k, v in info.items()})
    null = null_summary(null_dirs, embargo, p, cat_table) if null_dirs else None
    best = max(MODELS, key=lambda m: real[m]["roc_auc"])
    gate = gate_check(real, null, best, p)

    lab = _labeled(cands)
    final = MODELS[best](p).fit(lab[cols], lab["y"])
    target = Path(out)
    target.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": final, "features": cols, "feature_set": p.feature_set, "model_version": MODEL_VERSION,
                 "kind": best, "data_version": card["data_version"], "features_version": card["features_version"],
                 "gate": gate, "categories": config["categories"], "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
                target / "model.joblib")
    weights_model = final if best == "logistic_regression" else _logreg(p).fit(lab[cols], lab["y"])
    weights = pd.DataFrame({"feature": cols, "weight": weights_model[-1].coef_[0]}).sort_values(
        "weight", key=abs, ascending=False)
    weights.to_csv(target / "feature_weights_logreg.csv", index=False)
    keep = ["source", "name", "display", "week", "week_idx", "y", "z", "n_sources_cross"] + names
    oof[keep].to_csv(target / "oof_predictions.csv", index=False)

    metrics = {"model_version": MODEL_VERSION, "code_version": __version__, "data_version": card["data_version"],
               "features_version": card["features_version"], "feature_set": p.feature_set, "features": cols,
               "categories": config["categories"],
               "git_commit": config["git_commit"],
               "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "evaluation": {"scheme": "rolling origin", "embargo_weeks": embargo, "folds": fold_info,
                              "test_rows": int(len(oof)), "test_positives": int(oof["y"].sum()),
                              "base_rate": float(oof["y"].mean()) if len(oof) else None},
               "real": real, "null": null, "gate": gate, "chosen_model": best,
               "final_model": {"rows": int(len(lab)), "positives": int(lab["y"].sum())},
               "train_params": asdict(p), "runtime_seconds": round(time.time() - started, 1)}

    tracker.summary({**_flat("real", real), **(_flat("null", null) if null else {}),
                     **{f"gate/{k}": v for k, v in gate.items() if v is not None},
                     "test_rows": len(oof), "test_base_rate": metrics["evaluation"]["base_rate"]})
    tracker.table("oof_predictions", oof[keep].assign(week=oof["week"].astype(str)))
    tracker.table("feature_weights_logreg", weights)
    tracker.artifact(f"trend-model-{card['data_version']}", "model", target,
                     {"gate": gate, "data_version": card["data_version"], "model_version": MODEL_VERSION})
    metrics["wandb_run"] = tracker.finish()
    (target / "metrics.json").write_text(json.dumps(metrics, indent=2, default=float) + "\n")
    (target / "model_card.md").write_text(model_card(metrics, weights, card))

    log(f"test rows {len(oof)} (base rate {metrics['evaluation']['base_rate']:.3f}) over {len(fold_info)} blocks")
    for n in names:
        nul = f"  null {null[n]['roc_auc_mean']:.3f}±{(null[n]['roc_auc_sd'] or 0):.3f}" if null else ""
        log(f"  {n:34s} ROC-AUC {real[n]['roc_auc']:.3f} [{real[n]['roc_auc_ci95'][0]:.2f}-"
            f"{real[n]['roc_auc_ci95'][1]:.2f}] p={real[n]['roc_auc_p_value']:.3f}  PR-AUC {real[n]['pr_auc']:.3f}  "
            f"P@5 {real[n]['precision_at_5']:.2f}{nul}")
    log(f"chosen {best}; gate {'PASSED' if gate['passed'] else 'FAILED'}; wrote {target}")
    return metrics


def model_card(m: dict, weights: pd.DataFrame, card: dict) -> str:
    r, g, e, null = m["real"], m["gate"], m["evaluation"], m["null"] or {}

    def null_txt(n: str) -> str:
        if n not in null:
            return "–"
        sd = null[n]["roc_auc_sd"]
        return f"{null[n]['roc_auc_mean']:.3f}" + (f" ± {sd:.3f}" if sd is not None else "")

    rows = "\n".join(
        f"| {n} | {v['roc_auc']:.3f} [{v['roc_auc_ci95'][0]:.2f}–{v['roc_auc_ci95'][1]:.2f}] | "
        f"{v['roc_auc_p_value']:.3f} | {v['pr_auc']:.3f} | {v['precision_at_5']:.2f} | {v['precision_at_10']:.2f} | "
        f"{null_txt(n)} |" for n, v in r.items())
    cats = m.get("categories")
    cat_txt = (f"Name categories (`cat_*`) come from {cats['model']} ({cats['category_version']}), which saw only "
               "items from before each name's first candidate week.\n" if cats else "")
    top = "\n".join(f"| {row.feature} | {row.weight:+.2f} |" for row in weights.head(10).itertuples())
    null_rule = (f"real ≥ null mean + {g.get('min_null_gap_sd')} × null sd over {g.get('null_runs')} null runs "
                 f"(gap {g.get('gap_in_null_sd'):.1f} sd)" if g.get("gap_in_null_sd") is not None
                 else f"null ≤ {g.get('max_null_auc')}")
    return f"""# Trend model card: {m['model_version']} on data version {m['data_version']}

**Task.** A name (o1, GRPO, Qwen3.8 …) has just entered a source's weekly top-20 bursts. Will it keep getting
attention (share in weeks t+4..t+11 at least half its burst share and twice its earlier share), or is it a spike?

**Data.** {card['candidates']['labeled']} labeled candidates from data version {m['data_version']}
(features {m['features_version']}, cleaning {card['cleaning'].get('applied_here') or 'pre-cleaned'}),
weeks {card['weeks']['first']} .. {card['weeks']['last']}. Features use only weeks before t.

**Features.** Set `{m['feature_set']}`: {', '.join(m['features'])}. Burst-size features (z, counts and shares
around the burst) are left out because they predict the label as well on date-shuffled data as on real data.
{cat_txt}
**Evaluation.** Rolling origin, {len(e['folds'])} test blocks of 4 weeks, training labels end at least
{e['embargo_weeks']} weeks before each block. {e['test_rows']} test candidates, {e['test_positives']} lasting
(base rate {e['base_rate']:.3f}). Null = the same pipeline on data with document weeks shuffled.

| Scorer | ROC-AUC [95% CI] | p (permutation) | PR-AUC | Top-5 precision | Top-10 precision | Null ROC-AUC |
|---|---|---|---|---|---|---|
{rows}

**Chosen model:** {m['chosen_model']}, refit on {m['final_model']['rows']} candidates
({m['final_model']['positives']} lasting). Gate: ROC-AUC ≥ {g['min_auc']}, permutation p <
{g['p_value_threshold']} (0.05 / {len(MODELS)} models), {null_rule}: **{'passed' if g['passed'] else 'failed'}**.
Beats the best baseline ({g['best_baseline']}): {g['beats_best_baseline']}.

**Logistic-regression weights** (standardized features, largest first):

| Feature | Weight |
|---|---|
{top}

**Limits.** One year of data and a few hundred test candidates, so the interval is wide. Labels are a proxy
for lasting attention in the collected sample; thresholds are hand-set (see src/trends/README.md). Names are
extracted by rules, so some candidates are generic acronyms. Git commit {m['git_commit']}.
"""
