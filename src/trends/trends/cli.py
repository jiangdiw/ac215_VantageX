"""Command line.

python -m trends features --data <version folder or gs://...> --out <folder> [--null-seed N]
python -m trends categorize --data <version> --features <features folder> [<null folders> ...] --out <folder>
python -m trends train --features <features folder> --null <null folder> [<null folder> ...] --out <model folder>
    [--categories <categorize folder>]
python -m trends score --features <features folder> --model <model folder> --out <trends.json>
python -m trends fetch --data gs://.../frozen/<v> --to <folder>       (download a data version once)
python -m trends copy --src <file or folder> --dest <file or folder>   (local or gs://)

Folders and files of features / train / score may be gs:// URIs (downloaded / uploaded by trends.cloud).
"""
from __future__ import annotations

import argparse
from dataclasses import fields

from . import build
from .config import Params


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m trends", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    feat = sub.add_parser("features", help="build candidates, features and labels from one data version")
    feat.add_argument("--data", required=True, help="data version folder, e.g. data/trends/20261102, or gs://.../frozen/<v>")
    feat.add_argument("--out", required=True, help="output folder, e.g. outputs/trends/20261102/features")
    feat.add_argument("--null-seed", type=int, default=None,
                      help="null test: shuffle document weeks within each source with this seed")
    feat.add_argument("--cache-dir", default=None, help="where gs:// versions are downloaded")
    for f in fields(Params):     # every numeric setting can be overridden, e.g. --top-k 50
        if f.name in ("null_seed", "candidate_sources", "sources"):
            continue
        feat.add_argument(f"--{f.name.replace('_', '-')}", type=type(f.default), default=None)
    cat = sub.add_parser("categorize", help="name categories from a small local LLM (cached per name)")
    cat.add_argument("--data", required=True, help="data version the features were built from")
    cat.add_argument("--features", nargs="+", required=True,
                     help="features folders whose candidate names get a category; the first is the real data")
    cat.add_argument("--out", required=True, help="output folder, e.g. outputs/trends/20261102/categories")
    cat.add_argument("--model", default=None, help="Hugging Face model id (default Qwen/Qwen3-4B-Instruct-2507)")
    cat.add_argument("--max-context", type=int, default=5, help="earliest items shown to the LLM per name")
    cat.add_argument("--cache-dir", default=None, help="where gs:// versions are downloaded")
    tr = sub.add_parser("train", help="evaluate baselines and models, refit the chosen model, log to W&B")
    tr.add_argument("--features", required=True, help="output folder of `features`")
    tr.add_argument("--null", nargs="*", default=[], help="output folders of `features --null-seed N` (null test)")
    tr.add_argument("--out", required=True, help="model folder, e.g. outputs/trends/20261102/model")
    tr.add_argument("--no-track", action="store_true", help="do not log to Weights & Biases")
    tr.add_argument("--project", default="vantagex-trends", help="W&B project")
    tr.add_argument("--categories", default=None, help="output folder of `categorize` (feature set cross_name_cat)")
    from .train import TrainParams
    for f in fields(TrainParams):
        default = f.default
        kind = str if isinstance(default, str) else float if isinstance(default, float) else int
        tr.add_argument(f"--{f.name.replace('_', '-')}", type=kind, default=None)
    sc = sub.add_parser("score", help="score recently surfaced names with a saved model; write trends.json")
    sc.add_argument("--features", required=True, help="output folder of `features` (real data)")
    sc.add_argument("--model", required=True, help="output folder of `train`")
    sc.add_argument("--out", required=True, help="trends.json path, e.g. outputs/trends/20261102/trends.json")
    sc.add_argument("--series-weeks", type=int, default=16, help="weeks of counts per name in the file")
    sc.add_argument("--allow-failed-gate", action="store_true", help="publish scores of a model that failed its gate")
    fe = sub.add_parser("fetch", help="download a gs:// data version to a local folder")
    fe.add_argument("--data", required=True)
    fe.add_argument("--to", required=True)
    cp = sub.add_parser("copy", help="copy a file or folder (local or gs://)")
    cp.add_argument("--src", required=True)
    cp.add_argument("--dest", required=True)
    args = parser.parse_args(argv)
    from . import cloud

    if args.command == "features":
        overrides = {f.name: getattr(args, f.name) for f in fields(Params)
                     if hasattr(args, f.name) and getattr(args, f.name) is not None}
        with cloud.output_dir(args.out) as out:
            build.run(args.data, out, Params(**overrides), cache_dir=args.cache_dir)
    elif args.command == "categorize":
        from . import categorize
        categorize.run(args.data, args.features, args.out, model_id=args.model or categorize.DEFAULT_MODEL,
                       max_context=args.max_context, cache_dir=args.cache_dir)
    elif args.command == "score":
        from . import score
        try:
            with cloud.input_dir(args.features) as feats, cloud.input_dir(args.model) as model, \
                    cloud.output_file(args.out) as out:
                score.run(feats, model, out, series_weeks=args.series_weeks,
                          allow_failed_gate=args.allow_failed_gate)
        except score.ScoreError as exc:
            print(f"score: {exc}")
            return 4
    elif args.command == "train":
        from contextlib import ExitStack

        from . import train
        cloud.load_wandb_key()
        overrides = {f.name: getattr(args, f.name) for f in fields(train.TrainParams)
                     if getattr(args, f.name, None) is not None}
        with ExitStack() as stack:
            feats = stack.enter_context(cloud.input_dir(args.features))
            nulls = [stack.enter_context(cloud.input_dir(d)) for d in args.null]
            cats = stack.enter_context(cloud.input_dir(args.categories)) if args.categories else None
            out = stack.enter_context(cloud.output_dir(args.out))
            metrics = train.run(feats, out, nulls, train.TrainParams(**overrides),
                                track=not args.no_track, project=args.project, categories=cats)
        return 0 if metrics["gate"]["passed"] else 3
    elif args.command == "fetch":
        from .load import resolve_version
        print(resolve_version(args.data, args.to))
    elif args.command == "copy":
        cloud.copy(args.src, args.dest)
    return 0
