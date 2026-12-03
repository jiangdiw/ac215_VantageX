"""ClaudeDrafter error-branch tests: Anthropic API errors and bad responses become DraftError with a clear message.

Contains Isolation tests: ClaudeDrafter runs against a fake Anthropic client whose messages.create() raises a real
anthropic exception or returns a hand-built response. No network and no API key are used.

Run from src/api:  uv run --group dev python -m unittest discover -s tests -t .
"""
import unittest
from types import SimpleNamespace

import anthropic
import httpx

from app.drafting import ClaudeDrafter, DraftError

URL = "https://api.anthropic.com/v1/messages"


def request():
    """Build the httpx.Request the anthropic exceptions are attached to (never sent)."""
    return httpx.Request("POST", URL)


def status_error(cls, status):
    """Build an anthropic status exception of type cls carrying an httpx.Response with the given status code."""
    return cls(f"status {status}", response=httpx.Response(status, request=request()), body=None)


class RaisingMessages:
    """Fake `client.beta.messages` whose create() raises a fixed exception."""

    def __init__(self, exc):
        """Store the exception to raise."""
        self.exc = exc

    def create(self, **kwargs):
        """Raise the stored exception instead of calling the API."""
        raise self.exc


class CannedMessages:
    """Fake `client.beta.messages` whose create() returns a fixed response object."""

    def __init__(self, response):
        """Store the response to return."""
        self.response = response

    def create(self, **kwargs):
        """Return the stored response."""
        return self.response


def drafter(messages):
    """Build a ClaudeDrafter on a stand-in client exposing `client.beta.messages`."""
    return ClaudeDrafter(client=SimpleNamespace(beta=SimpleNamespace(messages=messages)))


def response(blocks, stop_reason="end_turn"):
    """Build a fake Messages response with the given content blocks and stop_reason."""
    return SimpleNamespace(stop_reason=stop_reason, content=blocks)


def text_block(text):
    """Build a fake text content block."""
    return SimpleNamespace(type="text", text=text)


class TestDraftErrors(unittest.TestCase):
    """Isolation tests for the error handling in ClaudeDrafter.draft."""

    def assert_draft_error(self, messages, pattern):
        """Assert that drafting with the given fake messages raises DraftError whose message matches pattern."""
        with self.assertRaisesRegex(DraftError, pattern):
            drafter(messages).draft("an idea", [], 2)

    def test_rate_limit_becomes_retry_message(self):
        """Isolation test: an anthropic.RateLimitError from the fake client becomes DraftError 'Claude rate limit reached'.
        Why: users should get a friendly 'try again shortly' instead of a raw 429 traceback."""
        self.assert_draft_error(RaisingMessages(status_error(anthropic.RateLimitError, 429)), "^Claude rate limit reached")

    def test_status_errors_report_status_code(self):
        """Isolation test: anthropic.APIStatusError (500 and 529) becomes DraftError naming the status code and message.
        Why: server or overload errors must be reported with their code so operators can tell them apart."""
        for status, cls in ((500, anthropic.InternalServerError), (529, anthropic.APIStatusError)):
            with self.subTest(status=status):
                self.assert_draft_error(RaisingMessages(status_error(cls, status)), f"^Claude API error {status}: status {status}")

    def test_connection_error_becomes_unreachable_message(self):
        """Isolation test: anthropic.APIConnectionError becomes DraftError 'Could not reach the Claude API'.
        Why: network failures must map to a clear message rather than leaking httpx internals."""
        self.assert_draft_error(RaisingMessages(anthropic.APIConnectionError(request=request())), "^Could not reach the Claude API$")

    def test_timeout_is_handled_as_connection_error(self):
        """Isolation test: anthropic.APITimeoutError (a subclass of APIConnectionError) also becomes 'Could not reach the Claude API'.
        Why: timeouts are the most common connection failure and must not escape as an unhandled exception."""
        self.assert_draft_error(RaisingMessages(anthropic.APITimeoutError(request=request())), "^Could not reach the Claude API$")

    def test_no_text_block_reports_stop_reason(self):
        """Isolation test: a response without a text block raises DraftError mentioning its stop_reason.
        Why: e.g. a max_tokens cut-off returns no usable text; the stop_reason tells us why."""
        msgs = CannedMessages(response([SimpleNamespace(type="thinking", thinking="...")], stop_reason="max_tokens"))
        self.assert_draft_error(msgs, r"No text in the response \(stop_reason=max_tokens\)")

    def test_malformed_text_becomes_malformed_drafts(self):
        """Isolation test: text that is not JSON, or JSON without a 'drafts' key, raises DraftError 'Claude returned malformed drafts'.
        Why: a bad model output must give a clean API error instead of a JSONDecodeError or KeyError (500)."""
        for text in ("not json", '{"posts": []}'):
            with self.subTest(text=text):
                self.assert_draft_error(CannedMessages(response([text_block(text)])), "^Claude returned malformed drafts$")


if __name__ == "__main__":
    unittest.main()
