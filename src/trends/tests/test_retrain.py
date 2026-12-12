"""Tests of automatic retraining (vertex/retrain.py): the decision, and one run on an in-memory object store."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vertex"))
import retrain  # noqa: E402


def frozen(*versions, incomplete=()):
    """Object names of trends/frozen/ for the given versions; `incomplete` ones have no manifest.json yet."""
    names = ["trends/frozen/LATEST.json"]
    for v in (*versions, *incomplete):
        names += [f"trends/frozen/{v}/arxiv.jsonl.gz", f"trends/frozen/{v}/github.jsonl.gz"]
    return names + [f"trends/frozen/{v}/manifest.json" for v in versions]


class FakeStore:
    """In-memory stand-in for retrain.GcsStore: {object name: text}."""
    def __init__(self, names=()):
        """Start with the given object names, all empty."""
        self.objects = {n: "" for n in names}

    def names(self, prefix):
        """Object names that start with `prefix`."""
        return sorted(n for n in self.objects if n.startswith(prefix))

    def create(self, name, text):
        """Store the object unless it exists; return whether it was stored."""
        if name in self.objects:
            return False
        self.objects[name] = text
        return True

    def write(self, name, text):
        """Store or replace the object."""
        self.objects[name] = text

    def delete(self, name):
        """Remove the object."""
        del self.objects[name]


class FakeSubmit:
    """Stand-in for submit.pipeline: records the arguments of each call and returns a pipeline job name."""
    def __init__(self, error=None):
        """`error`, when given, is raised by every call."""
        self.calls, self.error = [], error

    def __call__(self, args):
        """Record the call; fail or return what submit.pipeline returns."""
        self.calls.append(args)
        if self.error:
            raise self.error
        root = f"gs://bkt/trends/runs/pipeline/{args.snapshot}-x"
        return {"parameters": {"run_root": root}} if args.dry_run else {
            "pipeline_job": f"projects/p/locations/l/pipelineJobs/trends-{args.snapshot}", "parameters": {"run_root": root}}


def test_only_versions_with_a_manifest_are_complete():
    """Unit test: frozen_versions returns the versions that have manifest.json, sorted, and nothing else.

    Why: the collector writes the manifest last; training on a version that is still being written would read partial data.
    """
    names = frozen("20261129", "20261122", incomplete=["20261206"])
    assert retrain.frozen_versions(names) == ["20261122", "20261129"]
    assert retrain.frozen_versions(["trends/frozen/LATEST.json", "trends/frozen/20261206/sub/manifest.json"]) == []


def test_newest_version_without_marker_is_submitted():
    """Unit test: decide picks the newest dated complete version and submits it when it has no marker.

    Checks: older versions without a marker are not picked, and a version with a non-date name is ignored.
    Why: each weekly freeze must lead to exactly one training run, on the newest data.
    """
    d = retrain.decide(frozen("20261122", "20261129", "20261206", "test-run"), ["trends/retrain/20261122.json"])
    assert (d.action, d.snapshot) == ("submit", "20261206")


def test_version_with_marker_is_skipped_unless_forced():
    """Unit test: decide skips the newest version when its marker exists, and submits it again only with force.

    Why: the job runs every day; without the skip the same data version would be retrained daily.
    """
    names, markers = frozen("20261129", "20261206"), ["trends/retrain/20261206.json"]
    assert retrain.decide(names, markers).action == "skip"
    assert retrain.decide(names, markers, force=True).action == "submit"
    assert retrain.decide(names, ["trends/retrain/20261129.json"]).action == "submit"


def test_nothing_to_train_on():
    """Unit test: decide returns "none" for an empty bucket, an incomplete newest version only, or an unknown --snapshot.

    Why: the job must fail visibly (exit status 1) when there is no usable data version instead of submitting a broken run.
    """
    assert retrain.decide([], []).action == "none"
    assert retrain.decide(frozen(incomplete=["20261206"]), []).action == "none"
    assert retrain.decide(frozen("20261206"), [], snapshot="20261213").action == "none"
    assert retrain.decide(frozen("20261129", "20261206"), [], snapshot="20261129") == \
        retrain.Decision("submit", "20261129", "no marker yet")


def test_running_twice_submits_once():
    """Isolation test: two runs for the same newest version submit one pipeline; the marker records the pipeline job.

    Setup: in-memory object store and a fake submit function.
    Why: the scheduler starts the job daily and may retry it; a data version must be trained once.
    """
    store, submit, log = FakeStore(frozen("20261129", "20261206")), FakeSubmit(), []
    first = retrain.run(store, submit, tag="abc1234", log=log.append)
    second = retrain.run(store, submit, tag="abc1234", log=log.append)
    assert (first.action, second.action) == ("submit", "skip")
    assert [(c.snapshot, c.tag, c.no_publish, c.dry_run) for c in submit.calls] == [("20261206", "abc1234", False, False)]
    marker = json.loads(store.objects["trends/retrain/20261206.json"])
    assert marker["state"] == "submitted" and marker["pipeline_job"].endswith("trends-20261206")
    assert marker["run_root"].startswith("gs://bkt/trends/runs/pipeline/20261206-")
    assert any("20261206: skip" in line for line in log)


def test_new_version_after_a_trained_one_is_submitted():
    """Isolation test: after one version was submitted, a newer frozen version triggers a second submission.

    Why: this is the weekly cycle: the marker of last week's version must not block this week's.
    """
    store, submit = FakeStore(frozen("20261206")), FakeSubmit()
    retrain.run(store, submit, tag="t", log=lambda _: None)
    store.objects.update({n: "" for n in frozen("20261213")})
    retrain.run(store, submit, tag="t", log=lambda _: None)
    assert [c.snapshot for c in submit.calls] == ["20261206", "20261213"]


def test_dry_run_writes_nothing():
    """Isolation test: a dry run passes dry_run to the submit function and leaves no marker.

    Why: a dry run that wrote the marker would stop the real run from ever training that version.
    """
    store, submit = FakeStore(frozen("20261206")), FakeSubmit()
    before = dict(store.objects)
    assert retrain.run(store, submit, tag="t", dry_run=True, log=lambda _: None).action == "submit"
    assert submit.calls[0].dry_run is True and store.objects == before


def test_failed_submission_is_retried_by_the_next_run():
    """Isolation test: when the submission raises, the marker is removed and the next run submits the version.

    Why: a temporary Vertex AI error must not leave a version marked as trained when no pipeline ran.
    """
    store = FakeStore(frozen("20261206"))
    with pytest.raises(RuntimeError):
        retrain.run(store, FakeSubmit(error=RuntimeError("quota")), tag="t", log=lambda _: None)
    assert "trends/retrain/20261206.json" not in store.objects
    again = FakeSubmit()
    retrain.run(store, again, tag="t", log=lambda _: None)
    assert len(again.calls) == 1


def test_a_version_claimed_by_another_run_is_not_submitted():
    """Isolation test: when the marker appears between the listing and the claim, the run submits nothing.

    Setup: the store's create() reports that the object already exists.
    Why: two executions at the same moment must not start two pipelines that both publish.
    """
    store, submit = FakeStore(frozen("20261206")), FakeSubmit()
    store.create = lambda name, text: False
    assert retrain.run(store, submit, tag="t", log=lambda _: None).action == "skip"
    assert submit.calls == []


def test_force_resubmits_and_passes_train_args():
    """Isolation test: --force submits a version that has a marker, with the extra train options, and updates the marker.

    Why: this is how a version is rerun by hand, e.g. with a stricter gate to show that a failed gate publishes nothing.
    """
    store, submit = FakeStore(frozen("20261206") + ["trends/retrain/20261206.json"]), FakeSubmit()
    retrain.run(store, submit, tag="t", force=True, train_args="--min-auc 0.99", log=lambda _: None)
    assert submit.calls[0].train_args == "--min-auc 0.99"
    assert json.loads(store.objects["trends/retrain/20261206.json"])["train_args"] == "--min-auc 0.99"


def test_cli_exit_status(monkeypatch):
    """Isolation test: main returns 0 after a submission or a skip and 1 when there is no version to train on.

    Setup: GcsStore and submit.pipeline are replaced by the in-memory fakes; GIT_COMMIT names the image tag.
    Why: Cloud Run shows the execution as failed only on a non-zero status, which is how a missing data version is noticed.
    """
    store, submit = FakeStore(frozen("20261206")), FakeSubmit()
    monkeypatch.setattr(retrain, "GcsStore", lambda bucket: store)
    monkeypatch.setattr(retrain.submit, "pipeline", submit)
    monkeypatch.setenv("GIT_COMMIT", "abc1234")
    assert retrain.main([]) == 0 and retrain.main([]) == 0
    assert [c.tag for c in submit.calls] == ["abc1234"]
    store.objects.clear()
    assert retrain.main([]) == 1
