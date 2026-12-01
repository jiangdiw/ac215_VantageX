"""Tests for the two MS2 container entry points, src/ingest/ingest.py and src/retrieve/retrieve.py, and for the
duplicated embedder module.

test_pipeline.py covers the pure functions (cleaning, labels, chunks, knn). These tests run each container's main()
end to end on the synthetic sample file: ingest writes every chunk into Chroma and an ingest report; retrieve reads
them back and writes the retrieval example with the knn(x) feature.

The real `chromadb` client is replaced by a small in-memory fake (FakeChroma below), so the tests need only the
standard library, like the rest of the repo-level tests. Embeddings come from the hashing "stub" embedder.

Contains Isolation tests (ingest.main() / retrieve.main() against FakeChroma) and Unit tests (connect(), short()
and the embedder copies).

Run from the repo root:  python3 -m unittest tests.test_ingest_retrieve -v
"""
import importlib.util
import io
import json
import math
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INGEST_DIR = os.path.join(ROOT, "src", "ingest")
RETRIEVE_DIR = os.path.join(ROOT, "src", "retrieve")
SAMPLE = os.path.join(ROOT, "data", "sample", "sample_posts.jsonl")
sys.path.insert(0, INGEST_DIR)
sys.path.insert(0, RETRIEVE_DIR)


# ---------------------------------------------------------------- fake Chroma ----------------------------------------

def _matches(meta, where):
    """Evaluate the subset of Chroma's `where` filter that retrieve.py uses: $and, equality, $gte and $lt."""
    if where is None:
        return True
    if "$and" in where:
        return all(_matches(meta, w) for w in where["$and"])
    (field, cond), = where.items()
    value = meta.get(field)
    if isinstance(cond, dict):
        if value is None:
            return False
        return all({"$gte": value >= ref, "$lt": value < ref}[op] for op, ref in cond.items())
    return value == cond


class FakeCollection:
    """In-memory stand-in for a Chroma collection with cosine distance (the space the real index is created with)."""

    def __init__(self):
        """Start empty; rows are id -> (embedding, document, metadata)."""
        self.rows = {}

    def upsert(self, ids, embeddings, documents, metadatas):
        """Insert or replace rows by id, like Chroma's upsert."""
        for i, e, d, m in zip(ids, embeddings, documents, metadatas):
            self.rows[i] = (e, d, m)

    def count(self):
        """Number of stored vectors."""
        return len(self.rows)

    def query(self, query_embeddings, n_results, where=None):
        """Return the n nearest rows to the first query vector, in Chroma's nested-list result layout."""
        q = query_embeddings[0]

        def cos_dist(v):
            """Cosine distance 1 - cos(q, v)."""
            dot = sum(a * b for a, b in zip(q, v))
            norm = math.sqrt(sum(a * a for a in q)) * math.sqrt(sum(b * b for b in v)) or 1.0
            return 1.0 - dot / norm

        hits = sorted(((cos_dist(e), d, m) for e, d, m in self.rows.values() if _matches(m, where)), key=lambda h: h[0])
        hits = hits[:n_results]
        return {"distances": [[h[0] for h in hits]], "documents": [[h[1] for h in hits]], "metadatas": [[h[2] for h in hits]]}


class FakeChroma:
    """Replaces the `chromadb` module: one shared server state, HttpClient() connects to it.

    `refuse` makes the first N connection attempts fail, to test the containers' wait-for-Chroma loop.
    """

    def __init__(self, refuse=0):
        """Create an empty fake server; the first `refuse` heartbeats raise ConnectionError."""
        self.collections = {}
        self.refuse = refuse
        self.deleted = []

    def module(self):
        """A module object exposing HttpClient, to put into sys.modules['chromadb']."""
        return types.SimpleNamespace(HttpClient=lambda host, port: self)

    def heartbeat(self):
        """Fail while `refuse` > 0, then answer like a running server."""
        if self.refuse > 0:
            self.refuse -= 1
            raise ConnectionError("Connection refused")
        return 1

    def get_or_create_collection(self, name, metadata=None):
        """Return the named collection, creating it if needed."""
        return self.collections.setdefault(name, FakeCollection())

    def get_collection(self, name):
        """Return the named collection; raise like Chroma when it does not exist."""
        if name not in self.collections:
            raise ValueError(f"Collection {name} does not exist.")
        return self.collections[name]

    def delete_collection(self, name):
        """Drop the named collection; raise like Chroma when it does not exist."""
        if name not in self.collections:
            raise ValueError(f"Collection {name} does not exist.")
        del self.collections[name]
        self.deleted.append(name)


def load_entry_point(name, fake):
    """Import src/ingest/ingest.py or src/retrieve/retrieve.py fresh, with `chromadb` replaced by the fake."""
    with mock.patch.dict(sys.modules, {"chromadb": fake.module()}):
        sys.modules.pop(name, None)
        return importlib.import_module(name)


def run_quietly(fn):
    """Call fn() and return everything it printed (the containers log to stdout)."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn()
    return buf.getvalue()


# ---------------------------------------------------------------- tests ----------------------------------------------

class IngestMainTests(unittest.TestCase):
    """Isolation tests of ingest.main() (sample file -> clean -> label -> chunk -> embed -> Chroma, plus the ingest report)
    and a Unit test of ingest.connect()."""

    def setUp(self):
        """A fresh fake Chroma server and a temporary output folder per test."""
        self.fake = FakeChroma()
        self.out = tempfile.mkdtemp()
        self.env = {"CHROMA_HOST": "chroma", "CHROMA_PORT": "8000", "EMBED_MODEL": "stub", "DATA_PATH": SAMPLE,
                    "DATA_VERSION": "sample-test", "OUTPUT_DIR": self.out, "BATCH_SIZE": "7"}

    def ingest(self, **extra_env):
        """Run ingest.main() with the test environment (plus overrides) and return the written report."""
        ingest = load_entry_point("ingest", self.fake)
        with mock.patch.dict(os.environ, {**self.env, **extra_env}):
            run_quietly(ingest.main)
        with open(os.path.join(self.out, "ingest_report.json")) as f:
            return json.load(f)

    def test_writes_every_chunk_and_a_matching_report(self):
        """Isolation test: ingest.main() writes every chunk into a fake Chroma and an ingest report that matches the index.
        Chunks are upserted in batches of BATCH_SIZE into the model's collection; the report's counts, data version and SHA-256 must match
        what was indexed.

        Why: the report is the provenance record of a data version (which file, which hash, how many vectors);
        if it disagreed with the index, retrieval results could not be traced back to their data.
        """
        report = self.ingest()
        col = self.fake.collections["peer_posts__stub"]
        self.assertEqual(report["collection"], "peer_posts__stub")
        self.assertEqual(report["collection_count"], col.count())
        self.assertEqual(report["chunks"], col.count())
        self.assertGreater(col.count(), 50)  # 60 synthetic posts minus the 4 the cleaning step drops, some chunked
        self.assertEqual(report["data_version"], "sample-test")
        self.assertEqual(len(report["data_sha256"]), 64)
        self.assertEqual(report["cleaning"]["duplicate"], 1)
        metas = [m for _, _, m in col.rows.values()]
        self.assertTrue(all(m["data_version"] == "sample-test" for m in metas))
        self.assertEqual(sum(1 for m in metas if m.get("has_label")) > 0, report["posts_with_label"] > 0)

    def test_running_twice_does_not_duplicate_vectors(self):
        """Isolation test: Running ingest.main() twice on the same file leaves the same number of vectors.

        Why: the ingest job is re-run when a container restarts; it must be idempotent, not double the index.
        """
        first = self.ingest()["collection_count"]
        second = self.ingest()["collection_count"]
        self.assertEqual(first, second)

    def test_reset_collection_drops_old_vectors_first(self):
        """Isolation test: With RESET_COLLECTION=1, ingest.main() deletes the old collection first, so stale vectors disappear.

        Why: when the account list changes, posts from removed accounts must leave the index, not linger forever.
        """
        stale = self.fake.get_or_create_collection("peer_posts__stub")
        stale.upsert(ids=["old:0"], embeddings=[[1.0]], documents=["old post"], metadatas=[{"data_version": "old"}])
        self.ingest(RESET_COLLECTION="1")
        self.assertEqual(self.fake.deleted, ["peer_posts__stub"])
        self.assertNotIn("old:0", self.fake.collections["peer_posts__stub"].rows)

    def test_reset_collection_on_an_empty_server_is_not_an_error(self):
        """Isolation test: RESET_COLLECTION=1 on a server without the collection logs "nothing to drop" and still loads the data.

        Why: the very first load of a new environment also uses the reset flag; it must not crash there.
        """
        report = self.ingest(RESET_COLLECTION="1")
        self.assertEqual(self.fake.deleted, [])
        self.assertGreater(report["collection_count"], 0)

    def test_connect_waits_for_chroma_then_gives_up(self):
        """Unit test: ingest.connect() retries while a fake Chroma refuses connections and exits naming host and port after the last retry.

        Why: in docker compose Chroma starts at the same time as ingest; waiting avoids a race, and a clear exit
        message points at a wrong CHROMA_HOST instead of hanging.
        """
        ingest = load_entry_point("ingest", self.fake)
        self.fake.refuse = 2
        with mock.patch.object(ingest, "chromadb", self.fake.module()):
            self.assertIs(run_quietly_return(lambda: ingest.connect("chroma", 8000, retries=3, delay=0)), self.fake)
            self.fake.refuse = 5
            with self.assertRaisesRegex(SystemExit, "could not reach Chroma at chroma:8000"):
                run_quietly(lambda: ingest.connect("chroma", 8000, retries=2, delay=0))


def run_quietly_return(fn):
    """Call fn() with stdout captured and return its result."""
    with redirect_stdout(io.StringIO()):
        return fn()


class RetrieveMainTests(unittest.TestCase):
    """Isolation tests of retrieve.main() (query -> top-k similar posts + knn(x) feature -> retrieval_example.md)
    and Unit tests of short() and retrieve.connect()."""

    @classmethod
    def setUpClass(cls):
        """Build the index once with the real ingest entry point on the sample file (stub embeddings)."""
        cls.fake = FakeChroma()
        cls.out = tempfile.mkdtemp()
        env = {"EMBED_MODEL": "stub", "DATA_PATH": SAMPLE, "DATA_VERSION": "sample-test", "OUTPUT_DIR": cls.out}
        ingest = load_entry_point("ingest", cls.fake)
        with mock.patch.dict(os.environ, env):
            run_quietly(ingest.main)
        with open(SAMPLE) as f:
            cls.last_post = max(datetime.fromisoformat(json.loads(line)["created_at"]) for line in f if line.strip())

    def retrieve(self, *argv):
        """Run retrieve.main() with the given command-line arguments; return (printed log, written markdown report)."""
        retrieve = load_entry_point("retrieve", self.fake)
        env = {"EMBED_MODEL": "stub", "OUTPUT_DIR": self.out}
        with mock.patch.dict(os.environ, env), mock.patch.object(sys, "argv", ["retrieve.py", *argv]):
            log = run_quietly(retrieve.main)
        with open(os.path.join(self.out, "retrieval_example.md")) as f:
            return log, f.read()

    def test_report_lists_top_k_posts_and_a_knn_value(self):
        """Isolation test: retrieve.main() writes a report with k posts, most similar first, and a numeric knn(x) value.
        knn(x) is computed from labeled posts in the 30 days before --asof; the index is a fake Chroma filled by ingest.main().

        Why: this report is the MS2 retrieval deliverable; it checks that query embedding, top-k search, the
        time-window filter and the knn feature work together on the indexed data.
        """
        asof = (self.last_post + timedelta(days=1)).isoformat()
        log, report = self.retrieve("--query", "retrieval-augmented generation", "--k", "3", "--asof", asof)
        rows = [line for line in report.splitlines() if line.startswith("| ") and line[2].isdigit()]
        self.assertEqual(len(rows), 3)
        sims = [float(r.split("|")[2]) for r in rows]
        self.assertEqual(sims, sorted(sims, reverse=True))
        self.assertIn("from ", report.split("## knn(x) feature")[1])  # "+0.123 (from N similar posts)"
        self.assertIn("wrote", log)

    def test_knn_is_na_when_no_labeled_posts_are_in_the_window(self):
        """Isolation test: retrieve.main() reports knn(x) as "n/a" when no labeled post falls in the 30-day window.
        --asof is set long before the sample data.

        Why: knn(x) must never be computed from posts outside the window (that would leak future information);
        an empty window has to be reported, not filled with 0.
        """
        _, report = self.retrieve("--query", "LLM evaluation", "--k", "2", "--asof", "2020-01-01T00:00:00+00:00")
        self.assertIn("n/a (no labeled neighbors in window)", report)

    def test_long_post_text_is_shortened_in_the_table(self):
        """Unit test: short() collapses whitespace and cuts text longer than n characters with an ellipsis.

        Why: posts are shown one per table row; long text would break the markdown table.
        """
        retrieve = load_entry_point("retrieve", self.fake)
        self.assertEqual(retrieve.short("a  b\nc"), "a b c")
        cut = retrieve.short("x" * 200, n=10)
        self.assertEqual((len(cut), cut[-1]), (10, "…"))

    def test_connect_waits_for_chroma_then_gives_up(self):
        """Unit test: retrieve.connect() retries while a fake Chroma refuses connections and exits with a message after the last retry.

        Why: same startup race as ingest in docker compose; the retrieval container must wait, then fail clearly.
        """
        fake = FakeChroma(refuse=1)
        retrieve = load_entry_point("retrieve", fake)
        self.assertIs(run_quietly_return(lambda: retrieve.connect("chroma", 8000, retries=2, delay=0)), fake)
        fake.refuse = 5
        with self.assertRaisesRegex(SystemExit, "could not reach Chroma"):
            run_quietly(lambda: retrieve.connect("chroma", 8000, retries=2, delay=0))


class EmbedderCopyTests(unittest.TestCase):
    """Unit tests: embedder.py exists in src/ingest, src/retrieve and src/api/app so each container is self-contained."""

    @staticmethod
    def load(path, name):
        """Import one copy of embedder.py from its file path under a distinct module name."""
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_all_copies_are_identical(self):
        """Unit test: The three copies of embedder.py have byte-identical contents.

        Why: ingest embeds the posts and retrieve/the API embed the queries; if the copies drifted, queries and
        documents would land in different vector spaces and search would silently return wrong posts.
        """
        paths = [os.path.join(INGEST_DIR, "embedder.py"), os.path.join(RETRIEVE_DIR, "embedder.py"),
                 os.path.join(ROOT, "src", "api", "app", "embedder.py")]
        contents = []
        for p in paths:
            with open(p, "rb") as f:
                contents.append(f.read())
        self.assertEqual(len(set(contents)), 1, "run `make sync-embedder` after editing src/ingest/embedder.py")

    def test_ingest_copy_stub_and_collection_name(self):
        """Unit test: The ingest copy's stub embedder returns unit-length vectors and collection_name() slugs the model name.

        Why: ingest is the side that writes vectors; it must use the same stub embedder and the same collection name
        rule as the readers.
        """
        emb = self.load(os.path.join(INGEST_DIR, "embedder.py"), "ingest_embedder")
        vec = emb.get_embedder("stub").embed_documents(["LLM judges disagree"])[0]
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in vec)), 1.0)
        self.assertEqual(emb.collection_name("Qwen/Qwen3-Embedding-0.6B"), "peer_posts__qwen_qwen3_embedding_0_6b")

    def test_sentence_transformer_uses_query_prompt_only_for_queries(self):
        """Unit test: SentenceTransformerEmbedder normalizes embeddings and uses the query prompt only for queries.
        prompt_name="query" is passed only for queries and only when the model defines a query prompt (as Qwen3-Embedding does); a fake
        model replaces the real download.

        Why: Qwen3-Embedding expects an instruction prefix on queries but not on documents; mixing them up lowers
        search quality without any error. A fake model replaces the real (1 GB) download.
        """
        calls = []

        class FakeModel:
            """Records encode() calls; `prompts` mimics a model that defines a query instruction."""

            def __init__(self, name, prompts):
                """Store the model name and its prompt table."""
                self.name, self.prompts = name, prompts

            def encode(self, texts, **kwargs):
                """Record the keyword arguments and return one 2-d vector per text."""
                calls.append(kwargs)
                return types.SimpleNamespace(tolist=lambda: [[1.0, 0.0] for _ in texts])

        emb = self.load(os.path.join(INGEST_DIR, "embedder.py"), "ingest_embedder_st")
        for prompts, expect_prompt in (({"query": "Instruct: ..."}, True), ({}, False)):
            calls.clear()
            fake_st = types.SimpleNamespace(SentenceTransformer=lambda name, p=prompts: FakeModel(name, p))
            with mock.patch.dict(sys.modules, {"sentence_transformers": fake_st}):
                model = emb.get_embedder("Qwen/Qwen3-Embedding-0.6B")
            self.assertEqual(model.embed_documents(["a doc"]), [[1.0, 0.0]])
            self.assertEqual(model.embed_queries(["a query"]), [[1.0, 0.0]])
            self.assertNotIn("prompt_name", calls[0])
            self.assertTrue(all(c["normalize_embeddings"] for c in calls))
            self.assertEqual(calls[1].get("prompt_name") == "query", expect_prompt)


if __name__ == "__main__":
    unittest.main()
