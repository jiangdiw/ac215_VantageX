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


def test_pipeline_steps_use_the_submitted_image_and_train_options(tmp_path):
    """Unit test: compile_to puts the given image on every step and the extra train options on the train command only.

    Why: steps must run the image tag that was submitted (not :latest), and a stricter gate passed by hand must reach train. Skipped without kfp.
    """
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vertex"))
    import pipeline
    import yaml

    path = pipeline.compile_to(str(tmp_path / "p.yaml"), "entity", image="registry/trends:abc1234", train_args="--min-auc 0.99")
    executors = yaml.safe_load(Path(path).read_text())["deploymentSpec"]["executors"]
    assert {e["container"]["image"] for e in executors.values()} == {"registry/trends:abc1234"}
    with_option = [name for name, e in executors.items() if "--min-auc 0.99" in " ".join(map(str, e["container"]["args"]))]
    assert with_option == ["exec-train-model"]
