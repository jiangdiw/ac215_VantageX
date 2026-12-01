"""System tests: the ML API as it runs in deployment, as separate processes talking over HTTP.

Unlike test_api.py (which calls the app in-process with an injected index and drafter), these tests start
  1. a real Chroma server (`chroma run`, the same server the docker-compose `chroma` service runs),
  2. the API itself with uvicorn, configured only through environment variables, exactly like the container,
and then follow the researcher's flow through HTTP: health check -> find similar posts -> draft posts from an idea
and the author's own sources. They also check what the caller sees when a dependency is down: the peer index not
built yet (503) and the Claude API unreachable (502).

No secrets and no downloads: EMBED_MODEL=stub uses the hashing embedder, drafts come from the mock drafter, and the
"Claude unreachable" case points the SDK at a closed local port. Posts are synthetic.

Run from src/api:  uv run --group dev python -m unittest tests.test_system -v
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import chromadb

from app.embedder import collection_name, get_embedder

API_DIR = Path(__file__).resolve().parents[1]          # src/api, so `app.main:app` imports
CHROMA_BIN = shutil.which("chroma", path=str(Path(sys.executable).parent)) or shutil.which("chroma")

POSTS = [  # synthetic posts in the metadata layout src/ingest writes
    ("200", "alice_ml", "LLM judges disagree with human raters on reasoning tasks", 0.8),
    ("201", "bob_rl", "Reward hacking in RLHF shows up as verbose answers", -0.2),
    ("202", "alice_ml", "We evaluated LLM judges on eight benchmarks and found low agreement", 0.5),
]
SOURCE = {"material_id": "m-sys", "title": "Lab notes",
          "text": "We ran 8 benchmarks. LLM judges disagreed with humans on 3 of 8 tasks."}


def free_port() -> int:
    """Ask the OS for a TCP port that is free right now, so parallel CI jobs never collide."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method: str, url: str, body: dict | None = None, timeout: float = 30) -> tuple[int, dict]:
    """Send one JSON request with the standard library and return (status code, parsed JSON body).

    HTTP error statuses (4xx/5xx) are returned, not raised, because several tests expect them.
    """
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"null")


def wait_until(check, what: str, proc: subprocess.Popen, timeout: float = 60) -> None:
    """Poll `check()` until it returns True; fail early with the process output if the process died or time ran out."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"{what} exited with code {proc.returncode}:\n{proc.stdout.read()}")
        try:
            if check():
                return
        except Exception:  # noqa: BLE001 - connection refused / client errors while the server is still starting
            pass
        time.sleep(0.3)
    proc.terminate()
    raise RuntimeError(f"{what} did not become ready in {timeout:.0f} s:\n{proc.communicate()[0]}")


def start_api(chroma_port: int, extra_env: dict[str, str]) -> tuple[subprocess.Popen, str]:
    """Start the ML API with uvicorn on a free port, configured only by environment variables (as in the container).

    Returns the process and its base URL once GET /health answers.
    """
    port = free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}  # never use a real key
    env.update({"CHROMA_HOST": "127.0.0.1", "CHROMA_PORT": str(chroma_port), "EMBED_MODEL": "stub",
                "ANONYMIZED_TELEMETRY": "False", **extra_env})
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=API_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    url = f"http://127.0.0.1:{port}"
    wait_until(lambda: http("GET", url + "/health", timeout=2)[0] == 200, "ML API", proc)
    return proc, url


def stop(proc: subprocess.Popen) -> None:
    """Terminate a server process and wait for it, killing it if it does not stop within 10 s."""
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    if proc.stdout:
        proc.stdout.close()


def seed_index(chroma_port: int) -> None:
    """Write the synthetic posts into the Chroma server the way the ingest job does (stub embeddings, same metadata)."""
    embedder = get_embedder("stub")
    client = chromadb.HttpClient(host="127.0.0.1", port=chroma_port)
    col = client.get_or_create_collection(collection_name("stub"), metadata={"hnsw:space": "cosine"})
    for pid, author, text, y in POSTS:
        meta = {"post_id": pid, "chunk_index": 0, "author": author, "author_followers": 5000,
                "created_at": "2026-10-01T12:00:00+00:00", "created_ts": 2_000_000_000, "likes": 10, "reposts": 2,
                "replies": 1, "quotes": 0, "has_label": True, "y": y, "data_version": "system-test-v1"}
        col.upsert(ids=[f"{pid}:0"], embeddings=embedder.embed_documents([text]), documents=[text], metadatas=[meta])


@unittest.skipUnless(CHROMA_BIN, "the `chroma` server CLI (from the chromadb package) is not installed")
class TestMlApiSystem(unittest.TestCase):
    """System tests: end-to-end runs of the ML API process against a real Chroma server process."""

    @classmethod
    def setUpClass(cls):
        """Start an empty Chroma server and the API (mock drafter); class cleanups stop both and delete the data folder."""
        cls.tmp = tempfile.mkdtemp(prefix="vantagex-system-")
        cls.chroma_port = free_port()
        cls.chroma = subprocess.Popen([CHROMA_BIN, "run", "--path", cls.tmp, "--host", "127.0.0.1",
                                       "--port", str(cls.chroma_port)],
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                      env={**os.environ, "ANONYMIZED_TELEMETRY": "False"})
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        cls.addClassCleanup(stop, cls.chroma)  # runs even if the API below fails to start
        wait_until(lambda: chromadb.HttpClient(host="127.0.0.1", port=cls.chroma_port).heartbeat() > 0, "Chroma", cls.chroma)
        cls.api, cls.url = start_api(cls.chroma_port, {"DRAFTER": "mock"})
        cls.addClassCleanup(stop, cls.api)

    def test_1_index_not_built_yet_returns_503_then_recovers_after_ingest(self):
        """System test: /retrieve answers 503 before the index is written and 200 after ingest, without restarting the API.

        Why: on a fresh deployment the API can start before the index exists. The web app shows "similar posts are
        unavailable" on a 503, and the API must pick up the collection once it exists, without a restart.
        """
        status, body = http("POST", self.url + "/retrieve", {"query": "LLM judges", "k": 2})
        self.assertEqual(status, 503)
        self.assertIn("run the ingest job", body["detail"])

        seed_index(self.chroma_port)
        status, _ = http("POST", self.url + "/retrieve", {"query": "LLM judges", "k": 2})
        self.assertEqual(status, 200)

    def test_2_researcher_flow_health_similar_posts_then_draft_with_sources(self):
        """System test: The researcher flow health -> similar posts -> draft with sources works over HTTP against real processes.
        /health reports the index, /retrieve finds the closest posts, and /draft returns drafts that cite the author's source and the peer
        posts used as evidence.

        Why: this is the path behind the "Find similar posts" and "Draft" buttons; every component (uvicorn, FastAPI,
        Chroma over the network, embedder, drafter, response schemas) has to work together for it to succeed.
        """
        seed_index(self.chroma_port)  # idempotent; keeps this test independent of test_1

        status, health = http("GET", self.url + "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["index_size"], 3)
        self.assertEqual(health["data_version"], "system-test-v1")
        self.assertEqual(health["drafter"], "mock")

        status, found = http("POST", self.url + "/retrieve", {"query": "LLM judges agreement benchmarks", "k": 2})
        self.assertEqual(status, 200)
        self.assertEqual(found["results"][0]["post_id"], "202")
        self.assertEqual(len(found["results"]), 2)

        status, drafted = http("POST", self.url + "/draft", {"idea": "LLM judges disagree with human raters",
                                                             "n": 2, "context_k": 2, "sources": [SOURCE]})
        self.assertEqual(status, 200)
        self.assertEqual(len(drafted["drafts"]), 2)
        self.assertEqual(drafted["drafts"][0]["evidence_source_ids"], ["m-sys"])
        self.assertEqual(drafted["evidence"]["sources"], [{"material_id": "m-sys", "title": "Lab notes", "chars": len(SOURCE["text"])}])
        self.assertEqual(len(drafted["evidence"]["posts"]), 2)
        self.assertEqual(drafted["data_version"], "system-test-v1")

    def test_3_claude_unreachable_returns_502_with_a_readable_message(self):
        """System test: With the Claude API unreachable, /draft answers 502 while /health and /retrieve keep working.
        A test key is set and ANTHROPIC_BASE_URL points at a closed port; the 502 detail is "Could not reach the Claude API".

        Why: the LLM is an external dependency. The web app turns a 502 into "drafting is unavailable, try again";
        a crash or a hang here would take down similar-post search too.
        """
        seed_index(self.chroma_port)
        closed = free_port()  # nothing listens here, so every connection is refused
        api, url = start_api(self.chroma_port, {"ANTHROPIC_API_KEY": "test-key-not-real",
                                                "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{closed}"})
        try:
            status, health = http("GET", url + "/health")
            self.assertEqual((status, health["drafter"]), (200, "claude-opus-5-5"))

            status, body = http("POST", url + "/draft", {"idea": "LLM judges disagree with human raters", "context_k": 1}, timeout=60)
            self.assertEqual(status, 502)
            self.assertEqual(body["detail"], "Could not reach the Claude API")

            self.assertEqual(http("POST", url + "/retrieve", {"query": "LLM judges", "k": 1})[0], 200)
        finally:
            stop(api)


if __name__ == "__main__":
    unittest.main()
