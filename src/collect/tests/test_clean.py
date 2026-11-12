import tempfile
import unittest
from datetime import date

from collect import clean, common, freeze
from collect.storage import LocalStore


def post(item_id, text, query="llm", langs=None, source="bluesky", observed="2026-11-01T03:00:00Z"):
    return common.make_item(source=source, kind="post", item_id=item_id, title="", text=text, url="u",
                            created_at="2026-10-30T00:00:00Z", observed_at=observed, metrics={"likes": 1},
                            extra={"langs": langs} if langs else {}, query=query)


class LanguageTests(unittest.TestCase):
    def test_detects_samples(self):
        cases = {
            "Just tried the new model and it is much faster than what we have been using for this": "en",
            "El nuevo modelo es mucho más rápido que el anterior y también es muy barato para todos": "es",
            "O novo modelo não é tão rápido como o anterior, mas é muito mais barato para você": "pt",
            "新しいモデルを試してみたけど、すごく速い": "ja",
            "这个新模型的速度比之前快了很多": "zh",
            "새로운 모델을 써봤는데 정말 빠르네요": "ko",
            "Das neue Modell ist nicht so schnell wie das alte, aber auch viel günstiger für uns": "de",
            "https://example.com/post/123": "unknown",
        }
        for text, expected in cases.items():
            self.assertEqual(clean.detect_language(text), expected, text)

    def test_declared_language_is_the_fallback(self):
        self.assertEqual(clean.language_of(post("1", "ok", langs=["en"])), "en")
        self.assertEqual(clean.language_of(post("2", "ok", langs=["pt-BR"])), "pt")
        self.assertEqual(clean.language_of(post("3", "ok")), "unknown")


class RelevanceTests(unittest.TestCase):
    def test_ambiguous_terms_need_context(self):
        off = [("Llama", "The llama at the zoo was eating hay all afternoon"),
               ("Gemini", "Gemini season is here, expect chaos and good vibes"),
               ("GPT", "My GPT enzyme level came back from the lab today")]
        on = [("Llama", "Llama 3.1 weights are out and the quantized versions run great"),
              ("Claude", "Claude Code skills are a game changer for my workflow"),
              ("Gemini", "Gemini 3 is out and Google says it beats the rest")]
        for query, text in off:
            self.assertFalse(clean.is_on_topic(post("x", text, query=query)), text)
        for query, text in on:
            self.assertTrue(clean.is_on_topic(post("x", text, query=query)), text)

    def test_unambiguous_terms_are_always_on_topic(self):
        self.assertTrue(clean.is_on_topic(post("x", "anything at all", query="llm")))

    def test_row_found_by_several_queries_stays_if_any_is_clear(self):
        row = post("x", "the llama was eating", query="Llama")
        row["queries"] = ["Llama", "llm"]
        self.assertTrue(clean.is_on_topic(row))


class FilteredFreezeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = LocalStore(self.tmp.name)
        en = "Just tried the new model and it is much faster than what we have been using for this"
        es = "El nuevo modelo es mucho más rápido que el anterior y también es muy barato para todos"
        self.store.put_jsonl_gz("raw/bluesky/backfill/a.jsonl.gz", [
            post("en", en, observed="2026-10-30T03:00:00Z"), post("es", es, observed="2026-10-30T03:00:00Z"), post("zoo", "The llama at the zoo was eating hay", query="Llama"),
            post("link", "https://example.com/x"),
        ])
        self.store.put_jsonl_gz("raw/bluesky/daily/run_date=2026-11-01/a.jsonl.gz", [
            post("es", es, observed="2026-11-01T03:00:00Z"), post("en", en, observed="2026-11-01T03:00:00Z"),
        ])
        self.store.put_jsonl_gz("raw/hackernews/backfill/a.jsonl.gz", [
            common.make_item(source="hackernews", kind="story", item_id="1", title="Neues Modell ist nicht schnell",
                             url="u", created_at="2026-10-01T00:00:00Z", observed_at="2026-11-01T00:00:00Z", query="llm")])

    def rows(self, snap, name="bluesky"):
        return {r["item_id"]: r for r in self.store.iter_jsonl_gz(f"frozen/{snap}/{name}.jsonl.gz")}

    def test_filtered_version_drops_rows_and_their_history(self):
        manifest = freeze.freeze(self.store, cutoff=date(2026, 11, 1), sources=["bluesky", "hackernews"])
        rows = self.rows("20261101")
        self.assertEqual(sorted(rows), ["en", "link"])  # unknown language is kept
        self.assertEqual(rows["en"]["lang"], "en")
        history = list(self.store.iter_jsonl_gz("frozen/20261101/bluesky.history.jsonl.gz"))
        self.assertEqual({h["key"] for h in history}, {"bluesky:post:en"})  # the Spanish post's history is gone
        info = manifest["sources"]["bluesky"]
        self.assertEqual(info["excluded"], {"non_english": 1, "off_topic": 1})
        self.assertEqual(manifest["cleaning"]["applied"], True)
        self.assertEqual(len(self.rows("20261101", "hackernews")), 1)  # other sources are not language-filtered
        self.assertNotIn("lang", self.rows("20261101", "hackernews")["1"])

    def test_no_clean_keeps_everything(self):
        manifest = freeze.freeze(self.store, cutoff=date(2026, 11, 1), sources=["bluesky"], apply_clean=False)
        self.assertEqual(sorted(self.rows("20261101")), ["en", "es", "link", "zoo"])
        self.assertEqual(manifest["cleaning"], {"applied": False})
        self.assertNotIn("excluded", manifest["sources"]["bluesky"])

    def test_version_name_follows_the_cutoff_not_the_filter(self):
        freeze.freeze(self.store, cutoff=date(2026, 11, 1), sources=["bluesky"], apply_clean=False)
        second = freeze.freeze(self.store, cutoff=date(2026, 11, 8), sources=["bluesky"])
        self.assertEqual((second["snapshot"], second["parent"]), ("20261108", "20261101"))

    def test_raw_files_are_untouched(self):
        before = sorted(self.store.list("raw/"))
        freeze.freeze(self.store, cutoff=date(2026, 11, 1), sources=["bluesky"])
        self.assertEqual(sorted(self.store.list("raw/")), before)
        self.assertEqual(len(list(self.store.iter_jsonl_gz("raw/bluesky/backfill/a.jsonl.gz"))), 4)


if __name__ == "__main__":
    unittest.main()
