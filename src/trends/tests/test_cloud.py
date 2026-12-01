"""Isolation tests of gs:// inputs and outputs (cloud layer and CLI), on an in-memory fake of the Cloud Storage client."""
import json

import numpy as np
import pytest

from trends import cli, cloud

from .test_score import features_with_counts
from .test_train import synthetic_candidates, write_features


class FakeBlob:
    def __init__(self, store, bucket, name):
        self.store, self.bucket, self.name = store, bucket, name

    def upload_from_filename(self, path):
        self.store[(self.bucket, self.name)] = open(path, "rb").read()

    def download_to_filename(self, path):
        with open(path, "wb") as f:
            f.write(self.store[(self.bucket, self.name)])


class FakeBucket:
    def __init__(self, store, name):
        self.store, self.name = store, name

    def blob(self, name):
        return FakeBlob(self.store, self.name, name)

    def copy_blob(self, blob, dest_bucket, new_name):
        self.store[(dest_bucket.name, new_name)] = self.store[(blob.bucket, blob.name)]


class FakeClient:
    def __init__(self):
        self.store = {}

    def bucket(self, name):
        return FakeBucket(self.store, name)

    def list_blobs(self, bucket, prefix=""):
        return [FakeBlob(self.store, b, n) for (b, n) in sorted(self.store) if b == bucket and n.startswith(prefix)]


@pytest.fixture()
def gcs(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(cloud, "_client", lambda: client)
    return client


def test_folders_round_trip(gcs, tmp_path):
    """Isolation test: cloud.push uploads a nested folder to gs:// keeping relative paths, and input_dir downloads it back intact.

    Checks: also that input_dir on a missing prefix raises FileNotFoundError.
    Why: pipeline steps exchange folders through Cloud Storage; an empty download must fail with FileNotFoundError, not run on no data.
    """
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("A")
    (src / "sub" / "b.txt").write_text("B")
    assert cloud.push(src, "gs://bkt/trends/x") == 2
    assert set(gcs.store) == {("bkt", "trends/x/a.txt"), ("bkt", "trends/x/sub/b.txt")}
    with cloud.input_dir("gs://bkt/trends/x") as local:
        assert (tmp_path / "src" / "sub" / "b.txt").read_text() == open(f"{local}/sub/b.txt").read()
    with pytest.raises(FileNotFoundError):
        with cloud.input_dir("gs://bkt/trends/none"):
            pass


def test_nothing_is_uploaded_when_the_step_fails(gcs):
    """Isolation test: cloud.output_dir uploads nothing to gs:// when the code inside it raises.

    Why: a failed step must not leave partial outputs in the bucket that a later step would read as valid.
    """
    with pytest.raises(RuntimeError):
        with cloud.output_dir("gs://bkt/trends/out") as out:
            open(f"{out}/partial.txt", "w").write("x")
            raise RuntimeError("step failed")
    assert gcs.store == {}


def test_train_and_score_read_and_write_gs(gcs, tmp_path):
    """Isolation test: the CLI train, score and copy commands run end to end on gs:// paths and publish a trends.v1 JSON with items.

    Setup: Cloud Storage is the in-memory fake client; train and score run through cli.main.
    Why: Vertex AI pipeline steps only pass gs:// URIs, so the CLI must read and write them directly.
    """
    rng = np.random.default_rng(0)
    feats = features_with_counts(tmp_path / "features", synthetic_candidates(rng, signal=True))
    null = write_features(tmp_path / "null", synthetic_candidates(rng, signal=False))
    cloud.push(feats, "gs://bkt/trends/run/features")
    cloud.push(null, "gs://bkt/trends/run/features-null0")

    assert cli.main(["train", "--features", "gs://bkt/trends/run/features", "--null", "gs://bkt/trends/run/features-null0",
                     "--out", "gs://bkt/trends/run/model", "--no-track", "--bootstrap", "100"]) == 0
    assert ("bkt", "trends/run/model/model.joblib") in gcs.store
    assert cli.main(["score", "--features", "gs://bkt/trends/run/features", "--model", "gs://bkt/trends/run/model",
                     "--out", "gs://bkt/trends/run/trends.json"]) == 0
    assert cli.main(["copy", "--src", "gs://bkt/trends/run/trends.json",
                     "--dest", "gs://bkt/trends/serving/latest/trends.json"]) == 0
    served = json.loads(gcs.store[("bkt", "trends/serving/latest/trends.json")])
    assert served["meta"]["schema"] == "trends.v1" and served["items"]
