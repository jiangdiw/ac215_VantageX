"""Browser end-to-end tests: start the whole application, then let Playwright use it like a person in Chromium.

Every part is real except Claude (the ML API's mock drafter) and the data, which is synthetic:
  Postgres (temporary, from DATABASE_URL)  <-  web app (Next.js production build, the same standalone server as the
  container image)  ->  trend API (uvicorn, tests/e2e/fixtures/trends.json)
                    ->  ML API (uvicorn)  ->  Chroma server, filled by the real ingest job from data/sample/
The Playwright specs live in src/frontend/e2e/ and sign up a fresh user for every test, so they never depend on
each other or on existing data.

Never point DATABASE_URL at the shared Cloud SQL database: the tests create users, sources and draft runs.

Usage (repo root; needs uv, Node 22, `npm --prefix src/frontend ci`, `npx --prefix src/frontend playwright install
chromium` and an empty Postgres):
    docker run -d --rm --name e2e-pg -e POSTGRES_PASSWORD=postgres -p 55432:5432 postgres:16
    DATABASE_URL=postgres://postgres:postgres@127.0.0.1:55432/postgres python3 tests/e2e/run_e2e.py
Extra arguments go to `playwright test` (e.g. `--headed`, or a spec file name). E2E_SKIP_BUILD=1 reuses the last
`next build`. Exit code: Playwright's.
"""
from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cross_component"))
from test_cross_component import SAMPLE, SRC, component_python, free_port  # noqa: E402

FRONTEND = SRC / "frontend"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
QUIET = {"ANONYMIZED_TELEMETRY": "False", "NEXT_TELEMETRY_DISABLED": "1"}


class Service:
    """One background server process whose output goes to a log file (a pipe nobody reads would fill and block it)."""

    def __init__(self, name: str, cmd: list[str], cwd: Path, env: dict[str, str], ready_url: str, logs: Path):
        """Start `cmd` and wait up to 120 s until `ready_url` answers (any HTTP status); raise with the log if not."""
        self.name, self.log_path = name, logs / f"{name.replace(' ', '-')}.log"
        self.log = open(self.log_path, "w")
        self.proc = subprocess.Popen(cmd, cwd=cwd, env={**os.environ, **env}, stdout=self.log, stderr=subprocess.STDOUT)
        deadline = time.time() + 120
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"{name} exited with code {self.proc.returncode}:\n{self.tail()}")
            try:
                urllib.request.urlopen(ready_url, timeout=2).close()
                return
            except urllib.error.HTTPError:
                return                                       # answering with an error status still means it is up
            except OSError:
                time.sleep(0.5)
        self.stop()
        raise RuntimeError(f"{name} did not start in 120 s:\n{self.tail()}")

    def tail(self, lines: int = 40) -> str:
        """The last lines of this service's log."""
        self.log.flush()
        return "\n".join(self.log_path.read_text(errors="replace").splitlines()[-lines:])

    def stop(self) -> None:
        """Terminate the process (kill it after 10 s) and close its log."""
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.log.close()


def run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    """Run one setup command to completion (output shown), failing the E2E run if it fails."""
    print(f"[e2e] $ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=cwd, env={**os.environ, **QUIET, **(env or {})}, check=True)


def start_trend_api(services: list[Service], logs: Path) -> str:
    """Start the trend API on the synthetic scores file; return its base URL."""
    port = free_port()
    python = component_python(SRC / "trend_api")
    services.append(Service("trend API", [python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                            SRC / "trend_api", {"TRENDS_JSON": str(FIXTURES / "trends.json")},
                            f"http://127.0.0.1:{port}/", logs))
    return f"http://127.0.0.1:{port}"


def start_ml_api(tmp: Path, services: list[Service], logs: Path) -> str:
    """Start Chroma, load the sample posts with the real ingest job, start the ML API (mock drafter); return its URL."""
    python = component_python(SRC / "api", "--group", "dev")     # has chromadb (and the `chroma` server CLI)
    chroma_port = free_port()
    services.append(Service("Chroma", [str(Path(python).parent / "chroma"), "run", "--path", str(tmp / "chroma"),
                                       "--host", "127.0.0.1", "--port", str(chroma_port)], tmp, QUIET,
                            f"http://127.0.0.1:{chroma_port}/api/v2/heartbeat", logs))
    store = {"CHROMA_HOST": "127.0.0.1", "CHROMA_PORT": str(chroma_port), "EMBED_MODEL": "stub"}
    run([python, str(SRC / "ingest" / "ingest.py")], SRC / "ingest",
        {**store, "DATA_PATH": str(SAMPLE), "DATA_VERSION": "e2e-v1", "OUTPUT_DIR": str(tmp / "outputs")})
    port = free_port()
    services.append(Service("ML API", [python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                            SRC / "api", {**QUIET, **store, "DRAFTER": "mock", "ANTHROPIC_API_KEY": ""},
                            f"http://127.0.0.1:{port}/health", logs))
    return f"http://127.0.0.1:{port}"


def start_web_app(database_url: str, backend_url: str, trend_api_url: str, services: list[Service], logs: Path) -> str:
    """Build the web app (unless E2E_SKIP_BUILD=1), migrate the database, start the standalone server; return its URL.

    The standalone server is what the container image runs; static files are copied next to it the same way the
    Dockerfile does.
    """
    if os.environ.get("E2E_SKIP_BUILD") != "1":
        run(["npm", "run", "build"], FRONTEND)
    standalone = FRONTEND / ".next" / "standalone"
    shutil.copytree(FRONTEND / ".next" / "static", standalone / ".next" / "static", dirs_exist_ok=True)
    shutil.copytree(FRONTEND / "public", standalone / "public", dirs_exist_ok=True)

    db = {"DATABASE_URL": database_url, "DB_ROLE": ""}               # plain Postgres, no shared Cloud SQL role
    run(["npx", "tsx", "scripts/migrate.ts"], FRONTEND, db)
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    env = {**QUIET, **db, "PORT": str(port), "HOSTNAME": "127.0.0.1", "NODE_ENV": "production",
           "BETTER_AUTH_URL": url, "BETTER_AUTH_SECRET": secrets.token_urlsafe(48),   # throwaway, this run only
           "BACKEND_URL": backend_url, "TREND_API_URL": trend_api_url,
           "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "", "DEMO_USER_PASSWORD": ""}
    services.append(Service("web app", ["node", "server.js"], standalone, env, f"{url}/api/health", logs))
    return url


def main(argv: list[str]) -> int:
    """Start every service, run the Playwright specs against the web app, stop everything; return Playwright's code."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        print("[e2e] set DATABASE_URL to an empty, throwaway Postgres (see the docstring)", file=sys.stderr)
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="vantagex-e2e-"))
    logs = Path(os.environ.get("E2E_LOG_DIR", tmp / "logs"))
    logs.mkdir(parents=True, exist_ok=True)
    services: list[Service] = []
    code = 1
    try:
        trend_api = start_trend_api(services, logs)
        ml_api = start_ml_api(tmp, services, logs)
        web = start_web_app(database_url, ml_api, trend_api, services, logs)
        print(f"[e2e] web app {web}  ML API {ml_api}  trend API {trend_api}  (logs in {logs})", flush=True)
        code = subprocess.run(["npx", "playwright", "test", *argv], cwd=FRONTEND,
                              env={**os.environ, "E2E_BASE_URL": web}).returncode
        return code
    finally:
        for service in reversed(services):
            if code != 0:
                print(f"\n[e2e] ---- last lines of the {service.name} log ----\n{service.tail()}", flush=True)
            service.stop()
        shutil.rmtree(tmp / "chroma", ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
