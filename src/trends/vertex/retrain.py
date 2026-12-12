"""Retrain the trend model when a new frozen data version exists (Cloud Run Job `trends-retrain`).

    python vertex/retrain.py [--dry-run]                 newest frozen version, if it was not submitted before
    python vertex/retrain.py --snapshot 20261206 --force  submit that version again
    locally: make trends-retrain ARGS=--dry-run

What it does, in order:
  1. lists gs://vantagex-ac215-data/trends/frozen/ and keeps the versions that are complete (the collector writes
     `<snapshot>/manifest.json` last) and named by date (YYYYMMDD); the newest one is the candidate;
  2. looks for the marker gs://vantagex-ac215-data/trends/retrain/<snapshot>.json; if it exists, the version was
     already submitted and nothing happens;
  3. otherwise creates the marker (only if it does not exist, so two runs at the same time submit once), submits
     the pipeline of vertex/submit.py for that version, and writes the pipeline job's name into the marker.
     If the submission fails, the marker is removed, so the next run tries again.

The pipeline itself decides what goes live: `publish` runs only after `train` (gate) and `score` succeed. A version
whose model fails the gate keeps its marker and is not submitted again (same data, same result); the served file
stays as it was. To run a version again, pass --force or delete its marker.
"""
import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import submit  # noqa: E402  (same folder; not a package)

FROZEN_PREFIX = "trends/frozen/"
MARKER_PREFIX = "trends/retrain/"
_MANIFEST = re.compile(re.escape(FROZEN_PREFIX) + r"([^/]+)/manifest\.json")
_MARKER = re.compile(re.escape(MARKER_PREFIX) + r"([^/]+)\.json")
_DATED = re.compile(r"\d{8}")


def frozen_versions(object_names) -> list[str]:
    """Complete frozen versions among the object names under trends/frozen/, sorted. A version is complete when
    its manifest.json exists: the collector writes it after every source file."""
    return sorted({m.group(1) for m in map(_MANIFEST.fullmatch, object_names) if m})


def submitted_versions(object_names) -> set[str]:
    """Versions that have a marker among the object names under trends/retrain/."""
    return {m.group(1) for m in map(_MARKER.fullmatch, object_names) if m}


@dataclass(frozen=True)
class Decision:
    action: str              # "submit", "skip" (already submitted) or "none" (nothing to train on)
    snapshot: str | None
    reason: str


def decide(frozen_names, marker_names, snapshot: str | None = None, force: bool = False) -> Decision:
    """Which version to submit, from the two listings only (no cloud calls).

    Without `snapshot` the candidate is the newest complete version named YYYYMMDD; older versions without a
    marker are not caught up. `force` submits a version that already has a marker."""
    versions = frozen_versions(frozen_names)
    if snapshot:
        if snapshot not in versions:
            return Decision("none", snapshot, f"version {snapshot} has no manifest.json under {FROZEN_PREFIX}")
    else:
        dated = [v for v in versions if _DATED.fullmatch(v)]
        if not dated:
            return Decision("none", None, f"no complete frozen version under {FROZEN_PREFIX}")
        snapshot = dated[-1]
    if snapshot in submitted_versions(marker_names):
        if not force:
            return Decision("skip", snapshot, f"already submitted (marker {MARKER_PREFIX}{snapshot}.json)")
        return Decision("submit", snapshot, "already submitted, but --force was given")
    return Decision("submit", snapshot, "no marker yet")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(store, submit_pipeline, *, tag: str, snapshot: str | None = None, force: bool = False, dry_run: bool = False,
        train_args: str = "", log=print) -> Decision:
    """Decides and, when a version is due, submits it once. `store` lists, creates, writes and deletes objects
    (GcsStore); `submit_pipeline` is submit.pipeline. Both are arguments so tests run without the cloud."""
    frozen = store.names(FROZEN_PREFIX)
    decision = decide(frozen, store.names(MARKER_PREFIX), snapshot, force)
    log(f"retrain: complete frozen versions: {', '.join(frozen_versions(frozen)) or 'none'}")
    log(f"retrain: version {decision.snapshot}: {decision.action} ({decision.reason})")
    if decision.action != "submit":
        return decision
    args = argparse.Namespace(snapshot=decision.snapshot, tag=tag, no_publish=False, dry_run=dry_run,
                              train_args=train_args)
    if dry_run:
        submit_pipeline(args)
        log("retrain: dry run, nothing submitted and no marker written")
        return decision
    marker = f"{MARKER_PREFIX}{decision.snapshot}.json"
    record = {"snapshot": decision.snapshot, "image_tag": tag, "train_args": train_args, "claimed_at": now()}
    claimed = not force and store.create(marker, json.dumps({**record, "state": "submitting"}, indent=2))
    if not force and not claimed:
        log(f"retrain: {marker} was created by another run in the meantime; nothing submitted")
        return Decision("skip", decision.snapshot, "claimed by another run")
    try:
        info = submit_pipeline(args) or {}
    except BaseException:
        if claimed:
            store.delete(marker)
            log(f"retrain: submission failed; removed {marker} so the next run tries again")
        raise
    store.write(marker, json.dumps({**record, "state": "submitted", "submitted_at": now(),
                                    "pipeline_job": info.get("pipeline_job"),
                                    "run_root": (info.get("parameters") or {}).get("run_root")}, indent=2))
    log(f"retrain: submitted {info.get('pipeline_job')}; wrote {marker}")
    return decision


class GcsStore:
    """The four object operations `run` needs, on one bucket."""

    def __init__(self, bucket: str, client=None):
        if client is None:
            from google.cloud import storage  # the gcs extra
            client = storage.Client()
        self.client, self.bucket = client, client.bucket(bucket)

    def names(self, prefix: str) -> list[str]:
        return [b.name for b in self.client.list_blobs(self.bucket.name, prefix=prefix)]

    def create(self, name: str, text: str) -> bool:
        """Writes the object only if it does not exist yet; False when it does."""
        from google.api_core.exceptions import PreconditionFailed
        try:
            self.bucket.blob(name).upload_from_string(text, content_type="application/json", if_generation_match=0)
        except PreconditionFailed:
            return False
        return True

    def write(self, name: str, text: str) -> None:
        self.bucket.blob(name).upload_from_string(text, content_type="application/json")

    def delete(self, name: str) -> None:
        self.bucket.blob(name).delete()


def default_tag() -> str:
    """The image the steps run: the commit this image was built from (GIT_COMMIT, set by the Dockerfile), or the
    current git commit on a laptop."""
    commit = os.environ.get("GIT_COMMIT", "")
    return commit if commit and commit != "unknown" else submit.git_tag()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--snapshot", help="frozen version to train on (default: the newest complete one)")
    parser.add_argument("--force", action="store_true", help="submit even if the version has a marker")
    parser.add_argument("--dry-run", action="store_true", help="decide and print; submit nothing, write nothing")
    parser.add_argument("--tag", default=None, help="trends image tag of the pipeline steps (default: this image's commit)")
    parser.add_argument("--train-args", default="", help='extra `trends train` options, e.g. --train-args="--min-auc 0.6"')
    args = parser.parse_args(argv)
    decision = run(GcsStore(submit.BUCKET), submit.pipeline, tag=args.tag or default_tag(), snapshot=args.snapshot,
                   force=args.force, dry_run=args.dry_run, train_args=args.train_args)
    return 1 if decision.action == "none" else 0


if __name__ == "__main__":
    raise SystemExit(main())
