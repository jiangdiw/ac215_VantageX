"""Local density growth (no clustering, no keywords): for each paper x in week t,
  recent = share of papers in weeks t-3..t (excluding x) with cos(x, .) >= TAU
  past   = share of papers in weeks t-26..t-4 with cos(x, .) >= TAU
  growth = log((recent + eps) / (past + eps))  -> high = x sits where papers have recently piled up.
TAU is the 99th percentile of pairwise cosine on a random sample (about 'same narrow topic')."""
import json, re, numpy as np, pandas as pd
from pathlib import Path
D = Path(__file__).parent / "data"
p = pd.read_parquet(D / "arxiv24_papers.parquet"); E = np.load(D / "arxiv24_emb.npy")
p["week"] = pd.to_datetime(p.date).dt.to_period("W-SUN").dt.start_time
weeks = sorted(p.week.unique()); wi = p.week.map({w: i for i, w in enumerate(weeks)}).to_numpy()
rng = np.random.default_rng(0); s = rng.choice(len(p), 3000, replace=False); S = E[s] @ E[s].T
TAU = float(np.percentile(S[np.triu_indices(3000, 1)], 99)); print("TAU", round(TAU, 3))
g = np.full(len(p), np.nan); EPS = 1e-3
for i in range(26, len(weeks)):
    cur = np.where(wi == i)[0]
    rec = np.where((wi >= i - 3) & (wi <= i))[0]; past = np.where((wi >= i - 26) & (wi <= i - 4))[0]
    r = (E[cur] @ E[rec].T >= TAU).sum(1) - 1   # minus itself
    q = (E[cur] @ E[past].T >= TAU).sum(1)
    g[cur] = np.log((r / (len(rec) - 1) + EPS) / (q / len(past) + EPS))
p["growth"] = g
p[["id", "week", "title", "growth"]].to_parquet(D / "arxiv24_density_growth.parquet", index=False)
q = p[p.growth.notna()]; pct = q.growth.rank(pct=True); txt = q.title + " " + q.abstract
print(f"scored {len(q)} papers ({q.week.min().date()}..{q.week.max().date()})")
for ev in json.load(open(Path(__file__).parent / "events.json"))["events"]:
    d = pd.Timestamp(ev["date"])
    rx = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in ev["terms"]) + r")(?![a-z0-9])", re.I)
    m = txt.str.contains(rx)
    for lo, hi, lab in [(-8, 0, "8 wk before"), (0, 4, "first 4 wk"), (4, 12, "wk 4-12"), (12, 40, "wk 12-40")]:
        sel = m & (q.week >= d + pd.Timedelta(weeks=lo)) & (q.week < d + pd.Timedelta(weeks=hi))
        if sel.sum() >= 3:
            print(f"{ev['name']:24s} {lab:11s} n={sel.sum():4d}  median growth pct {pct[sel].median():.0%}  share in top 10% {(pct[sel] > .9).mean():.0%}")
top = q[pct > 0.99].sample(12, random_state=0)
print("\nrandom top-1% density-growth titles:")
for _, r in top.iterrows(): print(" -", r.week.date(), r.title[:95])
