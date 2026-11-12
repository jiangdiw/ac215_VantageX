"""Novelty of each paper = 1 - mean cosine similarity to its K nearest neighbours among papers published
2..26 weeks earlier (only the past). No clustering. Saves per-paper novelty for 24-month arXiv cs.CL."""
import numpy as np, pandas as pd
from pathlib import Path
D = Path(__file__).parent / "data"
p = pd.read_parquet(D / "arxiv24_papers.parquet"); E = np.load(D / "arxiv24_emb.npy")
p["week"] = pd.to_datetime(p.date).dt.to_period("W-SUN").dt.start_time
weeks = sorted(p.week.unique()); K = 10
nov = np.full(len(p), np.nan)
for i, w in enumerate(weeks):
    if i < 12:
        continue
    cur = np.where(p.week == w)[0]
    past = np.where((p.week >= weeks[max(0, i - 26)]) & (p.week <= weeks[i - 2]))[0]
    s = E[cur] @ E[past].T
    topk = np.partition(s, -K, axis=1)[:, -K:]
    nov[cur] = 1 - topk.mean(1)
p["novelty"] = nov
p[["id", "date", "week", "title", "novelty"]].to_parquet(D / "arxiv24_novelty.parquet", index=False)
print("scored papers", int(np.isfinite(nov).sum()), "| novelty median", round(np.nanmedian(nov), 3), "p90", round(np.nanpercentile(nov, 90), 3))
