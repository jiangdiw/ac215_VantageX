"""Cloud helpers for runs on Vertex AI (no-ops on a laptop)."""
from __future__ import annotations

import os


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
