"""Read a frozen trend data version and turn every item into (source, week, names).

A data version is a folder with `manifest.json` and one `<source>.jsonl.gz` per source (see src/collect/README.md).
It can be a local folder (`data/trends/20261102`) or `gs://vantagex-ac215-data/trends/frozen/20261102`; a gs://
version is downloaded once into a local cache.
"""
from __future__ import annotations

import gzip
import json
import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import numpy as np

from . import cleaning, names
from .config import Params


@dataclass
class Corpus:
    """Documents of one data version, reduced to what the feature build needs."""

    snapshot: str
    cutoff: date
    weeks: list[date]                                   # Monday of each complete week, oldest first
    week_idx: dict[str, np.ndarray] = field(default_factory=dict)     # source -> week index per document with names
    docs_per_week: dict[str, np.ndarray] = field(default_factory=dict)  # source -> all kept documents per week
    doc_names: dict[str, list[tuple[str, ...]]] = field(default_factory=dict)  # source -> names per document
    spellings: dict[str, Counter] = field(default_factory=dict)       # name -> original spellings seen
    stats: dict[str, dict[str, int]] = field(default_factory=dict)    # source -> row counts per filter step
    cleaning: dict[str, Any] = field(default_factory=dict)            # how rows were cleaned


def resolve_version(location: str, cache_dir: str | None = None) -> Path:
    """Local folder of a data version; gs:// versions are downloaded into `cache_dir` first."""
    if not location.startswith("gs://"):
        path = Path(location)
        if not (path / "manifest.json").exists():
            raise FileNotFoundError(f"{path}/manifest.json not found (run `dvc pull data/trends-<snapshot>.dvc`?)")
        return path
    from google.cloud import storage  # optional dependency: pip install '.[gcs]'

    bucket_name, _, prefix = location[len("gs://"):].partition("/")
    prefix = prefix.rstrip("/") + "/"
    target = Path(cache_dir or os.environ.get("TRENDS_CACHE", "~/.cache/vantagex-trends")).expanduser()
    target = target / prefix.rstrip("/").rsplit("/", 1)[-1]
    target.mkdir(parents=True, exist_ok=True)
    client = storage.Client()
    for blob in client.list_blobs(bucket_name, prefix=prefix):
        name = blob.name[len(prefix):]
        if not name or "/" in name or ".history." in name:
            continue
        dest = target / name
        if not dest.exists() or dest.stat().st_size != blob.size:
            blob.download_to_filename(str(dest))
    return target


def week_grid(cutoff: date, n_weeks: int) -> list[date]:
    """The `n_weeks` complete Monday-to-Sunday weeks that end before the cutoff day's week."""
    end = cutoff - timedelta(days=cutoff.weekday())     # Monday of the cutoff's week (excluded: incomplete)
    return [end - timedelta(weeks=n_weeks - i) for i in range(n_weeks)]


def _rows(path: Path) -> Iterator[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _parse_day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def names_of(row: dict[str, Any]) -> dict[str, str]:
    """Which text of an item is searched for names, per source."""
    source = row["source"]
    title, text = row.get("title") or "", row.get("text") or ""
    if source == "arxiv":
        return names.extract(f"{title}. {text}")
    if source == "hackernews":
        return names.extract(title)          # story text is mostly HTML or empty
    if source == "github":
        found = names.extract_id(row.get("item_id") or title)
        found.update({k: v for k, v in names.extract(text).items() if k not in found})
        found.update({k: v for k, v in names.extract(" ".join(row.get("tags") or [])).items() if k not in found})
        return found
    if source == "huggingface":
        found = names.extract_id(row.get("item_id") or title, whole=True)
        for tag in row.get("tags") or []:
            # "base_model:finetune:Qwen/Qwen3-8B": fine-tunes and quantizations count for their base model
            if tag.startswith("base_model:"):
                for k, v in names.extract_id(tag.rsplit(":", 1)[-1], whole=True).items():
                    found.setdefault(k, v)
        return found
    return names.extract(text or title)       # bluesky


def load(location: str, params: Params, cache_dir: str | None = None) -> Corpus:
    folder = resolve_version(location, cache_dir)
    manifest = json.loads((folder / "manifest.json").read_text())
    cutoff = date.fromisoformat(manifest["cutoff"])
    weeks = week_grid(cutoff, params.n_weeks)
    first, end = weeks[0], weeks[-1] + timedelta(days=7)
    pre_cleaned = bool((manifest.get("cleaning") or {}).get("applied"))
    corpus = Corpus(snapshot=manifest["snapshot"], cutoff=cutoff, weeks=weeks,
                    cleaning={"pre_cleaned": pre_cleaned,
                              "manifest_cleaning": manifest.get("cleaning") or {"applied": False},
                              "applied_here": None if pre_cleaned else cleaning.version()})
    rng = np.random.default_rng(params.null_seed) if params.null_seed is not None else None
    for source in params.sources:
        info = manifest["sources"].get(source)
        if info is None:
            continue
        stats = Counter()
        idx: list[int] = []
        doc_names: list[tuple[str, ...]] = []
        for row in _rows(folder / info["file"]):
            stats["read"] += 1
            day = _parse_day(row.get("created_at"))
            if day is None or not (first <= day < end):
                stats["outside_window"] += 1
                continue
            if not pre_cleaned:
                reason = cleaning.reason_to_drop(row)
                if reason:
                    stats[reason] += 1
                    continue
            found = names_of(row)
            stats["kept"] += 1
            idx.append((day - first).days // 7)      # every kept document counts in the weekly total
            doc_names.append(tuple(found))
            if found:
                stats["with_names"] += 1
            for key, spelling in found.items():
                corpus.spellings.setdefault(key, Counter())[spelling] += 1
        week_idx = np.asarray(idx, dtype=np.int32)
        if rng is not None:                # null test: same documents, random weeks
            week_idx = rng.permutation(week_idx)
        corpus.docs_per_week[source] = np.bincount(week_idx, minlength=len(weeks)).astype(np.int64)[:len(weeks)]
        keep = np.fromiter((bool(f) for f in doc_names), dtype=bool, count=len(doc_names))
        corpus.week_idx[source] = week_idx[keep]
        corpus.doc_names[source] = [f for f in doc_names if f]
        corpus.stats[source] = dict(stats)
    return corpus
