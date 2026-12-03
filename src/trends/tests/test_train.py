"""Unit tests for trends.train: the gate, time folds, precision@k, and train.run on synthetic features."""
import json

import joblib
import numpy as np
import pandas as pd
import pytest

from trends import train
from trends.features import FEATURE_COLUMNS


def synthetic_candidates(rng, signal: bool, n_per_week: int = 40) -> pd.DataFrame:
    """A candidates table like `features` writes; with signal=True, cross-platform spread drives the label."""
    rows = []
    for week in range(10, 53):
        for k in range(n_per_week):
            row = {c: float(rng.normal()) for c in FEATURE_COLUMNS}
            row["n_sources_cross"] = int(rng.integers(1, 6))
            logit = 1.5 * (row["n_sources_cross"] - 3) - 1.0 if signal else -1.5
            labelable = week <= 40
            y = int(rng.random() < 1 / (1 + np.exp(-logit)))
            rows.append({"source": "arxiv", "name": f"n{week}-{k}", "display": f"N{week}-{k}",
                         "week": pd.Timestamp("2026-01-12") + pd.Timedelta(weeks=week - 10), "week_idx": week,
                         **row, "labelable": labelable, "y": y if labelable else pd.NA})
    out = pd.DataFrame(rows)
    out["y"] = out["y"].astype("Int8")
    return out


def write_features(folder, cands):
    """Write `cands` as candidates.parquet plus a minimal data_card.json into `folder`, like the features step; returns the folder."""
    folder.mkdir(parents=True)
    cands.to_parquet(folder / "candidates.parquet", index=False)
    card = {"data_version": "test0001", "features_version": "features.v2", "cleaning": {"applied_here": "clean.v1"},
            "params": {"label_skip": 4, "label_span": 8}, "label": {"name": "lasting"},
            "candidates": {"labeled": int(cands["labelable"].sum())},
            "weeks": {"first": "2025-11-03", "last": "2026-10-26"}}
    (folder / "data_card.json").write_text(json.dumps(card))
    return folder


def test_gate_requires_a_gap_over_several_null_runs():
    """Unit test: gate_check fails when the real AUC is only 1 null SD above the null mean and passes when it is 3 SD above.

    Input: real AUC 0.62 against a null mean of 0.58 (1 SD) and of 0.50 (3 SD).
    Why: the gate needs min_null_gap_sd=2 over several null runs so a result that chance could explain does not ship.
    """
    real = {"logistic_regression": {"roc_auc": 0.62, "roc_auc_p_value": 0.001},
            "gradient_boosting": {"roc_auc": 0.60, "roc_auc_p_value": 0.01}, "baseline_x": {"roc_auc": 0.55}}
    close = {"logistic_regression": {"roc_auc_mean": 0.58, "roc_auc_sd": 0.04, "roc_auc_runs": [0.54, 0.58, 0.62]}}
    far = {"logistic_regression": {"roc_auc_mean": 0.50, "roc_auc_sd": 0.04, "roc_auc_runs": [0.46, 0.50, 0.54]}}
    p = train.TrainParams()
    assert not train.gate_check(real, close, "logistic_regression", p)["passed"]
    assert train.gate_check(real, far, "logistic_regression", p)["passed"]


def test_folds_keep_training_labels_out_of_the_test_period():
    """Unit test: train.folds with embargo 12 only trains on weeks with week + 12 <= block start and tests on [start, start + block_weeks).

    Why: labels look ahead in time; without the embargo, training labels would overlap the test period and leak.
    """
    weeks = np.repeat(np.arange(10, 41), 5)
    p = train.TrainParams()
    folds = train.folds(weeks, embargo=12, p=p)
    assert folds, "expected at least one block"
    for start, tr, te in folds:
        assert weeks[tr].max() + 12 <= start              # every training label window ends before the block
        assert weeks[te].min() >= start and weeks[te].max() < start + p.block_weeks


def test_planted_signal_is_found_and_null_is_not(tmp_path):
    """Unit test: train.run finds the planted signal while the null AUC stays near 0.5, so the gate passes and all artifacts are written.

    Checks: logreg AUC > 0.8 and p < 0.01; W&B tracking is off (track=False).
    Why: end-to-end check that training detects real signal and saves model.joblib, metrics.json and the model card for scoring.
    """
    rng = np.random.default_rng(0)
    real = write_features(tmp_path / "real", synthetic_candidates(rng, signal=True))
    null = write_features(tmp_path / "null", synthetic_candidates(rng, signal=False))
    p = train.TrainParams(bootstrap=200)
    m = train.run(str(real), str(tmp_path / "model"), str(null), p, track=False, log=lambda *_: None)
    assert m["real"]["logistic_regression"]["roc_auc"] > 0.8
    assert m["real"]["logistic_regression"]["roc_auc_p_value"] < 0.01
    assert abs(m["null"]["logistic_regression"]["roc_auc_mean"] - 0.5) < 0.1
    assert m["gate"]["passed"]
    saved = joblib.load(tmp_path / "model" / "model.joblib")
    probs = saved["model"].predict_proba(pd.read_parquet(real / "candidates.parquet")[saved["features"]])[:, 1]
    assert probs.shape[0] > 0 and ((probs >= 0) & (probs <= 1)).all()
    for name in ["metrics.json", "model_card.md", "oof_predictions.csv", "feature_weights_logreg.csv"]:
        assert (tmp_path / "model" / name).exists()


def test_gate_fails_without_signal(tmp_path):
    """Unit test: train.run on pure-noise candidates (seed 2, no null runs) reports gate passed=False.

    Why: guards against false positives; a p-value-only gate let 3 of 30 noise tables through, this seed is a typical case.
    """
    # On 30 synthetic noise tables the gate let 3 through (p-value only, no null runs); this seed is a typical one.
    rng = np.random.default_rng(2)
    noise = write_features(tmp_path / "noise", synthetic_candidates(rng, signal=False))
    m = train.run(str(noise), str(tmp_path / "model"), None, train.TrainParams(bootstrap=100), track=False,
                  log=lambda *_: None)
    assert not m["gate"]["passed"]


@pytest.mark.parametrize("k", [5, 10])
def test_precision_at_k_uses_each_weeks_top_names(k):
    """Unit test: precision_at_k on one week whose 5 positives have the top scores returns 5/k for k=5 and k=10.

    Why: checks the per-week top-k metric reported in metrics.json is computed correctly.
    """
    frame = pd.DataFrame({"week_idx": [1] * 12, "y": [1] * 5 + [0] * 7, "s": list(range(12, 0, -1))})
    assert train.precision_at_k(frame, "s", k) == pytest.approx(5 / k)
