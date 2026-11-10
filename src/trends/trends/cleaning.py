"""Reuse the collector's cleaning rules (src/collect/collect/clean.py) on data versions frozen without them.

Versions from 20261108 on are cleaned at freeze time. The first version, 20261102, is not; applying the very same
rules here keeps features comparable across versions. The collector package is imported from the repo
(src/collect) or, in the container, from the copy placed next to this package.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

try:
    from collect import clean as _clean, config as _config
except ImportError:  # running from the repo: src/trends/trends/cleaning.py -> src/collect
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "collect"))
    from collect import clean as _clean, config as _config


def version() -> str:
    return _config.CLEAN_VERSION


def reason_to_drop(row: dict[str, Any]) -> str | None:
    """'non_english', 'off_topic' or None (keep), exactly as `freeze` decides."""
    return _clean.judge(row)[1]
