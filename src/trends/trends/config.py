"""All tunable settings of the feature build in one place. Every value is written into the data card."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

FEATURES_VERSION = "features.v1"

ALL_SOURCES = ("arxiv", "hackernews", "github", "huggingface", "bluesky")


@dataclass(frozen=True)
class Params:
    # Time window: the last `n_weeks` complete Monday-to-Sunday weeks before the version's cutoff.
    n_weeks: int = 52
    # Sources whose bursts create candidates. Bluesky is a feature only: its collection is query-driven and
    # capped at 300 posts per query per day, so its counts are not a fair measure of volume.
    candidate_sources: tuple[str, ...] = ("arxiv", "hackernews", "github", "huggingface")
    # A name must reach this many documents in a source (whole window) to be a candidate there.
    min_total_docs: int = 10
    # Burst score: documents in the last `recent_weeks` vs the share expected from the `base_weeks` before.
    recent_weeks: int = 2
    base_weeks: int = 8
    top_k: int = 20          # weekly top-k bursts per source create candidates
    min_obs: int = 5         # a burst needs at least this many documents in the recent window
    cross_weeks: int = 4     # look-back window for cross-platform features
    # Label 'lasting': in weeks t+label_skip .. t+label_skip+label_span-1 (on the source where the name
    # surfaced) the weekly average L must satisfy
    #   L >= label_keep_fraction * B   (B = weekly average in the burst window t-2..t-1)
    #   L >= label_above_pre * P       (P = weekly average in t-10..t-3, before the burst)
    #   L >= label_min_weekly
    label_skip: int = 4
    label_span: int = 8
    label_keep_fraction: float = 0.5
    label_above_pre: float = 2.0
    label_min_weekly: float = 1.0
    # Null test: shuffle document weeks within each source with this seed (None = real data).
    null_seed: int | None = None
    sources: tuple[str, ...] = field(default=ALL_SOURCES)

    @property
    def history_weeks(self) -> int:
        return self.recent_weeks + self.base_weeks

    @property
    def future_weeks(self) -> int:
        return self.label_skip + self.label_span

    def to_dict(self) -> dict:
        d = asdict(self)
        d["candidate_sources"] = list(self.candidate_sources)
        d["sources"] = list(self.sources)
        return d
