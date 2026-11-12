import pytest

kfp = pytest.importorskip("kfp")     # in the `pipeline` dependency group: uv run --group pipeline pytest


def test_pipeline_compiles_with_gate_before_score_and_publish(tmp_path):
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
