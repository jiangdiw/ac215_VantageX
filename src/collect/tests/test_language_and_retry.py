"""Tests for the gaps in language detection (collect/clean.py) and the HTTP retry policy (collect/common.py).

Language detection runs on short synthetic strings in memory. The retry tests replace common.fetch with a fake
transport and common.sleep with a recorder (see tests/helpers.py), so no network is touched and nothing waits.

Run: cd src/collect && python3 -m unittest discover -b -s . -t . -p "test_*.py"
"""
from __future__ import annotations

import urllib.error
import unittest
from datetime import date
from unittest import mock

from collect import clean, common

from .helpers import HttpTestCase, ok

NON_LATIN_SAMPLES = {
    "ko": "안녕하세요 여러분 반갑습니다",
    "ru": "Привет всем друзья мои",
    "ar": "مرحبا بكم جميعا يا أصدقاء",
    "he": "שלום לכולם חברים יקרים",
    "th": "สวัสดีครับทุกคนเพื่อน",
    "hi": "नमस्ते दुनिया सबको प्यार",
    "el": "Γεια σας φίλοι μου όλοι",
}


def row(text, source="bluesky", query=None, langs=None):
    """Build a minimal cleaning-input row with the given text, source, optional search query and declared languages."""
    out = {"source": source, "title": "", "text": text, "extra": {"langs": langs} if langs else {}}
    if query:
        out["query"] = query
    return out


class LanguageDetectionTests(unittest.TestCase):
    """Unit tests of clean.detect_language and clean.judge for scripts and rules the main clean tests do not reach."""

    def test_non_latin_scripts_detected(self):
        """Unit test: text mostly in Korean, Russian, Arabic, Hebrew, Thai, Hindi and Greek gets that script's language code.
        Why: each script range must map to its own code so non-English posts are recognised and dropped at freeze time.
        """
        for code, text in NON_LATIN_SAMPLES.items():
            with self.subTest(code=code):
                self.assertEqual(clean.detect_language(text), code)

    def test_unlisted_script_is_other(self):
        """Unit test: text in a script without its own range (Armenian) is labelled "other".
        Why: unknown scripts must still count as non-Latin so they are not mistaken for English.
        """
        self.assertEqual(clean.detect_language("Բարեւ ձեզ բոլորին սիրելի ընկերներ"), "other")

    def test_judge_drops_non_latin_posts(self):
        """Unit test: judge marks a Bluesky post in each non-Latin sample language as ("<code>", "non_english").
        Why: the cleaning step, not just the detector, must leave these rows out of the frozen data.
        """
        for code, text in NON_LATIN_SAMPLES.items():
            with self.subTest(code=code):
                self.assertEqual(clean.judge(row(text)), (code, "non_english"))

    def test_accented_latin_is_other(self):
        """Unit test: Latin text with many accented letters and no English or known-language function words is "other".
        Why: Polish, Turkish and similar posts have no stop-word list but must still be recognised as non-English.
        """
        self.assertEqual(clean.detect_language("żółw ślęczy gęś łąka"), "other")

    def test_single_english_function_word_is_en(self):
        """Unit test: plain Latin text with exactly one English function word and no other-language hits is "en".
        Why: short English posts rarely have two stop words; this fallback keeps them instead of calling them unknown.
        """
        self.assertEqual(clean.detect_language("the quick brown fox jumps"), "en")

    def test_no_function_words_is_unknown(self):
        """Unit test: unaccented Latin text without any function word in any language is "unknown".
        Why: inconclusive text must defer to the declared language instead of being guessed.
        """
        self.assertEqual(clean.detect_language("lorem ipsum dolor amet"), "unknown")

    def test_fewer_than_four_words_is_unknown(self):
        """Unit test: Latin text with enough letters but fewer than four words ("transformers benchmark") is "unknown".
        Why: two or three words carry too few function words to judge the language reliably.
        """
        self.assertEqual(clean.detect_language("transformers benchmark"), "unknown")

    def test_unknown_dropped_when_not_kept(self):
        """Unit test: with KEEP_UNKNOWN_LANGUAGE off, judge drops an undeclared "unknown" post as non_english.
        Why: the config switch must really make the cleaning strict when the team turns it off.
        """
        with mock.patch.object(clean.config, "KEEP_UNKNOWN_LANGUAGE", False):
            self.assertEqual(clean.judge(row("lorem ipsum dolor amet")), ("unknown", "non_english"))
        self.assertEqual(clean.judge(row("lorem ipsum dolor amet")), ("unknown", None))

    def test_row_without_query_is_on_topic(self):
        """Unit test: is_on_topic returns True for a row that has no search query at all.
        Why: rows from account crawls have no query and must never be dropped as off-topic.
        """
        self.assertTrue(clean.is_on_topic(row("anything at all")))


class RetryPolicyTests(HttpTestCase):
    """Unit tests of common.get retry waits with a fake fetch and a recording sleep."""

    def test_github_403_waits_until_reset(self):
        """Unit test: a 403 with x-ratelimit-remaining 0 and a reset 30 s ahead waits 31 s (reset - now + 1) and retries.
        Why: GitHub reports exhausted rate limits as 403; waiting for the reset avoids failing the collection run.
        """
        headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1000030"}
        answers = [common.HttpError(403, "u", headers), ok({"fine": 1})]
        fake = self.serve(lambda *a: answers.pop(0))
        with mock.patch.object(common.time, "time", return_value=1_000_000.0):
            self.assertEqual(common.get("http://x").json(), {"fine": 1})
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(self.sleeps, [31.0])

    def test_github_403_reset_too_far_is_not_retried(self):
        """Unit test: a rate-limit 403 whose reset is more than 300 s away is raised at once without sleeping.
        Why: waiting for an hour-long reset would stall the whole job; failing fast lets the scheduler retry later.
        """
        headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1003600"}
        self.serve(lambda *a: common.HttpError(403, "u", headers))
        with mock.patch.object(common.time, "time", return_value=1_000_000.0):
            with self.assertRaises(common.HttpError):
                common.get("http://x")
        self.assertEqual(self.sleeps, [])

    def test_plain_403_is_not_retried(self):
        """Unit test: a 403 without rate-limit headers (a real permission error) is raised at once.
        Why: forbidden resources never become accessible by retrying.
        """
        self.serve(lambda *a: common.HttpError(403, "u", {"x-ratelimit-remaining": "42"}))
        with self.assertRaises(common.HttpError):
            common.get("http://x")
        self.assertEqual(self.sleeps, [])

    def test_403_with_retry_after(self):
        """Unit test: a 403 carrying Retry-After: 12 waits 12 s and retries.
        Why: GitHub's secondary rate limit sends Retry-After on a 403, which must be honoured.
        """
        answers = [common.HttpError(403, "u", {"retry-after": "12"}), ok({})]
        self.serve(lambda *a: answers.pop(0))
        common.get("http://x")
        self.assertEqual(self.sleeps, [12.0])

    def test_429_without_retry_after_backs_off_in_minutes(self):
        """Unit test: 429s without Retry-After wait 10, 20 and 40 s (2**attempt * 10) before the call succeeds.
        Why: rate-limit blocks (arXiv) last minutes, so the backoff for 429 must be longer than for server errors.
        """
        answers = [common.HttpError(429, "u")] * 3 + [ok({})]
        self.serve(lambda *a: answers.pop(0))
        common.get("http://x")
        self.assertEqual(self.sleeps, [10.0, 20.0, 40.0])

    def test_network_errors_retried_with_capped_backoff(self):
        """Unit test: URLError, TimeoutError and ConnectionError are retried with waits 2, 4, 8, ... capped at 60 s.
        Why: transient network failures must not abort a run, and the cap keeps a long outage from sleeping for hours.
        """
        errors = [urllib.error.URLError("dns"), TimeoutError("slow"), ConnectionError("reset")] * 2
        answers = errors + [ok({"fine": 1})]
        self.serve(lambda *a: answers.pop(0))
        self.assertEqual(common.get("http://x", retries=6).json(), {"fine": 1})
        self.assertEqual(self.sleeps, [2.0, 4.0, 8.0, 16.0, 32.0, 60.0])

    def test_network_error_reraised_after_last_attempt(self):
        """Unit test: with retries=2 a permanent ConnectionError is tried three times and then re-raised.
        Why: retries must be bounded so an unreachable host surfaces as an error instead of looping forever.
        """
        fake = self.serve(lambda *a: ConnectionError("down"))
        with self.assertRaises(ConnectionError):
            common.get("http://x", retries=2)
        self.assertEqual(len(fake.calls), 3)
        self.assertEqual(self.sleeps, [2.0, 4.0])


class CommonHelperTests(unittest.TestCase):
    """Unit tests of small common.py helpers not reached by the other tests."""

    def test_parse_day(self):
        """Unit test: parse_day turns "2026-10-30" into date(2026, 10, 30).
        Why: CLI date arguments go through this helper to build collection windows.
        """
        self.assertEqual(common.parse_day("2026-10-30"), date(2026, 10, 30))

    def test_make_item_without_creation_time_raises(self):
        """Unit test: make_item with an empty created_at raises ValueError naming the source and item id.
        Why: items without a creation time cannot be placed in a trend window and must be rejected early.
        """
        with self.assertRaisesRegex(ValueError, "github:42 has no creation time"):
            common.make_item(source="github", kind="repo", item_id="42", title="t", url="u", created_at="",
                             observed_at="2026-11-01T00:00:00Z")

    def test_response_text_replaces_bad_bytes(self):
        """Unit test: Response.text decodes UTF-8 and replaces invalid bytes instead of raising.
        Why: some sources return HTML or broken encodings that must still be readable for parsing.
        """
        self.assertEqual(common.Response(200, {}, b"ok \xff").text(), "ok �")

    def test_user_agent_includes_contact(self):
        """Unit test: user_agent puts the COLLECT_CONTACT environment value into the User-Agent string.
        Why: API terms (GitHub, arXiv) ask clients to identify themselves with a contact address.
        """
        with mock.patch.dict("os.environ", {"COLLECT_CONTACT": "team@example.com"}):
            self.assertIn("contact: team@example.com", common.user_agent())


if __name__ == "__main__":
    unittest.main()
