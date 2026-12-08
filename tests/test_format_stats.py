"""Tests for src/ingest/format_stats.py: the per-format aggregates behind the overview's format card.

Synthetic posts only. Run from the repo root:  python3 -m unittest tests.test_format_stats -v
"""
import json
import math
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "ingest"))

import format_stats  # noqa: E402


def mk(i, author="a", day=1, likes=10, **kw):
    """A cleaned-looking English post p<i> by `author` on 2026-09-<day> with `likes`; `kw` adds format fields."""
    base = {"id": f"p{i}", "author": author, "created_at": f"2026-09-{day:02d}T12:00:00+00:00",
            "text": f"synthetic post {i}", "lang": "en", "likes": likes, "reposts": 0, "replies": 0, "quotes": 0}
    base.update(kw)
    return base


class TestPostFormat(unittest.TestCase):
    """Unit tests for format_stats.post_format."""

    def test_one_format_per_post(self):
        """Unit test: post_format puts each post in exactly one format, quote first, then video, image, link, text.

        Why: a post with a link and an image must not count twice, and the order must match the card's legend.
        """
        self.assertEqual(format_stats.post_format({"is_quote": True, "media_type": "mixed"}), "Quote post")
        self.assertEqual(format_stats.post_format({"media_type": "video", "has_link": True}), "Video")
        self.assertEqual(format_stats.post_format({"media_type": "photo"}), "Image")
        self.assertEqual(format_stats.post_format({"media_type": "none", "has_link": True}), "Link")
        self.assertEqual(format_stats.post_format({}), "Text only")


class TestBuild(unittest.TestCase):
    """Unit and integration tests for format_stats.format_rows, build and main."""

    def test_rows_use_labels_only(self):
        """Unit test: format_rows reports exp(median y) and the share above usual, skipping unlabelled posts.

        Input: two labelled image posts (y = log 2 and 0), one labelled text post (y = -log 2), one unlabelled video.

        Why: the card's 1x line is the author's usual; posts without enough history have no usual and must not count.
        """
        posts = [{"media_type": "photo", "y": math.log(2)}, {"media_type": "photo", "y": 0.0},
                 {"y": -math.log(2)}, {"media_type": "video", "y": None}]
        rows = format_stats.format_rows(posts)
        self.assertEqual([r["format"] for r in rows], ["Image", "Text only"])
        self.assertAlmostEqual(rows[0]["median_ratio"], math.sqrt(2), places=3)
        self.assertEqual(rows[0]["share_above"], 0.5)
        self.assertEqual(rows[1]["median_ratio"], 0.5)

    def test_end_to_end_without_text(self):
        """Integration test: main cleans, labels and aggregates a small jsonl file and writes no post text.

        Input: one author, three text posts with 10 likes, then an image post with 30 likes (3x usual by log(1+E)).

        Why: the output is committed to the web app, so it must hold aggregates only and the right counts.
        """
        raw = [mk(1, day=1), mk(2, day=2), mk(3, day=3), mk(4, day=4, likes=30, media_type="photo", has_media=True)]
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "posts_flat.jsonl"), os.path.join(d, "out.json")
            with open(src, "w") as f:
                f.write("\n".join(json.dumps(p) for p in raw))
            format_stats.main([src, "--data-version", "snap-test", "-o", out])
            with open(out) as f:
                text = f.read()
        doc = json.loads(text)
        self.assertEqual(doc["data_version"], "snap-test")
        self.assertEqual((doc["posts_kept"], doc["posts_labeled"], doc["authors"]), (4, 1, 1))
        self.assertEqual(doc["rows"][0]["format"], "Image")
        self.assertAlmostEqual(doc["rows"][0]["median_ratio"], 31 / 11, places=2)
        self.assertNotIn("synthetic post", text)


if __name__ == "__main__":
    unittest.main()
