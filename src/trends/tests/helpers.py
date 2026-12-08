"""Synthetic data versions for tests. No real collected text is used anywhere in the tests."""
from __future__ import annotations

import gzip
import json
from datetime import date, timedelta
from pathlib import Path

CUTOFF = date(2026, 3, 2)          # a Monday; 20 weeks of data before it in the tests
N_WEEKS = 20
FIRST = CUTOFF - timedelta(weeks=N_WEEKS)


def day(week: int, weekday: int = 2) -> str:
    """ISO timestamp (noon UTC) for the given weekday of synthetic week `week`, counted from FIRST."""
    return f"{(FIRST + timedelta(weeks=week, days=weekday)).isoformat()}T12:00:00Z"


def item(source: str, n: int, week: int, title: str = "", text: str = "", **extra) -> dict:
    """A minimal collected-item dict for `source` with id `<source>-<n>` dated in week `week`; `extra` overrides fields."""
    row = {"source": source, "kind": "x", "item_id": f"{source}-{n}", "title": title, "text": text,
           "created_at": day(week), "queries": [], "tags": [], "extra": {}, "metrics": {}, "url": ""}
    row.update(extra)
    return row


def write_version(folder: Path, rows: list[dict], cleaned: bool = True, snapshot: str = "test0001") -> Path:
    """Write rows as one <source>.jsonl.gz per source plus manifest.json (snapshot, cutoff, cleaning) into `folder`; returns it."""
    folder.mkdir(parents=True, exist_ok=True)
    by_source: dict[str, list[dict]] = {}
    for row in rows:
        by_source.setdefault(row["source"], []).append(row)
    sources = {}
    for source, items in by_source.items():
        name = f"{source}.jsonl.gz"
        with gzip.open(folder / name, "wt", encoding="utf-8") as f:
            for row in items:
                f.write(json.dumps(row) + "\n")
        sources[source] = {"file": name, "items": len(items)}
    manifest = {"snapshot": snapshot, "cutoff": CUTOFF.isoformat(), "sources": sources,
                "cleaning": {"applied": cleaned}}
    (folder / "manifest.json").write_text(json.dumps(manifest))
    return folder


def story(rng, n_weeks: int = N_WEEKS) -> list[dict]:
    """Background noise plus two names that burst at week 10 on arXiv:
    'SparseRL' keeps going (and shows up on GitHub), 'WMT26' fades after two weeks."""
    rows, n = [], 0
    fillers = ["Benchmarking ViT-B16 baselines", "Notes on BERT-style encoders", "Scaling GPT2 experiments"]
    for week in range(n_weeks):
        for _ in range(30):            # steady background on every source
            n += 1
            rows.append(item("arxiv", n, week, title=rng.choice(fillers), text="We study a method."))
        for k in range(3):
            n += 1
            rows.append(item("github", n, week, title=f"user/project{n}", text="tooling", item_id=f"user/project-{n}"))
        if 8 <= week:                  # SparseRL: rises at week 8 and stays
            for _ in range(6 if week >= 9 else 3):
                n += 1
                rows.append(item("arxiv", n, week, title="SparseRL: scaling RL", text="We propose SparseRL."))
            for _ in range(4):
                n += 1
                rows.append(item("github", n, week, title=f"lab/sparserl-{n}", text="SparseRL reproduction",
                                 item_id=f"lab/sparserl-{n}"))
        if week in (8, 9):             # WMT26: two busy weeks, then gone
            for _ in range(8):
                n += 1
                rows.append(item("arxiv", n, week, title="WMT26 shared task submission", text="Our WMT26 system."))
    return rows
