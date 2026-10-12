import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "ingest"))
sys.path.insert(0, os.path.join(ROOT, "src", "retrieve"))

import pipeline  # noqa: E402
from embedder import HashEmbedder, collection_name  # noqa: E402
from knn import knn_feature  # noqa: E402


def mk(i, author="a", day=1, text=None, **kw):
    base = {"id": f"p{i}", "author": author, "created_at": f"2026-09-{day:02d}T12:00:00+00:00",
            "text": text or f"original post number {i}", "lang": "en",
            "likes": 10, "reposts": 0, "replies": 0, "quotes": 0}
    base.update(kw)
    return base


class CleanTests(unittest.TestCase):
    def test_drops_and_keeps(self):
        raw = [mk(1), mk(2, is_retweet=True), mk(3, is_reply=True), mk(4, lang="es"),
               mk(5, text="   "), mk(6, text="original post number 1"), mk(7, is_quote=True)]
        kept, stats = pipeline.clean_posts(raw)
        self.assertEqual([p["id"] for p in kept], ["p1", "p7"])
        self.assertEqual(stats["retweet"], 1)
        self.assertEqual(stats["reply"], 1)
        self.assertEqual(stats["non_english"], 1)
        self.assertEqual(stats["empty"], 1)
        self.assertEqual(stats["duplicate"], 1)

    def test_rt_prefix_dropped(self):
        kept, stats = pipeline.clean_posts([mk(1, text="RT @x: hello")])
        self.assertEqual(kept, [])
        self.assertEqual(stats["retweet"], 1)


class LabelTests(unittest.TestCase):
    def test_residual_label(self):
        posts = [mk(i, day=i, likes=l) for i, l in [(1, 10), (2, 10), (3, 10), (4, 100)]]
        pipeline.add_engagement(posts)
        pipeline.add_labels(posts)
        self.assertIsNone(posts[0]["y"])          # no history
        self.assertIsNone(posts[2]["y"])          # only 2 earlier posts
        self.assertAlmostEqual(posts[3]["y"], math.log1p(100) - math.log1p(10))

    def test_window_excludes_old_posts(self):
        posts = [mk(1, day=1, likes=1000), mk(2, day=2, likes=1000), mk(3, day=3, likes=1000)]
        posts.append(mk(4, author="a", day=30, likes=10))
        posts[-1]["created_at"] = "2026-10-20T12:00:00+00:00"  # >30 days after the others
        pipeline.add_engagement(posts)
        pipeline.add_labels(posts)
        self.assertIsNone(posts[-1]["y"])


class ChunkTests(unittest.TestCase):
    def test_short_post_is_one_chunk(self):
        self.assertEqual(pipeline.chunk_post(mk(1)), [("p1:0", "original post number 1")])

    def test_long_post_is_split(self):
        text = " ".join(["word"] * 1000)
        chunks = pipeline.chunk_post(mk(1, text=text), max_chars=500)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c[1]) <= 500 for c in chunks))
        self.assertEqual(" ".join(c[1] for c in chunks), text)


class EmbedderTests(unittest.TestCase):
    def test_hash_embedder(self):
        e = HashEmbedder()
        a, b, c = e.embed_documents(["llm judge reliability", "llm judge reliability today", "cats and dogs"])
        norm = math.sqrt(sum(x * x for x in a))
        self.assertAlmostEqual(norm, 1.0)
        dot = lambda u, v: sum(x * y for x, y in zip(u, v))
        self.assertGreater(dot(a, b), dot(a, c))
        self.assertEqual(a, e.embed_queries(["llm judge reliability"])[0])

    def test_collection_name(self):
        self.assertEqual(collection_name("Qwen/Qwen3-Embedding-0.6B"), "peer_posts__qwen_qwen3_embedding_0_6b")


class KnnTests(unittest.TestCase):
    def test_weighted_mean(self):
        feat, n = knn_feature([(1.0, 1.0), (0.5, -1.0), (0.9, None)])
        self.assertEqual(n, 2)
        self.assertAlmostEqual(feat, (1.0 * 1.0 + 0.5 * -1.0) / 1.5)

    def test_empty(self):
        self.assertEqual(knn_feature([]), (None, 0))

    def test_top_k_only(self):
        feat, n = knn_feature([(0.9, 1.0), (0.1, 5.0)], k=1)
        self.assertEqual((feat, n), (1.0, 1))


class SampleDataTests(unittest.TestCase):
    def test_sample_file_pipeline(self):
        path = os.path.join(ROOT, "data", "sample", "sample_posts.jsonl")
        raw = pipeline.load_jsonl(path)
        kept, stats = pipeline.clean_posts(raw)
        pipeline.add_engagement(kept)
        pipeline.add_labels(kept)
        self.assertEqual((stats["retweet"], stats["reply"], stats["non_english"], stats["duplicate"]), (1, 1, 1, 1))
        self.assertGreater(sum(1 for p in kept if p["y"] is not None), 30)
        meta = pipeline.make_metadata(kept[-1], 0, "sample-v0")
        self.assertTrue(all(isinstance(v, (str, int, float, bool)) for v in meta.values()))


if __name__ == "__main__":
    unittest.main()
