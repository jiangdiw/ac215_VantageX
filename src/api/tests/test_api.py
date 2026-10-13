"""API tests: an in-memory Chroma collection with the stub embedder, mock and fake-Claude drafters.

Run from src/api:  uv run python -m unittest discover -s tests -t .
"""
import json
import unittest
from types import SimpleNamespace

import chromadb
from fastapi.testclient import TestClient

from app.drafting import ClaudeDrafter, DraftError, MockDrafter
from app.embedder import collection_name, get_embedder
from app.index import PeerIndex, knn_feature
from app.main import app

POSTS = [  # synthetic posts in the metadata layout written by src/ingest
    ("100", "alice_ml", "LLM judges disagree with human raters on reasoning tasks", 0.8),
    ("101", "bob_rl", "Reward hacking in RLHF shows up as verbose answers", -0.2),
    ("102", "alice_ml", "We evaluated LLM judges on eight benchmarks and found low agreement", 0.5),
    ("103", "carol_cv", "Diffusion models for video generation keep getting faster", None),
]


def build_index() -> PeerIndex:
    embedder = get_embedder("stub")
    client = chromadb.EphemeralClient()
    col = client.get_or_create_collection(collection_name("stub"), metadata={"hnsw:space": "cosine"})
    for pid, author, text, y in POSTS:
        meta = {"post_id": pid, "chunk_index": 0, "author": author, "author_followers": 5000,
                "created_at": "2026-10-01T12:00:00+00:00", "created_ts": 1790000000, "likes": 10, "reposts": 2,
                "replies": 1, "quotes": 0, "has_label": y is not None, "data_version": "test-v1"}
        if y is not None:
            meta["y"] = y
        col.upsert(ids=[f"{pid}:0"], embeddings=embedder.embed_documents([text]), documents=[text], metadatas=[meta])
    return PeerIndex(client, embedder, "stub")


class FakeMessages:
    def __init__(self, payload, stop_reason="end_turn"):
        self.payload, self.stop_reason, self.kwargs = payload, stop_reason, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(stop_reason=self.stop_reason, content=[SimpleNamespace(type="text", text=json.dumps(self.payload))])


def fake_client(messages):
    return SimpleNamespace(beta=SimpleNamespace(messages=messages))


class TestIndex(unittest.TestCase):
    def test_search_ranks_by_similarity_and_builds_urls(self):
        posts, knn = build_index().search("LLM judges agreement", k=2)
        self.assertEqual([p.post_id for p in posts], ["102", "100"])
        self.assertEqual(posts[0].url, "https://x.com/alice_ml/status/102")
        self.assertIsNotNone(knn.value)

    def test_knn_feature_weights_and_skips_unlabeled(self):
        self.assertEqual(knn_feature([(0.5, 1.0), (0.5, -1.0), (0.9, None)]).model_dump(), {"value": 0.0, "n_used": 2})


class TestDrafters(unittest.TestCase):
    def test_mock_drafter_uses_evidence(self):
        posts, _ = build_index().search("LLM judges agreement", k=2)
        drafts = MockDrafter().draft("We found LLM judges disagree with humans. Details inside.", posts, n=3)
        self.assertEqual(len(drafts), 3)
        self.assertEqual(drafts[0].evidence_post_ids, ["102"])
        self.assertTrue(all(len(d.text) <= 280 for d in drafts))

    def test_claude_drafter_request_and_parsing(self):
        posts, _ = build_index().search("LLM judges agreement", k=2)
        msgs = FakeMessages({"drafts": [{"text": "Draft A", "rationale": "Why A", "evidence_post_ids": ["102", "999"]}]})
        drafts = ClaudeDrafter(client=fake_client(msgs)).draft("An idea about judges", posts, n=1)
        self.assertEqual(drafts[0].text, "Draft A")
        self.assertEqual(drafts[0].evidence_post_ids, ["102"])  # unknown ids dropped
        kw = msgs.kwargs
        self.assertEqual(kw["model"], "claude-opus-5-5")
        self.assertEqual(kw["fallbacks"], "default")
        self.assertEqual(kw["betas"], ["server-side-fallback-2026-07-01"])
        self.assertEqual(kw["output_config"]["effort"], "medium")
        self.assertEqual(kw["output_config"]["format"]["type"], "json_schema")
        self.assertIn('<post id="102"', kw["messages"][0]["content"])

    def test_claude_refusal_raises(self):
        msgs = FakeMessages({"drafts": []}, stop_reason="refusal")
        with self.assertRaises(DraftError):
            ClaudeDrafter(client=fake_client(msgs)).draft("An idea about judges", [], n=1)


class TestEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.state.index = build_index()
        app.state.drafter = MockDrafter()
        cls.client = TestClient(app)

    def test_health(self):
        body = self.client.get("/health").json()
        self.assertEqual(body, {"status": "ok", "index_size": 4, "data_version": "test-v1", "drafter": "mock"})

    def test_retrieve_contract(self):
        body = self.client.post("/retrieve", json={"query": "reward hacking RLHF", "k": 1}).json()
        self.assertEqual(body["mode"], "live")
        self.assertEqual(body["results"][0]["post_id"], "101")
        self.assertEqual(set(body["knn"]), {"value", "n_used"})

    def test_draft_contract(self):
        body = self.client.post("/draft", json={"idea": "LLM judges disagree with humans", "n": 2, "context_k": 2}).json()
        self.assertEqual(body["model"], None)
        self.assertEqual(len(body["drafts"]), 2)
        self.assertEqual(body["data_version"], "test-v1")

    def test_validation(self):
        self.assertEqual(self.client.post("/draft", json={"idea": "short"}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
