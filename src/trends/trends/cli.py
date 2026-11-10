"""Command line.

python -m trends features --data <version folder or gs://...> --out <folder> [--null-seed N]
python -m trends train --features <features folder> --null <null folder> [<null folder> ...] --out <model folder>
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
    tr = sub.add_parser("train", help="evaluate baselines and models, refit the chosen model, log to W&B")
    tr.add_argument("--features", required=True, help="output folder of `features`")
    tr.add_argument("--null", nargs="*", default=[], help="output folders of `features --null-seed N` (null test)")
    tr.add_argument("--out", required=True, help="model folder, e.g. outputs/trends/20261102/model")
    tr.add_argument("--no-track", action="store_true", help="do not log to Weights & Biases")
    tr.add_argument("--project", default="vantagex-trends", help="W&B project")
    from .train import TrainParams
    for f in fields(TrainParams):
        default = f.default
        kind = str if isinstance(default, str) else float if isinstance(default, float) else int
        tr.add_argument(f"--{f.name.replace('_', '-')}", type=kind, default=None)
    args = parser.parse_args(argv)

    if args.command == "features":
        overrides = {f.name: getattr(args, f.name) for f in fields(Params)
                     if hasattr(args, f.name) and getattr(args, f.name) is not None}
        build.run(args.data, args.out, Params(**overrides), cache_dir=args.cache_dir)
    elif args.command == "train":
        from . import train
        overrides = {f.name: getattr(args, f.name) for f in fields(train.TrainParams)
                     if getattr(args, f.name, None) is not None}
        metrics = train.run(args.features, args.out, args.null, train.TrainParams(**overrides),
                            track=not args.no_track, project=args.project)
        return 0 if metrics["gate"]["passed"] else 3
    return 0
