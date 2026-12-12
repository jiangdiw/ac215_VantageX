"""Vertex AI pipeline of the trend model (Kubeflow Pipelines v2), compiled to trends_pipeline.yaml.

    features (real) ─┐
    features null 0 ─┤
    ...              ├─> train (evaluation + gate; fails when the gate fails) ─> score ─> publish
    features null 4 ─┘

Every step runs the trend image (src/trends/Dockerfile). Steps pass gs:// folders (downloaded and uploaded by
trends.cloud; not the /gcs/ mount, which needs bucket-level permissions); the submitter (vertex/submit.py) chooses
one folder per run, so runs never overwrite each
other. `publish` copies the scores to the serving path the trend API reads, only after train and score succeed.
"""
# No `from __future__ import annotations`: KFP reads the parameter annotations as real types.

import shlex

from kfp import compiler, dsl

IMAGE = "us-central1-docker.pkg.dev/vantagex-ac-215/vantagex/trends:latest"
NULL_SEEDS = [0, 1, 2, 3, 4]


def make_components(image: str = IMAGE, train_args: str = ""):
    """The five step definitions, all on `image`. KFP reads the image and command when a component is decorated,
    so they are arguments here: changing the module constant IMAGE afterwards has no effect on the compiled pipeline.
    `train_args` are extra `python -m trends train` options (e.g. "--min-auc 0.6"), fixed at compile time."""
    extra = f" {shlex.join(shlex.split(train_args))}" if train_args else ""

    @dsl.container_component
    def build_features(data: str, out: str):
        """Candidates, features and labels of the real data version."""
        return dsl.ContainerSpec(image=image, command=["python", "-m", "trends", "features"],
                                 args=["--data", data, "--out", out])

    @dsl.container_component
    def build_null_features(data: str, out: str, seed: int):
        """The same with document weeks shuffled (null test)."""
        return dsl.ContainerSpec(image=image, command=["python", "-m", "trends", "features"],
                                 args=["--data", data, "--out", out, "--null-seed", seed])

    @dsl.container_component
    def train_model(features: str, null_root: str, out: str):
        """Rolling-origin evaluation, null test, gate, final model, W&B run. Exit status 3 = gate failed."""
        seeds = " ".join(str(s) for s in NULL_SEEDS)
        return dsl.ContainerSpec(
            image=image, command=["sh", "-c"],
            args=[f'nulls=""; for s in {seeds}; do nulls="$nulls $1$s"; done; '
                  f'exec python -m trends train --features "$0" --null $nulls --out "$2"{extra}', features, null_root, out])

    @dsl.container_component
    def score_names(features: str, model: str, out: str):
        """Scores of recently surfaced names (trends.json); refuses a model that failed its gate."""
        return dsl.ContainerSpec(image=image, command=["python", "-m", "trends", "score"],
                                 args=["--features", features, "--model", model, "--out", out])

    @dsl.container_component
    def publish(src: str, dest: str):
        """Copies trends.json to the path the trend API serves (picked up within its refresh interval)."""
        return dsl.ContainerSpec(image=image, command=["python", "-m", "trends", "copy"], args=["--src", src, "--dest", dest])

    return build_features, build_null_features, train_model, score_names, publish


# Environment of the train step. Vertex AI takes env values only as constants, so they are fixed at compile time
# (vertex/submit.py compiles before every submission).
PROJECT = "vantagex-ac-215"
WANDB_SECRET = f"projects/{PROJECT}/secrets/vantagex-wandb-api-key/versions/latest"


def make_pipeline(wandb_entity: str, wandb_secret: str = WANDB_SECRET, project: str = PROJECT,
                  image: str = IMAGE, train_args: str = ""):
    build_features, build_null_features, train_model, score_names, publish = make_components(image, train_args)

    @dsl.pipeline(name="vantagex-trends",
                  description="Trend model: features (+ null test) -> train with gate -> score -> publish for the API")
    def trends_pipeline(data: str, run_root: str, serving_json: str, publish_scores: bool = True):
        feats = build_features(data=data, out=f"{run_root}/features").set_display_name("features")
        feats.set_cpu_limit("2").set_memory_limit("8G")
        nulls = []
        for seed in NULL_SEEDS:
            t = build_null_features(data=data, out=f"{run_root}/features-null{seed}", seed=seed)
            t.set_display_name(f"features-null{seed}").set_cpu_limit("2").set_memory_limit("8G")
            nulls.append(t)
        model = train_model(features=f"{run_root}/features", null_root=f"{run_root}/features-null",
                            out=f"{run_root}/model").set_display_name("train").after(feats, *nulls)
        model.set_cpu_limit("2").set_memory_limit("8G")
        model.set_env_variable("WANDB_ENTITY", wandb_entity)
        model.set_env_variable("WANDB_API_KEY_SECRET", wandb_secret)
        model.set_env_variable("GOOGLE_CLOUD_PROJECT", project)
        scored = score_names(features=f"{run_root}/features", model=f"{run_root}/model",
                             out=f"{run_root}/trends.json").set_display_name("score").after(model)
        scored.set_cpu_limit("2").set_memory_limit("8G")
        with dsl.If(publish_scores == True):  # noqa: E712 - KFP condition syntax
            publish(src=f"{run_root}/trends.json", dest=serving_json).set_display_name("publish").after(scored)

    return trends_pipeline


def compile_to(path: str, wandb_entity: str, image: str = IMAGE, train_args: str = "") -> str:
    compiler.Compiler().compile(make_pipeline(wandb_entity, image=image, train_args=train_args), path)
    return path


if __name__ == "__main__":
    import os
    import sys
    print(compile_to(sys.argv[1] if len(sys.argv) > 1 else "trends_pipeline.yaml",
                     os.environ.get("WANDB_ENTITY", "xiaoruoqi01-harvard-university")))
