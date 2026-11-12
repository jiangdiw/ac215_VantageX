"""Does a shorter window react faster? Compare (recent, baseline) window sizes for the z-score 'rising now' ranking.

Speed: first week the reasoning topic (T13) enters the top 5, and how many of the 14 weeks after R1 it stays there.
Accuracy: share of top-5 flags that were real rises in hindsight (same check as nowcast_eval.py), vs random.
"""
import numpy as np, pandas as pd
from pathlib import Path
D = Path(__file__).parent / "data"
cnt = pd.read_csv(D / "topic_week_counts.csv", index_col=0, parse_dates=True); cnt.columns = cnt.columns.astype(int)
tot = cnt.sum(axis=1)
R1 = pd.Timestamp("2025-01-20")
# hindsight 'real rise' label (identical for every window choice): share over [t-4, t+4) >= 1.5x the 12 weeks before
win_c = cnt.shift(-4).rolling(8).sum(); win_t = tot.shift(-4).rolling(8).sum()
prev_s = cnt.shift(5).rolling(12).sum().div(tot.shift(5).rolling(12).sum(), axis=0)
real = ((win_c.div(win_t, axis=0) >= 1.5 * prev_s) & (win_c >= 30)).where(prev_s.notna() & win_c.notna())
eval_weeks = [w for w in real.index if real.loc[w].notna().all()]

rows = []
for recent in (1, 2, 4):
    for base_n in (4, 8):
        obs = cnt.shift(1).rolling(recent).sum()
        base = cnt.shift(1 + recent).rolling(base_n).sum().div(tot.shift(1 + recent).rolling(base_n).sum(), axis=0)
        exp = base.mul(tot.shift(1).rolling(recent).sum(), axis=0)
        z = (obs - exp) / np.sqrt(exp.clip(lower=1))
        top5 = z.rank(axis=1, ascending=False) <= 5
        weeks = [w for w in eval_weeks if z.loc[w].notna().all()]
        prec = np.mean([real.loc[w][top5.loc[w]].mean() for w in weeks])
        after = top5.loc[(top5.index > R1)][13].head(14)  # the 14 weeks 01-27 .. 04-28
        first = top5.index[(top5.index >= "2024-12-02") & top5[13]].min()
        rows.append({"recent wk": recent, "baseline wk": base_n,
                     "T13 first in top 5": first.date() if pd.notna(first) else None,
                     "T13 in top 5 (14 wk after R1)": f"{int(after.sum())}/14",
                     "top-5 real-rise rate": f"{prec:.0%}", "eval weeks": len(weeks)})
print(pd.DataFrame(rows).to_string(index=False))
print("random pick real-rise rate:", f"{np.nanmean([real.loc[w].mean() for w in eval_weeks]):.1%}")
