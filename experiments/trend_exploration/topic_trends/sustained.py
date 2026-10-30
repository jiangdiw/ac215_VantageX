"""Alternative 'sustained' label: next-6-week share >= 1.5 x previous-12-week share, >= 30 papers in the next 6 weeks.
Real trends (e.g. reasoning after DeepSeek-R1) rise over months, not in 2 weeks."""
import json, numpy as np, pandas as pd
from pathlib import Path
from sklearn.metrics import roc_auc_score
HERE = Path(__file__).parent; D = HERE / "data"; R = HERE / "report"
names = {int(k): v for k, v in json.load(open(D / "topic_names.json")).items()}
cnt = pd.read_csv(D / "topic_week_counts.csv", index_col=0, parse_dates=True); cnt.columns = cnt.columns.astype(int)
tot = cnt.sum(1)
past = cnt.shift(1).rolling(12).sum().div(tot.shift(1).rolling(12).sum(), axis=0)
fc = cnt[::-1].rolling(6).sum()[::-1]; fs = fc.div(tot[::-1].rolling(6).sum()[::-1], axis=0)
y = ((fs >= 1.5 * past) & (fc >= 30)).where(past.notna() & fc.notna())
pos = y.stack(); pos = pos[pos == 1]
print("positive topic-weeks:", len(pos), "of", int(y.notna().sum().sum()), "; topics:", sorted({names[k] for _, k in pos.index}))
first = {names[k]: str(y[k][y[k] == 1].index.min().date()) for k in {k for _, k in pos.index}}
print("first flagged week per topic:", json.dumps(first, indent=1))
p = pd.read_parquet(D / "panel.parquet")[["week", "topic", "growth_4v8", "growth_1v4", "accel", "share_4w", "drift_4w", "cross_listed_4w", "log_count_4w", "team_size_4w"]]
p["y"] = [y.at[w, k] for w, k in zip(p.week, p.topic)]; p = p.dropna(subset=["y"]); p["y"] = p.y.astype(int)
auc = {f: round(roc_auc_score(p.y, p[f]), 3) for f in p.columns if f not in ("week", "topic", "y")}
print("rows", len(p), "positives", int(p.y.sum()), "single-feature AUC:", auc)
t13 = [k for k, v in names.items() if v.startswith("T13")][0]
g = p[p.topic == t13].set_index("week")[["growth_4v8", "y"]]; g.index = g.index.date
print("T13 week-by-week (growth_4v8 = last 4 weeks vs 8 before; y = sustained label):\n", g.round(2).T.to_string())
json.dump({"n_pos": int(len(pos)), "first_flag": first, "auc": auc, "rows": len(p), "pos_rows": int(p.y.sum())}, open(R / "sustained.json", "w"), indent=1)
