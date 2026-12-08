"""Integration tests: score.run on models trained by the real train.run on synthetic features."""
import json

import joblib
import numpy as np
import pandas as pd
import pytest

from trends import score, train

from .test_train import synthetic_candidates, write_features


def features_with_counts(folder, cands):
    """Like write_features, but also adds null_test/week count to the data card and writes a weekly_counts.parquet for 50 names."""
    write_features(folder, cands)
    card = json.loads((folder / "data_card.json").read_text())
    card.update({"null_test": False, "weeks": {"first": "2025-11-03", "last": "2026-10-26", "n": 52}})
    (folder / "data_card.json").write_text(json.dumps(card))
    names = cands["name"].unique()[:50]
    weekly = pd.DataFrame({"source": "arxiv", "week": pd.Timestamp("2026-10-26"), "name": names, "docs": 3})
    weekly["docs"] = weekly["docs"].astype("int32")
    weekly.to_parquet(folder / "weekly_counts.parquet", index=False)
    return folder


@pytest.fixture()
def trained(tmp_path):
    """Fixture: runs the real train.run on synthetic features and a null set; returns (features folder, model folder, candidates)."""
    rng = np.random.default_rng(0)
    cands = synthetic_candidates(rng, signal=True)
    feats = features_with_counts(tmp_path / "features", cands)
    null = write_features(tmp_path / "null", synthetic_candidates(rng, signal=False))
    train.run(str(feats), str(tmp_path / "model"), str(null), train.TrainParams(bootstrap=100), track=False,
              log=lambda *_: None)
    return feats, tmp_path / "model", cands


def test_scores_only_unlabeled_rows_ranked_with_reasons(trained, tmp_path):
    """Integration test: score.run on a model trained by train.run writes trends.v1 JSON with only unlabeled candidates, ranked with reasons.

    Checks: items are sorted by lasting_score in [0, 1], ranked 1..n, and carry reasons and series.
    Why: protects the JSON contract (as_of_week, 16 integer series weeks, gate info) that the API and frontend read.
    """
    feats, model, cands = trained
    meta = score.run(str(feats), str(model), str(tmp_path / "trends.json"), log=lambda *_: None)
    doc = json.loads((tmp_path / "trends.json").read_text())
    unlabeled = cands[~cands["labelable"]]
    assert len(doc["items"]) == len(unlabeled) == meta["counts"]["items"]
    scores = [it["lasting_score"] for it in doc["items"]]
    assert scores == sorted(scores, reverse=True) and [it["rank"] for it in doc["items"]] == list(range(1, len(scores) + 1))
    assert all(0 <= s <= 1 for s in scores)
    assert all(it["reasons"] and it["reasons"][0]["effect"] in ("raises", "lowers") for it in doc["items"])
    assert doc["meta"]["schema"] == "trends.v1" and doc["meta"]["gate"]["passed"]
    assert doc["meta"]["as_of_week"] == "2026-11-02"
    assert len(doc["meta"]["series_weeks"]) == 16
    for counts in doc["series"].values():                       # counts only, one per series week
        assert all(len(v) == 16 and all(isinstance(x, int) for x in v) for v in counts.values())


def test_strongest_reason_follows_the_planted_signal(trained, tmp_path):
    """Integration test: the top-scored item's first reason is the planted signal, n_sources_cross, with effect 'raises'.

    Why: checks that the explanations shown to users reflect what actually drives the model.
    """
    feats, model, _ = trained
    score.run(str(feats), str(model), str(tmp_path / "trends.json"), log=lambda *_: None)
    doc = json.loads((tmp_path / "trends.json").read_text())
    top, bottom = doc["items"][0], doc["items"][-1]
    assert top["reasons"][0]["feature"] == "n_sources_cross" and top["reasons"][0]["effect"] == "raises"
    assert top["n_sources_last_4_weeks"] > bottom["n_sources_last_4_weeks"]


def test_refuses_a_model_that_failed_its_gate(trained, tmp_path):
    """Integration test: score.run raises ScoreError for a model whose saved gate failed, and runs only when allow_failed_gate=True.

    Why: a model no better than the null test must not publish scores by accident.
    """
    feats, model, _ = trained
    saved = joblib.load(model / "model.joblib")
    saved["gate"] = {**saved["gate"], "passed": False}
    joblib.dump(saved, model / "model.joblib")
    with pytest.raises(score.ScoreError, match="gate"):
        score.run(str(feats), str(model), str(tmp_path / "t.json"), log=lambda *_: None)
    score.run(str(feats), str(model), str(tmp_path / "t.json"), allow_failed_gate=True, log=lambda *_: None)


def test_refuses_features_of_another_version(trained, tmp_path):
    """Integration test: score.run raises ScoreError when the data card's features_version differs from the one the model was trained on.

    Why: feature definitions that changed since training would silently give wrong scores.
    """
    feats, model, _ = trained
    card = json.loads((feats / "data_card.json").read_text())
    card["features_version"] = "features.v999"
    (feats / "data_card.json").write_text(json.dumps(card))
    with pytest.raises(score.ScoreError, match="features"):
        score.run(str(feats), str(model), str(tmp_path / "t.json"), log=lambda *_: None)
