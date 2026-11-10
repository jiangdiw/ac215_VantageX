"""Command line: python -m trends features --data <version folder or gs://...> --out <folder> [--null-seed N]"""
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
    args = parser.parse_args(argv)

    if args.command == "features":
        overrides = {f.name: getattr(args, f.name) for f in fields(Params)
                     if hasattr(args, f.name) and getattr(args, f.name) is not None}
        build.run(args.data, args.out, Params(**overrides), cache_dir=args.cache_dir)
    return 0
