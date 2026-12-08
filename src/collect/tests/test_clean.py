import tempfile
import unittest
from datetime import date

from collect import clean, common, freeze
from collect.storage import LocalStore


def post(item_id, text, query="llm", langs=None, source="bluesky", observed="2026-11-01T03:00:00Z"):
    """Build a Bluesky-style post item with the given id, text, query, language tags, source and observed time."""
    return common.make_item(source=source, kind="post", item_id=item_id, title="", text=text, url="u",
                            created_at="2026-10-30T00:00:00Z", observed_at=observed, metrics={"likes": 1},
                            extra={"langs": langs} if langs else {}, query=query)


class LanguageTests(unittest.TestCase):
    """Unit tests of the language detection used by the freeze-time cleaning (clean.detect_language / clean.language_of)."""
    def test_detects_samples(self):
        """Unit test: detect_language labels sample posts in seven languages correctly and a bare URL as "unknown".
        The sample languages are en, es, pt, ja, zh, ko and de.
        Why: the frozen data keeps only English Bluesky/GitHub rows, so a wrong label silently drops or keeps posts.
        """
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
        """Unit test: language_of falls back to the author's declared langs when the text is too short to detect.
        For "ok" it maps langs "pt-BR" to "pt", and returns "unknown" when no langs are declared.
        Why: short posts would otherwise all be "unknown"; the declared Bluesky language is the best remaining evidence.
        """
        self.assertEqual(clean.language_of(post("1", "ok", langs=["en"])), "en")
        self.assertEqual(clean.language_of(post("2", "ok", langs=["pt-BR"])), "pt")
        self.assertEqual(clean.language_of(post("3", "ok")), "unknown")


class RelevanceTests(unittest.TestCase):
    """Unit tests of the off-topic filter clean.is_on_topic for posts found through ambiguous search terms (Llama, Gemini, GPT, ...)."""
    def test_ambiguous_terms_need_context(self):
        """Unit test: is_on_topic keeps a post found only by an ambiguous term only if it has an AI context word.
        The zoo llama, Gemini horoscope and GPT enzyme posts are dropped.
        Why: guards against polluting trend counts with posts about animals, star signs or liver tests.
        """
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
        """Unit test: is_on_topic keeps a post found by a term not in config.AMBIGUOUS_TERMS ("llm") whatever its text says.
        Why: the context-word check must only apply to ambiguous terms, not throw away clear matches.
        """
        self.assertTrue(clean.is_on_topic(post("x", "anything at all", query="llm")))

    def test_row_found_by_several_queries_stays_if_any_is_clear(self):
        """Unit test: is_on_topic keeps a row whose merged `queries` include "llm" even if its text fails the "Llama" check.
        Why: after the freeze merges observations a row can have several queries; one clear match is enough to keep it.
        """
        row = post("x", "the llama was eating", query="Llama")
        row["queries"] = ["Llama", "llm"]
        self.assertTrue(clean.is_on_topic(row))


class FilteredFreezeTests(unittest.TestCase):
    """Integration tests of freeze.freeze with cleaning on/off (real clean + LocalStore): which rows are frozen and what the manifest records."""
    def setUp(self):
        """A temp LocalStore with Bluesky backfill/daily posts (English, Spanish, off-topic, bare link) and a German HN story."""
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
        """Return the frozen rows of one source in snapshot `snap`, keyed by item_id."""
        return {r["item_id"]: r for r in self.store.iter_jsonl_gz(f"frozen/{snap}/{name}.jsonl.gz")}

    def test_filtered_version_drops_rows_and_their_history(self):
        """Integration test: a cleaned freeze drops non-English and off-topic Bluesky rows and their history, but not Hacker News rows.
        The dropped counts are recorded in the manifest's `excluded` field.
        Why: protects the English-only/on-topic rule, the audit counts in the manifest, and that only listed sources are language-filtered.
        """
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
        """Integration test: a freeze with apply_clean=False keeps every row and records that cleaning was not applied.
        The manifest says cleaning {"applied": False} and has no `excluded` field.
        Why: the --no-clean option must reproduce the unfiltered version (like 20261102) exactly.
        """
        manifest = freeze.freeze(self.store, cutoff=date(2026, 11, 1), sources=["bluesky"], apply_clean=False)
        self.assertEqual(sorted(self.rows("20261101")), ["en", "es", "link", "zoo"])
        self.assertEqual(manifest["cleaning"], {"applied": False})
        self.assertNotIn("excluded", manifest["sources"]["bluesky"])

    def test_version_name_follows_the_cutoff_not_the_filter(self):
        """Integration test: a cleaned freeze at cutoff 2026-11-08 is named "20261108" and chains to the unfiltered "20261101".
        Why: version names must depend only on the cutoff date so the snapshot chain stays predictable.
        """
        freeze.freeze(self.store, cutoff=date(2026, 11, 1), sources=["bluesky"], apply_clean=False)
        second = freeze.freeze(self.store, cutoff=date(2026, 11, 8), sources=["bluesky"])
        self.assertEqual((second["snapshot"], second["parent"]), ("20261108", "20261101"))

    def test_raw_files_are_untouched(self):
        """Integration test: freezing with cleaning leaves the raw/ file list and the raw Bluesky file's 4 rows unchanged.
        Why: cleaning is applied only to the frozen copy; raw data must stay complete so it can be re-cleaned later.
        """
        before = sorted(self.store.list("raw/"))
        freeze.freeze(self.store, cutoff=date(2026, 11, 1), sources=["bluesky"])
        self.assertEqual(sorted(self.store.list("raw/")), before)
        self.assertEqual(len(list(self.store.iter_jsonl_gz("raw/bluesky/backfill/a.jsonl.gz"))), 4)


if __name__ == "__main__":
    unittest.main()
