"""API tests: an in-memory Chroma collection with the stub embedder, mock and fake-Claude drafters.

Run from src/api:  uv run python -m unittest discover -s tests -t .
"""
import json
import unittest
import uuid
from types import SimpleNamespace

import chromadb
from fastapi.testclient import TestClient

from pathlib import Path

from app.drafting import ClaudeDrafter, DraftError, MockDrafter
from app.embedder import collection_name, get_embedder
from app.index import PeerIndex, knn_feature
from app.main import app
from app.materials import PersonalIndex, chunk_text, pdf_pages

SAMPLE_PDF = Path(__file__).resolve().parents[3] / "data" / "sample" / "materials" / "sample_lab_notes.pdf"
NOW_TS = 2_000_000_000  # far future so the 30-day knn window keeps the test posts

POSTS = [  # synthetic posts in the metadata layout written by src/ingest
    ("100", "alice_ml", "LLM judges disagree with human raters on reasoning tasks", 0.8),
    ("101", "bob_rl", "Reward hacking in RLHF shows up as verbose answers", -0.2),
    ("102", "alice_ml", "We evaluated LLM judges on eight benchmarks and found low agreement", 0.5),
    ("103", "carol_cv", "Diffusion models for video generation keep getting faster", None),
]


def build_index(client=None) -> PeerIndex:
    embedder = get_embedder("stub")
    client = client or chromadb.EphemeralClient()
    col = client.get_or_create_collection(collection_name("stub"), metadata={"hnsw:space": "cosine"})
    for pid, author, text, y in POSTS:
        meta = {"post_id": pid, "chunk_index": 0, "author": author, "author_followers": 5000,
                "created_at": "2026-10-01T12:00:00+00:00", "created_ts": NOW_TS, "likes": 10, "reposts": 2,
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
        self.assertIsNone(posts[0].url)  # numeric ids are not Bluesky AT-URIs
        self.assertIsNotNone(knn.value)

    def test_knn_feature_weights_and_skips_unlabeled(self):
        self.assertEqual(knn_feature([(0.5, 1.0), (0.5, -1.0), (0.9, None)]).model_dump(), {"value": 0.0, "n_used": 2})


class TestPersonalIndex(unittest.TestCase):
    def setUp(self):
        # EphemeralClient instances share one in-memory store per process: use fresh user ids per test.
        self.personal = PersonalIndex(chromadb.EphemeralClient(), get_embedder("stub"), "stub")
        self.u1, self.u2 = f"u1-{uuid.uuid4().hex}", f"u2-{uuid.uuid4().hex}"

    def test_chunking_respects_size_and_overlaps(self):
        text = "Short intro.\n\n" + " ".join(f"word{i}" for i in range(300))
        chunks = chunk_text(text, size=200, overlap=40)
        self.assertTrue(all(len(c) <= 200 for c in chunks))
        self.assertEqual(chunks[0], "Short intro.")
        self.assertTrue(set(chunks[1].split()[-3:]) & set(chunks[2].split()[:8]))  # windows overlap

    def test_pdf_extract_chunk_and_permission_filter(self):
        pages = pdf_pages(SAMPLE_PDF.read_bytes())
        self.assertEqual(len(pages), 2)
        mid, n = self.personal.add(self.u1, "Lab notes", pages, "publishable", source="sample_lab_notes.pdf")
        self.assertGreaterEqual(n, 3)
        self.personal.add(self.u1, "Private draft", ["Internal: unreleased judge results on code review."], "internal", "x.pdf")
        self.personal.add(self.u2, "Other user", ["LLM judge agreement notes from someone else."], "publishable", "y.pdf")
        hits = self.personal.search(self.u1, "judge agreement with human raters", k=10)
        self.assertTrue(hits)
        self.assertEqual({h.material_id for h in hits}, {mid})  # no internal chunks, no other users
        self.assertEqual(hits[0].title, "Lab notes")
        self.assertEqual(len(self.personal.list(self.u1)), 2)
        self.assertEqual(self.personal.search("nobody", "judge", k=3), [])


class TestDrafters(unittest.TestCase):
    def test_mock_drafter_uses_evidence(self):
        posts, _ = build_index().search("LLM judges agreement", k=2)
        drafts = MockDrafter().draft("We found LLM judges disagree with humans. Details inside.", posts, [], n=3)
        self.assertEqual(len(drafts), 3)
        self.assertEqual(drafts[0].evidence_post_ids, ["102"])
        self.assertTrue(all(len(d.text) <= 280 for d in drafts))

    def test_claude_drafter_request_and_parsing(self):
        client = chromadb.EphemeralClient()
        posts, _ = build_index(client).search("LLM judges agreement", k=2)
        personal = PersonalIndex(client, get_embedder("stub"), "stub")
        uid = f"u-{uuid.uuid4().hex}"
        personal.add(uid, "Lab notes", ["The judge agreed with humans on 5 of 8 task families."], "publishable", "n.pdf")
        chunks = personal.search(uid, "judge agreement", k=1)
        msgs = FakeMessages({"drafts": [{"text": "Draft A", "rationale": "Why A", "evidence_post_ids": ["102", "999"],
                                         "evidence_chunk_ids": [chunks[0].chunk_id, "bogus"]}]})
        drafts = ClaudeDrafter(client=fake_client(msgs)).draft("An idea about judges", posts, chunks, n=1)
        self.assertEqual(drafts[0].text, "Draft A")
        self.assertEqual(drafts[0].evidence_post_ids, ["102"])  # unknown ids dropped
        self.assertEqual(drafts[0].evidence_chunk_ids, [chunks[0].chunk_id])
        self.assertIn("5 of 8 task families", msgs.kwargs["messages"][0]["content"])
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
            ClaudeDrafter(client=fake_client(msgs)).draft("An idea about judges", [], [], n=1)


class TestEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        client = chromadb.EphemeralClient()
        app.state.index = build_index(client)
        app.state.personal = PersonalIndex(client, get_embedder("stub"), "stub")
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
        self.assertEqual(len(body["evidence"]["posts"]), 2)
        self.assertEqual(body["evidence"]["chunks"], [])

    def test_material_upload_then_grounded_draft(self):
        up = self.client.post("/materials", data={"user_id": "u9", "title": "Lab notes", "permission": "publishable"},
                              files={"file": ("notes.pdf", SAMPLE_PDF.read_bytes(), "application/pdf")})
        self.assertEqual(up.status_code, 200, up.text)
        self.assertGreaterEqual(up.json()["chunks"], 3)
        self.assertEqual(self.client.get("/materials", params={"user_id": "u9"}).json()[0]["title"], "Lab notes")
        body = self.client.post("/draft", json={"idea": "LLM judges disagree with human raters", "n": 1,
                                                "user_id": "u9", "personal_k": 2}).json()
        self.assertEqual(len(body["evidence"]["chunks"]), 2)
        self.assertTrue(body["drafts"][0]["evidence_chunk_ids"])
        bad = self.client.post("/materials", data={"user_id": "u9"}, files={"file": ("x.txt", b"hello", "text/plain")})
        self.assertEqual(bad.status_code, 415)

    def test_validation(self):
        self.assertEqual(self.client.post("/draft", json={"idea": "short"}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
