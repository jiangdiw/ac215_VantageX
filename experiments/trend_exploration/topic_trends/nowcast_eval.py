"""How often are the topics we flag as 'rising now' really in a rise? Hindsight check (uses the future, for evaluation only):
real_rise(t) = share over [t-4, t+4) >= 1.5 x share over the 12 weeks before that, with >= 30 papers in [t-4, t+4).
i.e. the rise we see now is real AND still holds 4 weeks later (not a one-week spike)."""
import json, numpy as np, pandas as pd
from pathlib import Path
D = Path(__file__).parent / "data"; R = Path(__file__).parent / "report"
cnt = pd.read_csv(D / "topic_week_counts.csv", index_col=0, parse_dates=True); cnt.columns = cnt.columns.astype(int)
tot = cnt.sum(1)
obs = cnt.shift(1).rolling(4).sum(); tot4 = tot.shift(1).rolling(4).sum()
base = cnt.shift(5).rolling(8).sum().div(tot.shift(5).rolling(8).sum(), axis=0)
z = (obs - base.mul(tot4, axis=0)) / np.sqrt(base.mul(tot4, axis=0).clip(lower=1))
growth = ((obs.div(tot4, axis=0) + 1e-3) / (base + 1e-3)).where(obs.div(tot4, axis=0) >= 0.01)
win_c = cnt.shift(-4).rolling(8).sum(); win_t = tot.shift(-4).rolling(8).sum()      # weeks t-4 .. t+3
prev_s = cnt.shift(5).rolling(12).sum().div(tot.shift(5).rolling(12).sum(), axis=0)    # 12 weeks before t-4
y = ((win_c.div(win_t, axis=0) >= 1.5 * prev_s) & (win_c >= 30)).where(prev_s.notna() & win_c.notna() & z.notna())
weeks = [w for w in y.index if y.loc[w].notna().all()]
top5z = z.rank(axis=1, ascending=False) <= 5
top5g = growth.rank(axis=1, ascending=False) <= 5
persist = top5z.astype(int).rolling(4).sum() >= 3
def prec(mask):
    hits = [y.loc[w][mask.loc[w]].mean() for w in weeks if mask.loc[w].any()]
    n = int(sum(mask.loc[w].sum() for w in weeks))
    return round(float(np.nanmean(hits)), 3), n
out = {"weeks": [str(weeks[0].date()), str(weeks[-1].date()), len(weeks)],
       "base_rate_random_topic": round(float(np.nanmean([y.loc[w].mean() for w in weeks])), 3),
       "top5_by_growth_ratio": prec(top5g), "top5_by_zscore": prec(top5z), "persistent_top5_3of4": prec(persist)}
json.dump(out, open(R / "nowcast_eval.json", "w"), indent=1); print(json.dumps(out, indent=1))

names = {int(k): v for k, v in json.load(open(D / "topic_names.json")).items()}
rows = []
for w in weeks:
    for k in z.loc[w].nlargest(5).index:
        rows.append({"week": w.date(), "topic": " · ".join(names[k].split(" · ")[:2]), "z": round(z.at[w, k], 1), "real_rise": int(y.at[w, k])})
hits = pd.DataFrame(rows); hits.to_csv(R / "nowcast_flags_checked.csv", index=False)
print("\nreal rises among z-score top-5 flags:"); print(hits[hits.real_rise == 1].to_string(index=False))
print("\nmost frequent false alarms:"); print(hits[hits.real_rise == 0].topic.value_counts().head(6).to_string())
