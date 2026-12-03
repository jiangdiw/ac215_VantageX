"""Tests of the Weights & Biases tracker in trends/train.py (Tracker): disabled, wandb missing (an error), and a fake wandb module.

wandb is never imported for real: the tests put None or an in-memory fake into sys.modules["wandb"], so no run is logged.
Run:  cd src/trends && uv run --python 3.12 --group dev pytest -q tests/test_tracking.py
"""
from __future__ import annotations

import sys
import types

import numpy as np
import pandas as pd
import pytest

from trends import train
from trends.train import Tracker, TrackingUnavailable

from .test_train import synthetic_candidates, write_features


class FakeRun:
    """Fake wandb run that records logged data, summary updates, artifacts and whether it was finished."""

    def __init__(self):
        """Start with nothing logged, an empty summary and the run not finished."""
        self.logged, self.summary, self.artifacts, self.finished = [], {}, [], False
        self.url = "https://wandb.ai/team/proj/runs/abc"

    def log(self, data):
        """Record one log call."""
        self.logged.append(data)

    def log_artifact(self, art):
        """Record one logged artifact."""
        self.artifacts.append(art)

    def finish(self):
        """Mark the run as finished."""
        self.finished = True


class FakeArtifact:
    """Fake wandb.Artifact that records its name, type, metadata and added folders."""

    def __init__(self, name, type, metadata):
        """Remember the constructor arguments; no folders added yet."""
        self.name, self.type, self.metadata, self.dirs = name, type, metadata, []

    def add_dir(self, path):
        """Record a folder added to the artifact."""
        self.dirs.append(path)


class FakeTable:
    """Fake wandb.Table that keeps the DataFrame it was built from."""

    def __init__(self, dataframe):
        """Remember the DataFrame."""
        self.dataframe = dataframe


@pytest.fixture()
def fake_wandb(monkeypatch):
    """Fixture: installs a fake wandb module whose init() records its kwargs and returns a FakeRun; clears W&B env vars."""
    for var in ("WANDB_API_KEY", "WANDB_MODE", "WANDB_ENTITY", "WANDB_DIR"):
        monkeypatch.delenv(var, raising=False)
    module = types.ModuleType("wandb")
    module.init_kwargs = []

    def init(**kwargs):
        """Record the init kwargs and return a new FakeRun."""
        module.init_kwargs.append(kwargs)
        return FakeRun()

    module.init, module.Artifact, module.Table = init, FakeArtifact, FakeTable
    monkeypatch.setitem(sys.modules, "wandb", module)
    return module


def test_disabled_tracker_is_a_no_op(monkeypatch):
    """Unit test: a disabled Tracker never imports wandb, ignores every call and finish() returns None.

    Why: local and CI training runs must not need wandb or network access.
    """
    monkeypatch.setitem(sys.modules, "wandb", None)                 # any import attempt would fail
    t = Tracker(False, "proj", {}, [])
    t.log({"a": 1})
    t.summary({"a": 1})
    t.table("k", pd.DataFrame({"x": [1]}))
    t.artifact("n", "model", ".", {})
    assert t.run is None and t.finish() is None


def test_missing_wandb_raises_with_install_hint(monkeypatch):
    """Unit test: an enabled Tracker without wandb installed raises TrackingUnavailable naming both fixes.

    Why: tracking is on unless --no-track is passed, so a missing wandb means a broken environment; silently skipping
    would let a model be trained and published with no experiment record.
    """
    monkeypatch.setitem(sys.modules, "wandb", None)                 # makes `import wandb` raise ImportError
    with pytest.raises(TrackingUnavailable) as err:
        Tracker(True, "proj", {}, [])
    assert "uv sync --extra track" in str(err.value) and "--no-track" in str(err.value)


def test_training_stops_before_writing_a_model_when_tracking_is_unavailable(monkeypatch, tmp_path):
    """Isolation test: train.run with tracking on and no wandb fails before it trains, and writes no model files.

    Why: the error must come first, not after a model has been saved, so no untracked model can reach scoring.
    """
    monkeypatch.setitem(sys.modules, "wandb", None)
    rng = np.random.default_rng(0)
    feats = write_features(tmp_path / "features", synthetic_candidates(rng, signal=True))
    with pytest.raises(TrackingUnavailable):
        train.run(str(feats), str(tmp_path / "model"), None, train.TrainParams(bootstrap=50), track=True, log=lambda *_: None)
    assert not (tmp_path / "model").exists()


def test_no_track_trains_without_wandb(monkeypatch, tmp_path):
    """Isolation test: with tracking off (--no-track), train.run works without wandb installed and writes the model.

    Why: --no-track is the explicit way to train without W&B (CI, quick local runs); it must never need the package.
    """
    monkeypatch.setitem(sys.modules, "wandb", None)
    rng = np.random.default_rng(0)
    feats = write_features(tmp_path / "features", synthetic_candidates(rng, signal=True))
    metrics = train.run(str(feats), str(tmp_path / "model"), None, train.TrainParams(bootstrap=50), track=False,
                        log=lambda *_: None)
    assert (tmp_path / "model" / "model.joblib").exists()
    assert metrics["wandb_run"] is None


def test_init_uses_offline_mode_without_api_key(fake_wandb):
    """Isolation test: Tracker calls wandb.init with project, config, tags and job_type "train", in offline mode when no API key is set.

    Why: runs without credentials must still record metrics locally instead of failing or prompting for a login.
    """
    Tracker(True, "proj", {"lr": 0.1}, ["t1"])
    kwargs = fake_wandb.init_kwargs[0]
    assert kwargs["project"] == "proj" and kwargs["config"] == {"lr": 0.1} and kwargs["tags"] == ["t1"]
    assert kwargs["job_type"] == "train" and kwargs["mode"] == "offline"
    assert kwargs["entity"] is None and kwargs["dir"] is None


def test_init_mode_follows_api_key_and_wandb_mode(fake_wandb, monkeypatch):
    """Isolation test: Tracker uses online mode when WANDB_API_KEY is set, and WANDB_MODE overrides both defaults.

    Why: Vertex AI jobs with a key must sync to W&B, while WANDB_MODE lets a user force disabled or offline runs.
    """
    monkeypatch.setenv("WANDB_API_KEY", "dummy")
    monkeypatch.setenv("WANDB_ENTITY", "team")
    Tracker(True, "proj", {}, [])
    assert fake_wandb.init_kwargs[-1]["mode"] == "online" and fake_wandb.init_kwargs[-1]["entity"] == "team"
    monkeypatch.setenv("WANDB_MODE", "disabled")
    Tracker(True, "proj", {}, [])
    assert fake_wandb.init_kwargs[-1]["mode"] == "disabled"


def test_calls_reach_the_run_and_finish_returns_url(fake_wandb, tmp_path):
    """Isolation test: log, summary, table and artifact are forwarded to the wandb run, and finish() ends it and returns its URL.

    Why: the training report links to the W&B run, and the model artifact must carry its folder and metadata.
    """
    t = Tracker(True, "proj", {}, [])
    frame = pd.DataFrame({"x": [1, 2]})
    t.log({"auc": 0.7})
    t.summary({"best": "logreg"})
    t.table("folds", frame)
    t.artifact("trend-model", "model", tmp_path, {"auc": 0.7})
    run = t.run
    assert run.logged[0] == {"auc": 0.7}
    assert run.logged[1]["folds"].dataframe is frame
    assert run.summary == {"best": "logreg"}
    art = run.artifacts[0]
    assert (art.name, art.type, art.metadata, art.dirs) == ("trend-model", "model", {"auc": 0.7}, [str(tmp_path)])
    assert t.finish() == "https://wandb.ai/team/proj/runs/abc" and run.finished
