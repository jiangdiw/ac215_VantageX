"""Source adapters: raw scraper output -> canonical ``schema.PostRecord``.

Each adapter exposes ``SOURCE``, ``ADAPTER_VERSION`` and
``adapt(item, *, observed_at, run_id=None, query=None) -> PostRecord``.
Switching data sources means adding an adapter here; the canonical schema does not change.
"""
from adapters import xquik

ADAPTERS = {xquik.SOURCE: xquik}
