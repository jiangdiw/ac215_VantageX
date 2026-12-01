"""Write a real trends.json with the trend model's own code, for the cross-component tests.

Runs inside the trend model's environment (src/trends), called by test_cross_component.py:
    cd src/trends && PYTHONPATH=. uv run --group dev python ../../tests/cross_component/make_trends_json.py OUT_DIR

It builds synthetic candidate features (the same generator the trend model's own tests use, so no collected data is
needed), then runs the real `train.run` and `score.run`. The result, OUT_DIR/trends.json, is exactly the file the
weekly pipeline publishes for the trend API to serve.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from tests.test_score import features_with_counts
from tests.test_train import synthetic_candidates, write_features
from trends import score, train


def build(out_dir: Path) -> Path:
    """Train a model on synthetic features and score them; return the path of the trends.json that was written."""
    rng = np.random.default_rng(0)
    features = features_with_counts(out_dir / "features", synthetic_candidates(rng, signal=True))
    null = write_features(out_dir / "null", synthetic_candidates(rng, signal=False))
    model = out_dir / "model"
    train.run(str(features), str(model), str(null), train.TrainParams(bootstrap=100), track=False, log=lambda *_: None)
    target = out_dir / "trends.json"
    score.run(str(features), str(model), str(target), log=lambda *_: None)
    return target


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
