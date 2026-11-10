"""Cloud helpers for runs on Vertex AI (no-ops on a laptop).

Folders and files may be given as gs:// URIs. Inputs are downloaded to a temporary folder, outputs are written to
one and uploaded when the step ends. This uses the Cloud Storage API directly, not the /gcs/ FUSE mount: the mount
needs bucket-level permissions, while the trend service account may only read and write objects under trends/
(the first Vertex AI job failed with an I/O error on the mount for that reason).
"""
from __future__ import annotations

import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def load_wandb_key(log=print) -> None:
    """Reads the W&B API key from Secret Manager when WANDB_API_KEY_SECRET names a secret version
    (projects/<p>/secrets/<name>/versions/latest) and no key is set. The key is never logged."""
    name = os.environ.get("WANDB_API_KEY_SECRET")
    if os.environ.get("WANDB_API_KEY") or not name:
        return
    from google.cloud import secretmanager  # optional dependency: the gcs extra

    payload = secretmanager.SecretManagerServiceClient().access_secret_version(name=name).payload.data
    os.environ["WANDB_API_KEY"] = payload.decode("utf-8").strip()
    log(f"W&B API key read from {name.rsplit('/versions/', 1)[0]}")


def is_gs(path: str | Path) -> bool:
    return str(path).startswith("gs://")


def split(uri: str) -> tuple[str, str]:
    bucket, _, path = uri[len("gs://"):].partition("/")
    return bucket, path.strip("/")


def _client():
    from google.cloud import storage  # optional dependency: the gcs extra
    return storage.Client()


def pull(uri: str, target: Path, client=None) -> Path:
    """Downloads every object under the gs:// folder `uri` into `target`."""
    client = client or _client()
    bucket, prefix = split(uri)
    n = 0
    for blob in client.list_blobs(bucket, prefix=prefix + "/"):
        rel = blob.name[len(prefix) + 1:]
        if not rel or rel.endswith("/"):
            continue
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        blob.download_to_filename(str(dest))
        n += 1
    if n == 0:
        raise FileNotFoundError(f"no objects under {uri}")
    return target


def push(local: Path, uri: str, client=None) -> int:
    """Uploads a local file, or every file of a local folder, to `uri`."""
    client = client or _client()
    bucket_name, prefix = split(uri)
    bucket = client.bucket(bucket_name)
    if local.is_file():
        bucket.blob(prefix).upload_from_filename(str(local))
        return 1
    files = [f for f in sorted(local.rglob("*")) if f.is_file()]
    for f in files:
        bucket.blob(f"{prefix}/{f.relative_to(local).as_posix()}").upload_from_filename(str(f))
    return len(files)


@contextmanager
def input_dir(path: str) -> Iterator[str]:
    """A local folder with the content of `path` (downloaded first when it is gs://)."""
    if not is_gs(path):
        yield path
        return
    tmp = Path(tempfile.mkdtemp(prefix="trends-in-"))
    try:
        yield str(pull(path, tmp))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@contextmanager
def output_dir(path: str) -> Iterator[str]:
    """A local folder whose files end up in `path` (uploaded at the end when it is gs://; not on error)."""
    if not is_gs(path):
        yield path
        return
    tmp = Path(tempfile.mkdtemp(prefix="trends-out-"))
    try:
        yield str(tmp)
        n = push(tmp, path)
        print(f"uploaded {n} files to {path}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@contextmanager
def output_file(path: str) -> Iterator[str]:
    """A local file path whose file ends up at `path` (uploaded at the end when it is gs://)."""
    if not is_gs(path):
        yield path
        return
    tmp = Path(tempfile.mkdtemp(prefix="trends-out-"))
    try:
        local = tmp / Path(split(path)[1]).name
        yield str(local)
        push(local, path)
        print(f"uploaded {path}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def copy(src: str, dest: str, client=None) -> None:
    """Copies a file or folder between local paths and gs:// (gs -> gs is a server-side copy of one object)."""
    if is_gs(src) and is_gs(dest):
        client = client or _client()
        (sb, sp), (db, dp) = split(src), split(dest)
        source = client.bucket(sb).blob(sp)
        client.bucket(sb).copy_blob(source, client.bucket(db), dp)
    elif is_gs(dest):
        push(Path(src), dest, client)
    elif is_gs(src):
        client = client or _client()
        bucket, path = split(src)
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        client.bucket(bucket).blob(path).download_to_filename(dest)
    elif Path(src).is_dir():
        shutil.copytree(src, dest, dirs_exist_ok=True)
    else:
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    print(f"copied {src} -> {dest}")
