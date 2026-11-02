"""Fake HTTP for offline tests: patch `common.fetch` and `common.sleep`, no network is ever touched."""
from __future__ import annotations

import json
import unittest
from typing import Any, Callable
from unittest import mock

from collect import common
from collect.sources import bluesky


class FakeHttp:
    def __init__(self, handler: Callable[..., Any]):
        self.handler = handler
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, url, params=None, headers=None, method="GET", json_body=None, timeout=60):
        self.calls.append((url, params or {}))
        result = self.handler(url, params or {}, headers or {}, method, json_body)
        if isinstance(result, Exception):
            raise result
        return result


def ok(obj: Any, headers: dict[str, str] | None = None) -> common.Response:
    body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
    return common.Response(200, headers or {}, body)


class HttpTestCase(unittest.TestCase):
    """Patches the network layer; call `self.serve(handler)` to install a fake server."""

    def setUp(self) -> None:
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
        fake = FakeHttp(handler)
        patcher = mock.patch.object(common, "fetch", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake
