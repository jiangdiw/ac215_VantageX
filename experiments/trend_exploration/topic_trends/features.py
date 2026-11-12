"""Topic x week panel: features (only data before week t), take-off label (next 2 weeks), and a first model.

Label, on shares, with >= MIN_FUTURE papers in the next 2 weeks:
  LABEL=doc     next-2-week share >= 2 x previous-4-week share (MS3 doc rule)
  LABEL=robust  next-2-week share >= 2 x max(previous-4-week share, previous-12-week share)  [default]
The doc rule rewards rebounds after a quiet month (mean reversion), see the null test in the report.
Time split: train t < SPLIT, test t >= SPLIT.
"""
import json, os, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import average_precision_score, roc_auc_score, precision_recall_curve

HERE = Path(__file__).parent; D = HERE / "data"; R = HERE / "report"
MODE = os.environ.get("LABEL", "robust")
MIN_FUTURE, SPLIT, EPS = 10, pd.Timestamp("2025-02-03"), 1e-3
papers = pd.read_parquet(D / "papers_topics.parquet")
names = {int(k): v for k, v in json.load(open(D / "topic_names.json")).items()}
cnt = pd.read_csv(D / "topic_week_counts.csv", index_col=0, parse_dates=True); cnt.columns = cnt.columns.astype(int)
tot = cnt.sum(1)
papers["cross"] = (papers.primary != "cs.CL").astype(int)
cross = papers.pivot_table(index="week", columns="topic", values="cross", aggfunc="sum", fill_value=0).reindex_like(cnt).fillna(0)
drift = papers.pivot_table(index="week", columns="topic", values="sim_to_centroid", aggfunc="mean").reindex_like(cnt)
team = papers.pivot_table(index="week", columns="topic", values="n_authors", aggfunc="mean").reindex_like(cnt)

def roll(df, n, lag=0):
    return df.shift(lag).rolling(n, min_periods=n).sum()
def share(n, lag=0):
    return roll(cnt, n, lag + 1).div(roll(tot, n, lag + 1), axis=0)  # lag+1: window ends the week BEFORE t

feat = {
    "share_1w": share(1), "share_4w": share(4),
    "growth_4v8": (share(4) + EPS) / (share(8, 4) + EPS),
    "growth_1v4": (share(1) + EPS) / (share(4, 1) + EPS),
    "accel": np.log((share(2) + EPS) / (share(2, 2) + EPS)) - np.log((share(2, 2) + EPS) / (share(2, 4) + EPS)),
    "log_count_4w": np.log1p(roll(cnt, 4, 1)),
    "cross_listed_4w": roll(cross, 4, 1) / roll(cnt, 4, 1).replace(0, np.nan),
    "drift_4w": -(drift.shift(1).rolling(4, min_periods=1).mean()),  # higher = papers further from the topic centre
    "team_size_4w": team.shift(1).rolling(4, min_periods=1).mean(),
}
fut_c = cnt[::-1].rolling(2).sum()[::-1]; fut_s = fut_c.div(tot[::-1].rolling(2).sum()[::-1], axis=0)
ref = share(4) if MODE == "doc" else np.maximum(share(4), share(12))
label = (fut_s >= 2 * ref) & (fut_c >= MIN_FUTURE)
valid = share(12).notna() & share(8, 4).notna() & fut_c.notna()  # same rows for both label modes

panel = pd.concat({k: v.stack() for k, v in feat.items()}, axis=1)
panel["y"] = label.stack().astype(int); panel["valid"] = valid.stack()
panel["future_count"] = fut_c.stack(); panel["future_share"] = fut_s.stack()
panel = panel[panel.valid].drop(columns="valid").reset_index().rename(columns={"level_0": "week", "level_1": "topic"})
panel = panel.dropna()
panel["topic_name"] = panel.topic.map(names)
panel.to_parquet(D / f"panel_{MODE}.parquet", index=False)
if MODE == "robust":
    panel.to_parquet(D / "panel.parquet", index=False)
F = list(feat)
tr, te = panel[panel.week < SPLIT], panel[panel.week >= SPLIT]
print(f"panel rows {len(panel)} (train {len(tr)}, test {len(te)}), positives train {tr.y.sum()} test {te.y.sum()}")
print(f"weeks: train {tr.week.min().date()}..{tr.week.max().date()}  test {te.week.min().date()}..{te.week.max().date()}")

# single-feature ranking power (ROC-AUC, all rows; 0.5 = useless; <0.5 means the inverse ranks)
auc = {f: roc_auc_score(panel.y, panel[f]) for f in F}
# models
model = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=2000, C=0.5)).fit(tr[F], tr.y)
te = te.assign(p_model=model.predict_proba(te[F])[:, 1], p_base=te.growth_4v8)
def prec_at_k(d, col, k=3):  # each test week, take the top-k topics; how many really took off
    return d.groupby("week").apply(lambda g: g.nlargest(k, col).y.mean(), include_groups=False).mean()
res = {s: {"PR-AUC": average_precision_score(te.y, te[c]), "ROC-AUC": roc_auc_score(te.y, te[c]),
           "precision@3/week": prec_at_k(te, c)} for s, c in [("baseline growth_4v8", "p_base"), ("logistic regression", "p_model")]}
res["random (positive rate)"] = {"PR-AUC": te.y.mean(), "ROC-AUC": 0.5, "precision@3/week": te.y.mean()}
coef = pd.Series(model[-1].coef_[0], index=F).sort_values()
json.dump({"auc": auc, "results": res, "coef": coef.to_dict(), "n": {"train": len(tr), "test": len(te),
           "pos_train": int(tr.y.sum()), "pos_test": int(te.y.sum())}}, open(R / f"metrics_{MODE}.json", "w"), indent=1, default=float)
print(pd.DataFrame(res).T.round(3).to_string()); print("single-feature AUC", {k: round(v, 3) for k, v in auc.items()})
print("coef", coef.round(2).to_dict())
te.to_parquet(D / f"test_scored_{MODE}.parquet", index=False)
if MODE != "robust":
    raise SystemExit  # figures only for the main (robust) label

# ---- plots
fig, axs = plt.subplots(2, 4, figsize=(15, 6.5))
for a, f in zip(axs.ravel(), ["growth_4v8", "growth_1v4", "accel", "share_4w", "log_count_4w", "cross_listed_4w", "drift_4w", "team_size_4w"]):
    v0, v1 = panel.loc[panel.y == 0, f], panel.loc[panel.y == 1, f]
    lo, hi = np.nanpercentile(panel[f], [1, 99])
    bins = np.linspace(lo, hi, 30)
    a.hist(v0.clip(lo, hi), bins=bins, density=True, alpha=0.5, color="#8d99ae", label=f"no take-off (n={len(v0)})")
    a.hist(v1.clip(lo, hi), bins=bins, density=True, alpha=0.6, color="#e63946", label=f"take-off (n={len(v1)})")
    a.set_title(f"{f}   AUC={auc[f]:.2f}", fontsize=10); a.set_yticks([])
axs[0, 0].legend(fontsize=8)
fig.suptitle("Feature distributions: topic-weeks that took off in the next 2 weeks (red) vs not (grey)")
fig.tight_layout(); fig.savefig(R / "features_hist.png", dpi=120); plt.close(fig)

fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.5))
for name, col, c in [("baseline growth_4v8", "p_base", "#457b9d"), ("logistic regression", "p_model", "#e63946")]:
    p, r, _ = precision_recall_curve(te.y, te[col]); a1.plot(r, p, color=c, lw=2, label=f"{name} (AP={res[name]['PR-AUC']:.2f})")
a1.axhline(te.y.mean(), color="gray", ls="--", label=f"random ({te.y.mean():.2f})")
a1.set_xlabel("recall"); a1.set_ylabel("precision"); a1.set_title(f"Test period (from {SPLIT.date()}): precision-recall"); a1.legend(fontsize=8)
a2.barh(coef.index, coef.values, color=["#e63946" if v > 0 else "#457b9d" for v in coef.values])
a2.set_title("Logistic regression weights (standardised features)"); a2.axvline(0, color="k", lw=0.8)
fig.tight_layout(); fig.savefig(R / "model_eval.png", dpi=120); plt.close(fig)
