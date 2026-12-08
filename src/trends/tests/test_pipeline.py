"""Unit test of the Vertex AI pipeline definition, compiled locally with kfp."""
import pytest

kfp = pytest.importorskip("kfp")     # in the `pipeline` dependency group: uv run --group pipeline pytest


def test_pipeline_compiles_with_gate_before_score_and_publish(tmp_path):
    """Unit test: the compiled Vertex AI pipeline orders its steps so that the gate in train runs before scoring.

    Checks: train-model waits for build-features and 5 null builds, and score-names waits for train-model.
    Why: scoring must never run before the gate in train; also checks train gets the W&B env vars. Skipped without kfp.
    """
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vertex"))
    import pipeline
    import yaml

    spec = yaml.safe_load(Path(pipeline.compile_to(str(tmp_path / "p.yaml"), "entity")).read_text())
    tasks = spec["root"]["dag"]["tasks"]
    deps = tasks["train-model"]["dependentTasks"]
    assert "build-features" in deps and sum(d.startswith("build-null-features") for d in deps) == 5
    assert tasks["score-names"]["dependentTasks"] == ["train-model"]
    env = {e["name"] for e in spec["deploymentSpec"]["executors"]["exec-train-model"]["container"]["env"]}
    assert {"WANDB_ENTITY", "WANDB_API_KEY_SECRET"} <= env
