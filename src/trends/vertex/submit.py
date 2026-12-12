"""Submit the trend model to Vertex AI: one custom job (features -> train -> score) or the pipeline.

    uv run --group pipeline python vertex/submit.py job --snapshot 20261102
    uv run --group pipeline python vertex/submit.py pipeline --snapshot 20261102 [--no-publish]
    ... --dry-run   prints what would be submitted

Runs as service account vantagex-trends (Cloud Storage trends/ prefix, W&B key secret, Vertex AI). Outputs go to
gs://vantagex-ac215-data/trends/runs/vertex/<snapshot>-<time>/ (job) or .../trends/runs/pipeline/<snapshot>-<time>/
(pipeline); the pipeline also publishes trends.json to trends/serving/latest/ for the trend API.
"""
import argparse
import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PROJECT = "vantagex-ac-215"
REGION = "us-central1"
BUCKET = "vantagex-ac215-data"
SERVICE_ACCOUNT = f"vantagex-trends@{PROJECT}.iam.gserviceaccount.com"
IMAGE = f"{REGION}-docker.pkg.dev/{PROJECT}/vantagex/trends"
# Vertex AI's own files (staging, pipeline run metadata) go to a separate bucket: the pipeline service checks
# bucket-wide read/write on pipeline_root and ignores the trends/ prefix condition vantagex-trends has on the data
# bucket. Objects there are deleted after 30 days. Data, models and scores stay in gs://vantagex-ac215-data/trends/.
VERTEX_BUCKET = "vantagex-ac215-pipelines"
STAGING = f"gs://{VERTEX_BUCKET}/staging"
PIPELINE_ROOT = f"gs://{VERTEX_BUCKET}/pipeline_root"
SERVING_JSON = f"gs://{BUCKET}/trends/serving/latest/trends.json"
WANDB_SECRET = f"projects/{PROJECT}/secrets/vantagex-wandb-api-key/versions/latest"


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def git_tag() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "latest"


def wandb_entity() -> str:
    entity = os.environ.get("WANDB_ENTITY")
    if not entity:
        parents = Path(__file__).resolve().parents     # the repo root's .env; absent inside the image (/app/vertex)
        env = parents[3] / ".env" if len(parents) > 3 else None
        for line in env.read_text().splitlines() if env and env.exists() else []:
            if line.startswith("WANDB_ENTITY="):
                entity = line.split("=", 1)[1].strip()
    if not entity:
        raise SystemExit("set WANDB_ENTITY (in the shell or .env)")
    return entity


def job(args) -> None:
    run = f"{args.snapshot}-{stamp()}"
    out = f"gs://{BUCKET}/trends/runs/vertex/{run}"
    spec = [{
        "machine_spec": {"machine_type": args.machine},
        "replica_count": 1,
        "container_spec": {
            "image_uri": f"{IMAGE}:{args.tag}",
            "command": ["sh", "/app/run_all.sh"],
            "args": [f"gs://{BUCKET}/trends/frozen/{args.snapshot}", out],
            "env": [{"name": "WANDB_ENTITY", "value": wandb_entity()},
                    {"name": "WANDB_API_KEY_SECRET", "value": WANDB_SECRET},
                    {"name": "GOOGLE_CLOUD_PROJECT", "value": PROJECT}],
        },
    }]
    print(json.dumps({"display_name": f"trends-train-{run}", "service_account": SERVICE_ACCOUNT,
                      "worker_pool_specs": spec, "outputs": out}, indent=2))
    if args.dry_run:
        return
    from google.cloud import aiplatform
    aiplatform.init(project=PROJECT, location=REGION, staging_bucket=STAGING)
    custom = aiplatform.CustomJob(display_name=f"trends-train-{run}", worker_pool_specs=spec,
                                  labels={"app": "vantagex", "component": "trends"})
    custom.submit(service_account=SERVICE_ACCOUNT)
    print(f"submitted {custom.resource_name}\n"
          f"console: https://console.cloud.google.com/vertex-ai/training/custom-jobs?project={PROJECT}")


def pipeline(args) -> dict:
    """Compiles and submits the pipeline for args.snapshot; returns what was submitted (vertex/retrain.py records it)."""
    sys_path = str(Path(__file__).resolve().parent)
    import sys
    sys.path.insert(0, sys_path)
    import pipeline as definition

    run = f"{args.snapshot}-{stamp()}"
    params = {"data": f"gs://{BUCKET}/trends/frozen/{args.snapshot}",
              "run_root": f"gs://{BUCKET}/trends/runs/pipeline/{run}",
              "serving_json": SERVING_JSON, "publish_scores": not args.no_publish}
    image, train_args = f"{IMAGE}:{args.tag}", getattr(args, "train_args", "") or ""
    template = Path(tempfile.mkdtemp()) / "trends_pipeline.yaml"
    definition.compile_to(str(template), wandb_entity(), image=image, train_args=train_args)
    info = {"display_name": f"trends-{run}", "pipeline_root": PIPELINE_ROOT, "parameters": params,
            "image": image, "train_args": train_args, "service_account": SERVICE_ACCOUNT}
    print(json.dumps(info, indent=2))
    if args.dry_run:
        return info
    from google.cloud import aiplatform
    aiplatform.init(project=PROJECT, location=REGION, staging_bucket=STAGING)
    pj = aiplatform.PipelineJob(display_name=f"trends-{run}", template_path=str(template),
                                pipeline_root=PIPELINE_ROOT, parameter_values=params, enable_caching=False,
                                labels={"app": "vantagex", "component": "trends"})
    pj.submit(service_account=SERVICE_ACCOUNT)
    print(f"submitted {pj.resource_name}\nconsole: {pj._dashboard_uri()}")
    return {**info, "pipeline_job": pj.resource_name}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("job", "pipeline"):
        p = sub.add_parser(name)
        p.add_argument("--snapshot", required=True, help="frozen data version, e.g. 20261102")
        p.add_argument("--tag", default=git_tag(), help="trends image tag (default: current git commit)")
        p.add_argument("--dry-run", action="store_true")
        if name == "job":
            p.add_argument("--machine", default="e2-standard-8")
        else:
            p.add_argument("--no-publish", action="store_true", help="do not update trends/serving/latest")
            p.add_argument("--train-args", default="", help='extra `trends train` options, e.g. --train-args="--min-auc 0.6"')
    args = parser.parse_args()
    (job if args.command == "job" else pipeline)(args)


if __name__ == "__main__":
    main()
