"""Thin wrapper around the Apify API for running X (Twitter) scraper actors.

Auth
----
The token is read from the ``APIFY_TOKEN`` environment variable. Locally, put it
in the repo-root ``.env`` (already git-ignored); this module loads that file on
import. The token is never printed or written to disk.

Cost safety
-----------
Every run must pass ``max_total_charge_usd``. Apify stops a pay-per-event actor
once that cap is reached, so a bad input cannot burn through the account
credit. All X scrapers we evaluate are pay-per-event, so the cap is effective.
(For actors billed by compute units the cap does not apply.)

Outputs
-------
``save_run`` writes two files per run:
  ``<label>.items.jsonl``  raw dataset items, one JSON object per line
  ``<label>.run.json``     actor id, input, run id, status, item count, cost
Raw items contain post text: keep them out of git (``data/raw/`` or a
git-ignored folder) and in the private GCS bucket via DVC.

CLI
---
    python apify_runner.py whoami
    python apify_runner.py run --actor apidojo/tweet-scraper \\
        --input input.json --max-charge 0.50 --out ./out --label test
"""
from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from apify_client import ApifyClient

try:  # .env support is optional inside containers, where compose injects env vars
    from dotenv import find_dotenv, load_dotenv

    load_dotenv(find_dotenv(usecwd=True))
except ImportError:
    pass


DEFAULT_TIMEOUT_SECS = int(os.environ.get("APIFY_RUN_TIMEOUT_SECS", "900"))


@dataclass
class RunResult:
    """One finished actor run: run metadata plus the items it produced."""

    actor_id: str
    run_input: dict[str, Any]
    run: dict[str, Any]
    items: list[dict[str, Any]] = field(default_factory=list)

    @property
    def status(self) -> str:
        return self.run.get("status", "UNKNOWN")

    @property
    def cost_usd(self) -> float | None:
        return self.run.get("usageTotalUsd")

    def summary(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "run_id": self.run.get("id"),
            "status": self.status,
            "status_message": self.run.get("statusMessage"),
            "started_at": self.run.get("startedAt"),
            "finished_at": self.run.get("finishedAt"),
            "item_count": len(self.items),
            "run_time_secs": (self.run.get("stats") or {}).get("runTimeSecs"),
            "cost_usd": self.cost_usd,
            "charged_event_counts": self.run.get("chargedEventCounts"),
            "dataset_id": self.run.get("defaultDatasetId"),
            "input": self.run_input,
        }


def get_client(token: str | None = None) -> ApifyClient:
    """Return an authenticated client. Raises if no token is configured."""
    token = token or os.environ.get("APIFY_TOKEN")
    if not token:
        raise RuntimeError(
            "APIFY_TOKEN is not set. Add it to the repo-root .env "
            "(see .env.example) or export it in your shell."
        )
    return ApifyClient(token)


def account_info(client: ApifyClient | None = None) -> dict[str, Any]:
    """Username, plan tier and paying status. Actor prices depend on the tier."""
    client = client or get_client()
    me = client.user().get()
    if me is None:
        raise RuntimeError("Could not read the Apify account (check the token).")
    me = me.model_dump(mode="json", by_alias=True)
    plan = me.get("plan") or {}
    return {
        "username": me.get("username"),
        "plan_id": plan.get("id"),
        "tier": plan.get("tier"),
        "is_paying": me.get("isPaying"),
        "monthly_usage_credits_usd": plan.get("monthlyUsageCreditsUsd"),
    }


def run_actor(
    actor_id: str,
    run_input: dict[str, Any],
    *,
    max_total_charge_usd: float,
    max_items: int | None = None,
    timeout_secs: int = DEFAULT_TIMEOUT_SECS,
    client: ApifyClient | None = None,
) -> RunResult:
    """Run an actor to completion and fetch its default dataset.

    Args:
        actor_id: ``username/actor-name`` as shown in the Apify Store.
        run_input: the actor's input JSON (each actor has its own schema).
        max_total_charge_usd: hard spending cap for this run.
        max_items: optional cap on billed dataset items (pay-per-result actors).
        timeout_secs: the run is aborted after this many seconds.
    """
    client = client or get_client()
    run = client.actor(actor_id).call(
        run_input=run_input,
        max_total_charge_usd=Decimal(str(max_total_charge_usd)),
        max_items=max_items,
        run_timeout=timedelta(seconds=timeout_secs),
        logger=None,
    )
    if run is None:
        raise RuntimeError(f"{actor_id}: run did not start")

    run_dict = run.model_dump(mode="json", by_alias=True)
    items = list(client.dataset(run_dict["defaultDatasetId"]).iterate_items())
    run_dict = _settled_run(client, run.id, len(items)) or run_dict
    return RunResult(actor_id=actor_id, run_input=run_input, run=run_dict, items=items)


def _settled_run(client: ApifyClient, run_id: str, n_items: int, timeout_secs: float = 60) -> dict[str, Any] | None:
    """Re-read the run until per-item charges are booked.

    Pay-per-event charges are settled a few seconds after the run finishes, so the
    first read under-reports ``usageTotalUsd``. Stops when the charged item events
    reach the number of dataset items (or on timeout, returning the last read).
    """
    deadline = time.monotonic() + timeout_secs
    latest = None
    while True:
        got = client.run(run_id).get()
        latest = got.model_dump(mode="json", by_alias=True) if got else latest
        charged = (latest or {}).get("chargedEventCounts") or {}
        item_events = sum(v for k, v in charged.items() if "item" in k)
        if not charged or item_events >= n_items or time.monotonic() > deadline:
            return latest
        time.sleep(3)


def save_run(result: RunResult, out_dir: str | Path, label: str) -> Path:
    """Write ``<label>.items.jsonl`` and ``<label>.run.json`` to ``out_dir``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"{label}.items.jsonl", "w", encoding="utf-8") as f:
        for item in result.items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    with open(out / f"{label}.run.json", "w", encoding="utf-8") as f:
        json.dump(result.summary(), f, indent=2, ensure_ascii=False)
    return out


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("whoami", help="show account username and plan tier")
    run_p = sub.add_parser("run", help="run an actor and save its output")
    run_p.add_argument("--actor", required=True)
    run_p.add_argument("--input", required=True, help="path to the actor input JSON")
    run_p.add_argument("--max-charge", type=float, required=True, help="USD cap for the run")
    run_p.add_argument("--max-items", type=int)
    run_p.add_argument("--out", default="outputs/apify")
    run_p.add_argument("--label", default="run")
    args = parser.parse_args()

    if args.cmd == "whoami":
        print(json.dumps(account_info(), indent=2))
        return

    with open(args.input, encoding="utf-8") as f:
        run_input = json.load(f)
    result = run_actor(
        args.actor, run_input, max_total_charge_usd=args.max_charge, max_items=args.max_items
    )
    save_run(result, args.out, args.label)
    print(json.dumps(result.summary(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    _main()
