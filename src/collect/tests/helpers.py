"""Fake HTTP for offline tests: patch `common.fetch` and `common.sleep`, no network is ever touched."""
from __future__ import annotations

import json
import unittest
from typing import Any, Callable
from unittest import mock

from collect import common
from collect.sources import bluesky


class FakeHttp:
    """Callable stand-in for common.fetch: records every (url, params) call and answers with a handler."""
    def __init__(self, handler: Callable[..., Any]):
        """Wrap `handler(url, params, headers, method, json_body)`, which returns a Response or an Exception to raise."""
        self.handler = handler
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, url, params=None, headers=None, method="GET", json_body=None, timeout=60):
        """Fake fetch: log the call, ask the handler, raise its result if it is an exception, else return it."""
        self.calls.append((url, params or {}))
        result = self.handler(url, params or {}, headers or {}, method, json_body)
        if isinstance(result, Exception):
            raise result
        return result


def ok(obj: Any, headers: dict[str, str] | None = None) -> common.Response:
    """Build an HTTP 200 Response whose body is `obj` (bytes as-is, anything else JSON-encoded), with optional headers."""
    body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
    return common.Response(200, headers or {}, body)


class HttpTestCase(unittest.TestCase):
    """Patches the network layer; call `self.serve(handler)` to install a fake server."""

    def setUp(self) -> None:
        """Reset rate-limit and Bluesky session state, record sleeps instead of sleeping, and unset API credential env vars."""
        common._last_call.clear()
        bluesky._session.clear()
        self.sleeps: list[float] = []
        patcher = mock.patch.object(common, "sleep", self.sleeps.append)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict("os.environ", {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for name in ("GITHUB_TOKEN", "BSKY_IDENTIFIER", "BSKY_APP_PASSWORD"):
            import os
            os.environ.pop(name, None)

    def serve(self, handler: Callable[..., Any]) -> FakeHttp:
        """Patch common.fetch with a FakeHttp around `handler` for this test and return it so calls can be inspected."""
        fake = FakeHttp(handler)
        patcher = mock.patch.object(common, "fetch", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake
