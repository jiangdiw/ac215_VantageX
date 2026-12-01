"""Unit and Isolation tests for app/main.py: startup wiring (Chroma connection, drafter choice, lifespan) and the error responses
of the endpoints (503 when the index is missing, 502 when drafting fails).

test_api.py covers the successful paths; these tests cover what happens when a dependency is missing or failing.
Everything is faked in-process (no Chroma server, no model download, no Claude call).
Unit tests: connect_chroma() and make_drafter(). Isolation tests: app startup and the endpoints through TestClient
with fake indexes and drafters.

Run from src/api:  uv run --group dev python -m unittest tests.test_main -v
"""
import os
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import app.main as main
from app.drafting import ClaudeDrafter, DraftError, MockDrafter
from app.index import IndexNotReady, PeerIndex

IDEA = "LLM judges disagree with human raters"


class NotReadyIndex:
    """Stands in for a PeerIndex whose Chroma collection does not exist yet (the ingest job has not run)."""

    name = "posts_stub"

    @property
    def data_version(self):
        """Raise like the real index does when the collection is missing."""
        raise IndexNotReady("collection 'posts_stub' not found; run the ingest job")

    def count(self):
        """Raise like the real index does when the collection is missing."""
        raise IndexNotReady("collection 'posts_stub' not found; run the ingest job")

    def search(self, query, k):
        """Raise like the real index does when the collection is missing."""
        raise IndexNotReady("collection 'posts_stub' not found; run the ingest job")


class EmptyReadyIndex:
    """Stands in for a PeerIndex with an existing but empty collection."""

    data_version = "test-v1"

    def count(self):
        """An empty collection."""
        return 0

    def search(self, query, k):
        """No similar posts, neutral knn feature."""
        from app.schemas import Knn
        return [], Knn(value=None, n_used=0)


class FailingDrafter:
    """Stands in for ClaudeDrafter when the Claude call fails (outage, refusal, malformed output)."""

    model = "claude-opus-5-5"

    def draft(self, idea, posts, n, sources=None):
        """Always fail the way ClaudeDrafter reports failures."""
        raise DraftError("Could not reach the Claude API")


class AppStateTestCase(unittest.TestCase):
    """Base class: saves and restores app.state.index / app.state.drafter so tests never leak fakes into each other."""

    def setUp(self):
        """Remember whatever index/drafter another test class injected."""
        self._saved = {k: getattr(main.app.state, k) for k in ("index", "drafter") if hasattr(main.app.state, k)}

    def tearDown(self):
        """Put the remembered index/drafter back (or remove ones this test added)."""
        for k in ("index", "drafter"):
            if k in self._saved:
                setattr(main.app.state, k, self._saved[k])
            elif hasattr(main.app.state, k):
                delattr(main.app.state, k)

    def use(self, index, drafter):
        """Inject a fake index and drafter and return a test client for the app."""
        main.app.state.index = index
        main.app.state.drafter = drafter
        return TestClient(main.app)


class TestConnectChroma(unittest.TestCase):
    """Unit tests for connect_chroma(): waiting for the Chroma server at startup."""

    def test_retries_until_chroma_answers(self):
        """Unit test: connect_chroma retries while a mocked Chroma client refuses connections and returns it once heartbeat works.

        Why: in docker compose the API and Chroma start together; Chroma is often not ready for a few seconds, and the
        API must wait instead of crashing on the first refused connection.
        """
        ready = mock.Mock()
        with mock.patch.object(main.chromadb, "HttpClient", side_effect=[ConnectionError("refused"), ready]) as http:
            client = main.connect_chroma("chroma", 8000, retries=3, delay=0)
        self.assertIs(client, ready)
        self.assertEqual(http.call_count, 2)
        ready.heartbeat.assert_called_once()

    def test_gives_up_with_a_clear_error(self):
        """Unit test: connect_chroma raises RuntimeError naming host and port when a mocked Chroma never answers.

        Why: a wrong CHROMA_HOST must fail fast with a message that says what to fix, not hang forever.
        """
        with mock.patch.object(main.chromadb, "HttpClient", side_effect=ConnectionError("refused")):
            with self.assertRaisesRegex(RuntimeError, "could not reach Chroma at chroma:8000"):
                main.connect_chroma("chroma", 8000, retries=2, delay=0)


class TestMakeDrafter(unittest.TestCase):
    """Unit tests for make_drafter(): which drafter the environment selects."""

    def test_no_api_key_means_mock_drafts(self):
        """Unit test: make_drafter returns MockDrafter when ANTHROPIC_API_KEY is not set.

        Why: local development and CI have no key; the app must still return drafts instead of failing.
        """
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsInstance(main.make_drafter(), MockDrafter)

    def test_drafter_mock_overrides_a_present_key(self):
        """Unit test: make_drafter returns MockDrafter when DRAFTER=mock, even if a key is set.

        Why: lets the team demo or test the deployed service without spending Claude credits.
        """
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key-not-real", "DRAFTER": "mock"}, clear=True):
            self.assertIsInstance(main.make_drafter(), MockDrafter)

    def test_api_key_selects_claude_with_configured_model_and_effort(self):
        """Unit test: make_drafter returns ClaudeDrafter with CLAUDE_MODEL and CLAUDE_EFFORT when a key is set.

        Why: the model and effort are changed through deployment config, not code; this guards that wiring.
        """
        env = {"ANTHROPIC_API_KEY": "test-key-not-real", "CLAUDE_MODEL": "claude-sonnet-5-5", "CLAUDE_EFFORT": "low"}
        with mock.patch.dict(os.environ, env, clear=True):
            drafter = main.make_drafter()
        self.assertIsInstance(drafter, ClaudeDrafter)
        self.assertEqual((drafter.model, drafter.effort), ("claude-sonnet-5-5", "low"))


class TestLifespan(AppStateTestCase):
    """Isolation test of startup: building the index and drafter when nothing was injected."""

    def test_startup_builds_index_from_env_when_nothing_is_injected(self):
        """Isolation test: App startup builds the PeerIndex and drafter from environment variables when nothing was injected.
        It loads the embedder named by EMBED_MODEL and connects to CHROMA_HOST:CHROMA_PORT; connect_chroma is mocked.

        Why: this is the production start path (the container sets only env vars); the other tests inject fakes and
        would not notice if it broke.
        """
        for k in ("index", "drafter"):
            if hasattr(main.app.state, k):
                delattr(main.app.state, k)
        env = {"EMBED_MODEL": "stub", "CHROMA_HOST": "db", "CHROMA_PORT": "9001"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(main, "connect_chroma", return_value=mock.Mock()) as connect, \
                mock.patch.object(main, "get_embedder", wraps=main.get_embedder) as embedder:
            with TestClient(main.app):
                self.assertIsInstance(main.app.state.index, PeerIndex)
                self.assertIsInstance(main.app.state.drafter, MockDrafter)
        connect.assert_called_once_with("db", 9001)
        embedder.assert_called_once_with("stub")


class TestErrorResponses(AppStateTestCase):
    """Isolation tests: what callers (the web app) receive when the index or the drafter is unavailable."""

    def test_health_reports_empty_index_instead_of_failing(self):
        """Isolation test: GET /health returns 200 with index_size 0 and data_version null when the collection does not exist yet.

        Why: health checks must not fail just because ingest has not run; the numbers tell the operator what is missing.
        """
        body = self.use(NotReadyIndex(), MockDrafter()).get("/health").json()
        self.assertEqual(body, {"status": "ok", "index_size": 0, "data_version": None, "drafter": "mock"})

    def test_retrieve_is_503_when_index_is_missing(self):
        """Isolation test: POST /retrieve returns 503 with a 'run the ingest job' message when the collection does not exist.

        Why: 503 tells the web app the service is temporarily unavailable (shown as "similar posts unavailable"),
        unlike a 500 that would look like a bug.
        """
        res = self.use(NotReadyIndex(), MockDrafter()).post("/retrieve", json={"query": "LLM judges", "k": 2})
        self.assertEqual(res.status_code, 503)
        self.assertIn("run the ingest job", res.json()["detail"])

    def test_draft_is_503_when_index_is_missing(self):
        """Isolation test: POST /draft with context_k > 0 returns 503 when the collection does not exist.

        Why: drafting asks the index for peer posts first; that dependency failing must also map to 503.
        """
        res = self.use(NotReadyIndex(), MockDrafter()).post("/draft", json={"idea": IDEA, "context_k": 2})
        self.assertEqual(res.status_code, 503)

    def test_draft_without_peer_context_still_needs_the_index(self):
        """Isolation test: POST /draft with context_k = 0 still returns 503 when the collection is missing.
        It skips the similar-post search, but the response reports the index's data_version, which needs the collection.

        Why: documents a current limitation: drafts grounded only in the author's sources cannot be made while the
        peer index is down. If the team decouples them later, this test should change on purpose, not by accident.
        """
        res = self.use(NotReadyIndex(), MockDrafter()).post("/draft", json={"idea": IDEA, "context_k": 0})
        self.assertEqual(res.status_code, 503)

    def test_draft_is_502_when_the_drafter_fails(self):
        """Isolation test: POST /draft returns 502 with the drafter's message when a failing fake drafter raises DraftError.

        Why: 502 means "an upstream service failed"; the web app shows "drafting unavailable, try again" and the
        message says why (unreachable, rate limit, refusal).
        """
        res = self.use(EmptyReadyIndex(), FailingDrafter()).post("/draft", json={"idea": IDEA, "context_k": 1})
        self.assertEqual(res.status_code, 502)
        self.assertEqual(res.json()["detail"], "Could not reach the Claude API")


if __name__ == "__main__":
    unittest.main()
