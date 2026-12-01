"""System tests: the trend API as a real server process, driven over HTTP like the web app drives it.

All tests in this file are System tests.

test_api.py calls the app in-process with a store object built by the test. Here the API is started with uvicorn and
configured only through environment variables (TRENDS_JSON, TRENDS_REFRESH_SECONDS), the way the container runs on
Cloud Run. The scores file is a synthetic trends.json in the format `python -m trends score` writes.

The tests follow the weekly life of the scores file:
  researcher browses this week's list -> opens one name -> the weekly job publishes a new file -> the running API
  serves it without a restart -> a broken file is published by mistake -> the API keeps serving the last good file.

Run from src/trend_api:  uv run --group dev pytest -q tests/test_system.py
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

API_DIR = Path(__file__).resolve().parents[1]  # src/trend_api, so `app.main:app` imports
WEEKS = ["2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26"]


def item(rank: int, name: str, display: str, source: str, weeks_ago: int, score: float) -> dict:
    """One scored detection in the trends.v1 layout (synthetic values)."""
    return {"rank": rank, "name": name, "display": display, "source": source, "detected_week": "2026-10-12",
            "weeks_ago": weeks_ago, "lasting_score": score, "burst_z": 4.2, "n_sources_last_4_weeks": 2,
            "sources_last_4_weeks": ["arxiv", "github"],
            "reasons": [{"feature": "n_sources_cross", "label": "mentioned on many sources in the last 4 weeks",
                         "effect": "raises", "contribution": 0.4}]}


def scores_file(as_of: str, data_version: str) -> dict:
    """A complete synthetic trends.json for the week `as_of`: two detections of SparseRL, one each of TabZoo and WMT26."""
    items = [item(1, "sparserl", "SparseRL", "arxiv", 3, 0.81),
             item(2, "sparserl", "SparseRL", "github", 2, 0.74),
             item(3, "tabzoo", "TabZoo", "github", 0, 0.52),
             item(4, "wmt26", "WMT26", "arxiv", 0, 0.12)]
    return {"meta": {"schema": "trends.v1", "as_of_week": as_of, "data_version": data_version,
                     "features_version": "features.v2", "model": {"version": "lasting.v1"},
                     "series_weeks": WEEKS, "score_note": "ranking score"},
            "items": items, "series": {"sparserl": {"arxiv": [0, 3, 5, 6], "github": [0, 0, 2, 4]}}}


def publish(path: Path, content: str) -> None:
    """Replace the scores file and move its modification time forward, as the weekly job's upload does."""
    path.write_text(content)
    later = time.time_ns() + 5_000_000_000
    os.utime(path, ns=(later, later))  # the store detects a new file by its mtime


def free_port() -> int:
    """Ask the OS for a TCP port that is free right now."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(url: str) -> tuple[int, dict]:
    """GET a JSON endpoint with the standard library; return (status, body) for success and HTTP errors alike."""
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


@pytest.fixture()
def server(tmp_path):
    """Start the trend API with uvicorn, pointed at a fresh scores file; yield (base URL, file path); stop it after."""
    path = tmp_path / "trends.json"
    publish(path, json.dumps(scores_file("2026-11-02", "week-45")))
    port = free_port()
    env = {**os.environ, "TRENDS_JSON": str(path), "TRENDS_REFRESH_SECONDS": "0"}  # check the file on every request
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=API_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 30
    while True:
        try:
            get(url + "/health")
            break
        except OSError:
            if proc.poll() is not None or time.time() > deadline:
                proc.kill()
                pytest.fail(f"trend API did not start:\n{proc.communicate()[0]}")
            time.sleep(0.2)
    yield url, path
    proc.terminate()
    proc.wait(timeout=10)
    proc.stdout.close()


def test_researcher_browses_the_list_and_opens_one_name(server):
    """System test: A researcher lists this week's trends and opens one name over HTTP against a real uvicorn process.
    /health is ok, /trends lists each name once (best entry first), /trends/{name} finds a loosely typed name ("Sparse_RL") with its weekly
    series, and an unknown name is a 404.

    Why: this is the trend list on the Ideas page and the click-through to one name. It checks the deployed
    configuration path (env vars -> store -> file) that the in-process tests bypass.
    """
    url, _ = server
    status, health = get(url + "/health")
    assert status == 200
    assert (health["status"], health["as_of_week"], health["items"]) == ("ok", "2026-11-02", 4)

    status, listing = get(url + "/trends")
    assert status == 200
    assert [it["name"] for it in listing["items"]] == ["sparserl", "tabzoo", "wmt26"]  # duplicates collapsed, ranked
    assert listing["items"][0]["lasting_score"] == 0.81

    status, detail = get(url + "/trends/Sparse_RL")
    assert status == 200
    assert detail["name"] == "sparserl"
    assert len(detail["entries"]) == 2
    assert detail["weekly_docs"]["arxiv"] == [0, 3, 5, 6]

    assert get(url + "/trends/not-a-trend")[0] == 404


def test_new_weekly_file_is_served_without_restart(server):
    """System test: After the weekly job replaces trends.json, the running API serves the new week without a restart.

    Why: the trend API runs continuously and is never redeployed for new data; if it cached the first file forever,
    the Ideas page would show stale trends after every weekly run.
    """
    url, path = server
    assert get(url + "/health")[1]["as_of_week"] == "2026-11-02"

    publish(path, json.dumps(scores_file("2026-11-09", "week-46")))
    status, health = get(url + "/health")
    assert status == 200
    assert (health["as_of_week"], health["data_version"]) == ("2026-11-09", "week-46")
    assert get(url + "/trends")[1]["as_of_week"] == "2026-11-09"


def test_broken_file_keeps_last_good_scores_and_reports_the_error(server):
    """System test: After a corrupt trends.json is published, /trends keeps the last good week and /health reports the failed reload.

    Why: a bad upload must not blank the trend list for every user; the error is surfaced in /health for operators
    instead (graceful degradation).
    """
    url, path = server
    publish(path, "{ this is not json")
    status, listing = get(url + "/trends")
    assert status == 200
    assert listing["as_of_week"] == "2026-11-02"

    status, health = get(url + "/health")
    assert status == 200
    assert health["as_of_week"] == "2026-11-02"
    assert health["detail"].startswith("last reload failed:")
