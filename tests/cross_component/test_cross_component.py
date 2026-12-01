"""Cross-component integration tests: our components connected through their real interfaces.

Every other test file checks one component, with hand-written copies of its neighbours' formats. Here each component
runs as itself, in its own environment (the same `uv` / `npm` setups as its CI job), and passes its real output to
the next one:

  Trend chain:  trend model (real train + score)  --trends.json-->  trend API (uvicorn)  --HTTP-->
                web app trend client + zod contract (vitest)
  Draft chain:  ingest container entry point  --vectors+metadata-->  Chroma server (`chroma run`)  -->
                ML API (uvicorn)  --HTTP-->  web app retrieval client + draft contract (vitest)

No secrets and no network: synthetic data, the stub embedder and the mock drafter. The frontend checks need Node 22
with src/frontend/node_modules installed (CI has both); without them those two tests are skipped locally, and fail in
CI, where CROSS_REQUIRE_FRONTEND=1.

This folder has no __init__.py on purpose, so the per-component test runs (`unittest discover -s tests`) skip it.
Run it from the repo root (needs uv; ~1-2 min the first time while environments install):
    python3 -m unittest discover -s tests/cross_component -t tests/cross_component -v
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
FRONTEND = SRC / "frontend"
SAMPLE = ROOT / "data" / "sample" / "sample_posts.jsonl"
FRONTEND_TEST = "src/cross-component/cross-component.test.ts"
QUERY = "retrieval-augmented generation"
GENERIC_NAMES = {"macos", "co2"}  # subset of the web app's GENERIC_NAMES; synthetic names never collide with the rest


# ---------------------------------------------------------------- helpers --------------------------------------------

def component_python(folder: Path, *uv_args: str) -> str:
    """Create/sync a component's uv environment and return its Python interpreter path.

    Servers are then started with that interpreter directly (not through `uv run`), so stopping the process
    really stops the server.
    """
    out = subprocess.run(["uv", "run", "--quiet", "--python", "3.12", *uv_args, "python", "-c", "import sys; print(sys.executable)"],
                         cwd=folder, check=True, capture_output=True, text=True)
    return out.stdout.strip().splitlines()[-1]


def free_port() -> int:
    """Ask the OS for a TCP port that is free right now."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
    """Send one JSON request with the standard library; return (status, parsed body) for success and HTTP errors alike."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"null")


def start(cmd: list[str], cwd: Path, env: dict[str, str], ready_url: str, what: str) -> subprocess.Popen:
    """Start a server process and wait (up to 90 s) until `ready_url` answers; fail with its output if it dies."""
    proc = subprocess.Popen(cmd, cwd=cwd, env={**os.environ, **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    deadline = time.time() + 90
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"{what} exited with code {proc.returncode}:\n{proc.stdout.read()}")
        try:
            urllib.request.urlopen(ready_url, timeout=2).close()
            return proc
        except urllib.error.HTTPError:
            return proc  # answering with an error status still means the server is up
        except OSError:
            time.sleep(0.3)
    proc.kill()
    raise RuntimeError(f"{what} did not start in 90 s:\n{proc.communicate()[0]}")


def stop(proc: subprocess.Popen) -> None:
    """Terminate a server process, killing it if it does not stop within 10 s."""
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    if proc.stdout:
        proc.stdout.close()


def node_ready() -> str | None:
    """Return None when the frontend tests can run here (Node >= 22 and installed node_modules), else the reason."""
    node = shutil.which("node")
    if not node:
        return "node is not installed"
    major = int(subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")[0])
    if major < 22:
        return f"Node {major} is too old for the frontend's vitest (needs 22)"
    if not (FRONTEND / "node_modules" / ".bin" / "vitest").exists():
        return "src/frontend/node_modules is missing (run `npm --prefix src/frontend ci`)"
    return None


def skip_or_fail_without_node(test: unittest.TestCase) -> None:
    """Skip a frontend check when Node 22 is not available locally; in CI (CROSS_REQUIRE_FRONTEND=1) fail instead."""
    reason = node_ready()
    if reason and os.environ.get("CROSS_REQUIRE_FRONTEND") == "1":
        test.fail(f"frontend half cannot run: {reason}")
    if reason:
        test.skipTest(reason)


ANSI_COLOR = re.compile(r"\x1b\[[0-9;]*m")


def run_frontend_test(env: dict[str, str]) -> subprocess.CompletedProcess:
    """Run the frontend half (cross-component.test.ts) with vitest, passing service URLs and expected values as env vars.

    Color codes are switched off and stripped from the output (vitest colors its summary on CI runners), so the
    caller can match lines such as "Tests  2 passed".
    """
    result = subprocess.run(["npx", "vitest", "run", FRONTEND_TEST], cwd=FRONTEND,
                            env={**os.environ, "NO_COLOR": "1", **env}, capture_output=True, text=True, timeout=300)
    result.stdout = ANSI_COLOR.sub("", result.stdout)
    return result


# ---------------------------------------------------------------- trend chain ----------------------------------------

class TrendChainTests(unittest.TestCase):
    """Integration tests (cross-component): trend model -> trends.json -> trend API -> web app trend client."""

    @classmethod
    def setUpClass(cls):
        """Run the real trend model (train + score) to write trends.json, then start the real trend API on that file."""
        cls.tmp = Path(tempfile.mkdtemp(prefix="vantagex-cross-trends-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        trends_py = component_python(SRC / "trends", "--group", "dev")
        subprocess.run([trends_py, str(ROOT / "tests" / "cross_component" / "make_trends_json.py"), str(cls.tmp)],
                       cwd=SRC / "trends", env={**os.environ, "PYTHONPATH": str(SRC / "trends")}, check=True,
                       capture_output=True, text=True)
        cls.scores = json.loads((cls.tmp / "trends.json").read_text())

        port = free_port()
        cls.url = f"http://127.0.0.1:{port}"
        api_py = component_python(SRC / "trend_api")
        cls.api = start([api_py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                        SRC / "trend_api", {"TRENDS_JSON": str(cls.tmp / "trends.json")}, cls.url + "/", "trend API")
        cls.addClassCleanup(stop, cls.api)

    def expected_top_names(self, count: int = 3) -> list[str]:
        """The names the Ideas page should show: first entry per name in the model's ranking, generic names skipped."""
        names: list[str] = []
        for item in self.scores["items"]:
            if item["name"] not in names and item["name"] not in GENERIC_NAMES:
                names.append(item["name"])
            if len(names) == count:
                break
        return names

    def test_trend_api_serves_exactly_what_the_trend_model_wrote(self):
        """Integration (cross-component) test: the trend API reports and serves the trends.json that the trend model's
        score step wrote: same week, data version, model version, item count, ranking and scores.

        Why: the model and the API are built, tested and deployed separately and only share this file; a format change
        on either side (field rename, schema version) must fail here, not on the live site.
        """
        meta = self.scores["meta"]
        status, health = http("GET", self.url + "/health")
        self.assertEqual(status, 200)
        self.assertEqual((health["as_of_week"], health["data_version"], health["model_version"], health["items"]),
                         (meta["as_of_week"], meta["data_version"], meta["model"]["version"], len(self.scores["items"])))

        status, listing = http("GET", self.url + "/trends?view=all&limit=100")
        self.assertEqual(status, 200)
        first = self.scores["items"][:100]
        self.assertEqual([(i["name"], i["source"], i["lasting_score"]) for i in listing["items"]],
                         [(i["name"], i["source"], i["lasting_score"]) for i in first])

        name = first[0]["name"]
        status, detail = http("GET", f"{self.url}/trends/{name.upper()}")
        self.assertEqual((status, detail["name"]), (200, name))
        self.assertEqual(detail["weekly_docs"], self.scores["series"].get(name, {}))

    def test_web_app_trend_client_shows_the_models_top_names(self):
        """Integration (cross-component) test: the web app's getTrendSuggestions(), run by vitest against the live
        trend API, returns the model's top 3 names in rank order for the scored week.

        Why: this is the full path behind the trend row on the Ideas page (model -> file -> API -> frontend contract).
        """
        skip_or_fail_without_node(self)
        result = run_frontend_test({"CROSS_TREND_API_URL": self.url,
                                    "CROSS_EXPECTED_AS_OF": json.dumps(self.scores["meta"]["as_of_week"]),
                                    "CROSS_EXPECTED_TOP_NAMES": json.dumps(self.expected_top_names())})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"Tests\s+1 passed")


# ---------------------------------------------------------------- draft chain ----------------------------------------

class DraftChainTests(unittest.TestCase):
    """Integration tests (cross-component): ingest -> Chroma server -> ML API -> web app retrieval client and contract."""

    @classmethod
    def setUpClass(cls):
        """Start a Chroma server, run the real ingest entry point on the sample file into it, then start the ML API."""
        cls.tmp = Path(tempfile.mkdtemp(prefix="vantagex-cross-draft-"))
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        api_py = component_python(SRC / "api", "--group", "dev")  # this environment has chromadb and the `chroma` CLI
        chroma_bin = str(Path(api_py).parent / "chroma")
        chroma_port = free_port()
        quiet = {"ANONYMIZED_TELEMETRY": "False"}
        cls.chroma = start([chroma_bin, "run", "--path", str(cls.tmp / "chroma"), "--host", "127.0.0.1", "--port", str(chroma_port)],
                           cls.tmp, quiet, f"http://127.0.0.1:{chroma_port}/api/v2/heartbeat", "Chroma")
        cls.addClassCleanup(stop, cls.chroma)

        # The ingest container's own entry point (src/ingest/ingest.py), run with an interpreter that has chromadb.
        ingest_env = {**os.environ, **quiet, "CHROMA_HOST": "127.0.0.1", "CHROMA_PORT": str(chroma_port),
                      "EMBED_MODEL": "stub", "DATA_PATH": str(SAMPLE), "DATA_VERSION": "cross-v1",
                      "OUTPUT_DIR": str(cls.tmp / "outputs")}
        subprocess.run([api_py, str(SRC / "ingest" / "ingest.py")], cwd=SRC / "ingest", env=ingest_env, check=True,
                       capture_output=True, text=True)
        cls.report = json.loads((cls.tmp / "outputs" / "ingest_report.json").read_text())

        port = free_port()
        cls.url = f"http://127.0.0.1:{port}"
        api_env = {**quiet, "CHROMA_HOST": "127.0.0.1", "CHROMA_PORT": str(chroma_port), "EMBED_MODEL": "stub",
                   "DRAFTER": "mock", "ANTHROPIC_API_KEY": ""}
        cls.api = start([api_py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                        SRC / "api", api_env, cls.url + "/health", "ML API")
        cls.addClassCleanup(stop, cls.api)

        cls.sample = {}
        with open(SAMPLE) as f:
            for line in f:
                if line.strip():
                    post = json.loads(line)
                    cls.sample[post["id"]] = post

    def test_ml_api_serves_the_index_the_ingest_job_built(self):
        """Integration (cross-component) test: the ML API's /health reports the vector count and data version written
        in the ingest job's report.

        Why: ingest and the API run in different containers and meet only in Chroma (same collection name, same
        metadata); if they disagreed on the collection, the API would serve an empty or stale index.
        """
        status, health = http("GET", self.url + "/health")
        self.assertEqual(status, 200)
        self.assertEqual((health["index_size"], health["data_version"]),
                         (self.report["collection_count"], self.report["data_version"]))

    def test_retrieved_posts_carry_the_metadata_ingest_stored(self):
        """Integration (cross-component) test: posts returned by /retrieve are sample posts whose author, likes and
        date match the source file, i.e. the metadata ingest wrote is read back correctly by the API.

        Why: the API's own tests use a hand-copied metadata layout; this checks the real layout ingest produces.
        """
        status, body = http("POST", self.url + "/retrieve", {"query": QUERY, "k": 5})
        self.assertEqual(status, 200)
        self.assertEqual(len(body["results"]), 5)
        for post in body["results"]:
            original = self.sample[post["post_id"]]
            self.assertEqual((post["author"], post["likes"]), (original["author"], original["likes"]))
            self.assertEqual(post["created_at"][:10], original["created_at"][:10])

    def test_web_app_clients_read_live_ml_api_responses(self):
        """Integration (cross-component) test: the web app's retrieve() client and DraftResponse contract, run by
        vitest against the live ML API, read the indexed posts and a real draft response.

        Why: "Find similar posts" and the Draft studio render these responses directly; this catches a mismatch
        between the Python response models and the TypeScript zod schemas.
        """
        skip_or_fail_without_node(self)
        status, top = http("POST", self.url + "/retrieve", {"query": QUERY, "k": 3})
        self.assertEqual(status, 200)
        result = run_frontend_test({"CROSS_ML_API_URL": self.url,
                                    "CROSS_QUERY": json.dumps(QUERY),
                                    "CROSS_EXPECTED_DATA_VERSION": json.dumps(self.report["data_version"]),
                                    "CROSS_EXPECTED_TOP_POST_ID": json.dumps(top["results"][0]["post_id"]),
                                    "CROSS_INDEXED_POST_IDS": json.dumps(sorted(self.sample))})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"Tests\s+2 passed")


if __name__ == "__main__":
    unittest.main()
