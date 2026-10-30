"""'What is rising right now?' Rank topics each week by growth ratio vs by z-score of excess papers.

Only data before week t: last 4 weeks of papers vs what the previous 8 weeks' share would predict.
"""
import json, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

HERE = Path(__file__).parent; D = HERE / "data"; R = HERE / "report"
names = {int(k): v for k, v in json.load(open(D / "topic_names.json")).items()}
short = {k: " · ".join(v.split(" · ")[:2]) for k, v in names.items()}
cnt = pd.read_csv(D / "topic_week_counts.csv", index_col=0, parse_dates=True); cnt.columns = cnt.columns.astype(int)
tot = cnt.sum(1)
obs = cnt.shift(1).rolling(4).sum()
base = cnt.shift(5).rolling(8).sum().div(tot.shift(5).rolling(8).sum(), axis=0)
exp = base.mul(tot.shift(1).rolling(4).sum(), axis=0)
z = (obs - exp) / np.sqrt(exp.clip(lower=1))
s4 = obs.div(tot.shift(1).rolling(4).sum(), axis=0)
growth = (s4 + 1e-3) / (base + 1e-3)
growth = growth.where(s4 >= 0.01)  # same small-topic guard as before
weeks = z.index[z.index >= "2024-12-02"]
T13 = 13
rank = pd.DataFrame({"growth ratio": [int((growth.loc[w] > growth.loc[w, T13]).sum()) + 1 for w in weeks],
                     "z-score": [int((z.loc[w] > z.loc[w, T13]).sum()) + 1 for w in weeks]}, index=weeks)
# persistence: in the z-score top 5 for >= 3 of the last 4 weeks
top5 = z.rank(axis=1, ascending=False) <= 5
persist = top5.astype(int).rolling(4).sum() >= 3
table = []
for w in weeks:
    top = z.loc[w].nlargest(5)
    table.append({"week": w.date(), **{f"#{i+1}": f"{short[k]} ({v:.1f})" for i, (k, v) in enumerate(top.items())},
                  "persistent (≥3 of last 4 weeks in top 5)": ", ".join(short[k] for k in persist.columns[persist.loc[w]])})
pd.DataFrame(table).to_csv(R / "nowcast_weekly_top5.csv", index=False)
rank.to_csv(R / "nowcast_t13_rank.csv")

fig, a = plt.subplots(figsize=(11, 4.2))
a.plot(rank.index, rank["growth ratio"], "-o", color="#8d99ae", lw=2, label="rank by growth ratio (last 4 wk / previous 8 wk)")
a.plot(rank.index, rank["z-score"], "-o", color="#e63946", lw=2.5, label="rank by z-score of excess papers")
a.axhspan(0.5, 3.5, color="#2a9d8f", alpha=0.12, lw=0); a.text(rank.index[0], 2, " top 3", color="#2a9d8f", fontsize=9, va="center")
a.axvline(pd.Timestamp("2025-01-20"), color="gray", ls="--", lw=1); a.text(pd.Timestamp("2025-01-20"), 30, " DeepSeek-R1", color="gray", fontsize=9)
a.invert_yaxis(); a.set_ylim(40, 0.5); a.set_ylabel("rank among 50 topics (1 = rising most)")
a.set_title("Where does T13 'reasoning · chain-of-thought' rank among rising topics each week?")
a.legend(loc="lower right", fontsize=9); fig.tight_layout(); fig.savefig(R / "nowcast_t13_rank.png", dpi=130)
print(rank.T.to_string()); print(pd.DataFrame(table).set_index("week").iloc[:, -1].to_string())
