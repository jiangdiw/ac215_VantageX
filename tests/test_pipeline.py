"""Tests for the pure functions of src/ingest and src/retrieve: cleaning, labels, chunks, embedder and knn(x).

Contains Unit tests (one function at a time) and one Integration test (the cleaning and labelling path on the
committed sample file).

Run from the repo root:  python3 -m unittest tests.test_pipeline -v
"""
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
    """A raw English post dict with id p<i> dated 2026-09-<day>; `kw` overrides or adds fields."""
    base = {"id": f"p{i}", "author": author, "created_at": f"2026-09-{day:02d}T12:00:00+00:00",
            "text": text or f"original post number {i}", "lang": "en",
            "likes": 10, "reposts": 0, "replies": 0, "quotes": 0}
    base.update(kw)
    return base


class CleanTests(unittest.TestCase):
    """Unit tests for pipeline.clean_posts."""

    def test_drops_and_keeps(self):
        """Unit test: clean_posts keeps originals and quotes, drops the rest, and counts each drop reason.

        Input: seven posts. Post 1 is an original, post 2 a retweet, post 3 a reply, post 4 Spanish,
        post 5 whitespace only, post 6 a duplicate of post 1's text, and post 7 a quote.

        Checks: only posts p1 and p7 are kept, and stats count one each for retweet, reply,
        non_english, empty and duplicate.

        Why: cleaning decides what enters the index. The counts show how much was removed and why.
        """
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
        """Unit test: clean_posts treats a text starting with 'RT @' as a retweet even without the retweet flag.

        Input: one post whose text is 'RT @x: hello' and whose retweet flag is not set.

        Checks: nothing is kept and stats['retweet'] is 1.

        Why: some retweets arrive as plain text. Without this check they would be indexed as
        original posts.
        """
        kept, stats = pipeline.clean_posts([mk(1, text="RT @x: hello")])
        self.assertEqual(kept, [])
        self.assertEqual(stats["retweet"], 1)


class LabelTests(unittest.TestCase):
    """Unit tests for the engagement label (add_engagement + add_labels)."""

    def test_residual_label(self):
        """Unit test: add_labels sets the label to the post's log-likes minus the author's usual log-likes.

        Input: four posts by one author with 10, 10, 10 and 100 likes.

        Checks: post 1 has no label (no history), post 3 has no label (only two earlier posts), and
        post 4 has the label log(1 + 100) minus log(1 + 10). The author's usual is the earlier
        posts' log-likes, which are all log(1 + 10) here.

        Why: this label is the training target and the 'x times usual' figure. Requiring three
        earlier posts keeps the usual from being based on too little history.
        """
        posts = [mk(i, day=i, likes=l) for i, l in [(1, 10), (2, 10), (3, 10), (4, 100)]]
        pipeline.add_engagement(posts)
        pipeline.add_labels(posts)
        self.assertIsNone(posts[0]["y"])          # no history
        self.assertIsNone(posts[2]["y"])          # only 2 earlier posts
        self.assertAlmostEqual(posts[3]["y"], math.log1p(100) - math.log1p(10))

    def test_window_excludes_old_posts(self):
        """Unit test: add_labels uses only the 30 days before a post as history, so older posts do not count.

        Input: three posts dated 2026-09-01 to 2026-09-03 with 1000 likes each, and a fourth dated
        2026-10-20 with 10 likes, all by one author.

        Checks: the fourth post has no label, because the earlier posts are more than 30 days before
        it.

        Why: an old average should not judge a new post. This keeps the label about recent
        behaviour.
        """
        posts = [mk(1, day=1, likes=1000), mk(2, day=2, likes=1000), mk(3, day=3, likes=1000)]
        posts.append(mk(4, author="a", day=30, likes=10))
        posts[-1]["created_at"] = "2026-10-20T12:00:00+00:00"  # >30 days after the others
        pipeline.add_engagement(posts)
        pipeline.add_labels(posts)
        self.assertIsNone(posts[-1]["y"])


class ChunkTests(unittest.TestCase):
    """Unit tests for pipeline.chunk_post."""

    def test_short_post_is_one_chunk(self):
        """Unit test: chunk_post returns a short post as one chunk with the id '<post id>:0'.

        Input: post p1 with the text 'original post number 1', which is well under the length limit.

        Checks: chunk_post returns exactly one chunk, with id 'p1:0' and the full text.

        Why: most posts are short. The '<post id>:<index>' format is how each chunk is identified in
        the index.
        """
        self.assertEqual(pipeline.chunk_post(mk(1)), [("p1:0", "original post number 1")])

    def test_long_post_is_split(self):
        """Unit test: chunk_post splits a long post into chunks within the limit without losing any text.

        Input: 1000 copies of the word 'word', separated by spaces, split with a limit of 500
        characters.

        Checks: there is more than one chunk, every chunk is at most 500 characters, and joining the
        chunks with spaces gives back the original text exactly.

        Why: the embedder has a length limit, so long posts must be split. Nothing may be lost or
        duplicated in the split.
        """
        text = " ".join(["word"] * 1000)
        chunks = pipeline.chunk_post(mk(1, text=text), max_chars=500)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c[1]) <= 500 for c in chunks))
        self.assertEqual(" ".join(c[1] for c in chunks), text)


class EmbedderTests(unittest.TestCase):
    """Unit tests for HashEmbedder and collection_name."""

    def test_hash_embedder(self):
        """Unit test: HashEmbedder returns unit-length vectors and keeps similar texts closer than unrelated ones.

        Input: three texts. Two are about LLM judge reliability, one about cats and dogs.

        Checks: each vector has length 1. The two related texts have a higher dot product than the
        related text and the unrelated one. A query embeds to the same vector as the same text
        embedded as a document.

        Why: the rest of the pipeline assumes unit vectors and the same embedding for queries and
        documents. This checks the stand-in embedder used in tests behaves that way.
        """
        e = HashEmbedder()
        a, b, c = e.embed_documents(["llm judge reliability", "llm judge reliability today", "cats and dogs"])
        norm = math.sqrt(sum(x * x for x in a))
        self.assertAlmostEqual(norm, 1.0)
        dot = lambda u, v: sum(x * y for x, y in zip(u, v))
        self.assertGreater(dot(a, b), dot(a, c))
        self.assertEqual(a, e.embed_queries(["llm judge reliability"])[0])

    def test_collection_name(self):
        """Unit test: collection_name builds the Chroma collection name from the embedding model name.

        Input: the model name 'Qwen/Qwen3-Embedding-0.6B'.

        Checks: the collection name is 'peer_posts__qwen_qwen3_embedding_0_6b'.

        Why: the name must be stable and valid for Chroma. If it changed, the app would search an
        empty collection and return nothing.
        """
        self.assertEqual(collection_name("Qwen/Qwen3-Embedding-0.6B"), "peer_posts__qwen_qwen3_embedding_0_6b")


class KnnTests(unittest.TestCase):
    """Unit tests for knn_feature."""

    def test_weighted_mean(self):
        """Unit test: knn_feature averages neighbour labels weighted by similarity and skips unlabeled neighbours.

        Input: three neighbours: (similarity 1.0, label 1.0), (similarity 0.5, label -1.0) and
        (similarity 0.9, no label).

        Checks: the count is 2, and the value is (1.0 x 1.0 + 0.5 x -1.0) divided by (1.0 + 0.5).

        Why: this is the 'how similar posts did' number in the UI. It must give closer matches more
        weight and ignore posts that have no label.
        """
        feat, n = knn_feature([(1.0, 1.0), (0.5, -1.0), (0.9, None)])
        self.assertEqual(n, 2)
        self.assertAlmostEqual(feat, (1.0 * 1.0 + 0.5 * -1.0) / 1.5)

    def test_empty(self):
        """Unit test: knn_feature returns no value instead of zero when there are no neighbours.

        Input: an empty list of neighbours.

        Checks: the result is (None, 0).

        Why: with no similar posts the UI must show nothing. A zero would look like a neutral
        result.
        """
        self.assertEqual(knn_feature([]), (None, 0))

    def test_top_k_only(self):
        """Unit test: knn_feature uses only the k most similar neighbours.

        Input: two neighbours, (similarity 0.9, label 1.0) and (similarity 0.1, label 5.0), with k =
        1.

        Checks: the value is 1.0 and the count is 1.

        Why: a distant neighbour would pull the average away from the closest posts. Limiting to k
        keeps the value about the best matches.
        """
        feat, n = knn_feature([(0.9, 1.0), (0.1, 5.0)], k=1)
        self.assertEqual((feat, n), (1.0, 1))


class SampleDataTests(unittest.TestCase):
    """Integration test: the real cleaning and labelling functions together on the sample file."""

    def test_sample_file_pipeline(self):
        """Integration test: Loading, cleaning, labelling and metadata building run together on the committed sample file.

        Input: data/sample/sample_posts.jsonl, a synthetic file of posts.

        Checks: the sample has exactly one retweet, one reply, one non-English post and one
        duplicate. More than 30 posts get a label. The metadata built for the last kept post has
        only str, int, float or bool values.

        Why: this is an end-to-end check on realistic data that needs no network and no real
        snapshot. Chroma metadata must be simple types, so the last check guards that.
        """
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
