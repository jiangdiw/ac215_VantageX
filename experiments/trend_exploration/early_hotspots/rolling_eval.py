"""Rolling-origin evaluation on the candidate tables: for each quarter, train on all earlier candidates, score that quarter.
Pools out-of-time predictions so the test set is much larger than one split. Bootstrap 95% CI for ROC-AUC."""
import sys, numpy as np, pandas as pd
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score, average_precision_score

R = Path(__file__).parent / "results_candidates"
F = ["z", "log_obs_2wk", "log_base_8wk", "brand_new", "age_weeks", "accel", "other_source_4wk", "other_source_any",
     "title_share", "has_digit", "length", "log_points_2wk", "log_comments_2wk", "is_hn"]
FREQ = ["log_obs_2wk", "log_base_8wk", "brand_new", "age_weeks"]
rng = np.random.default_rng(0)
SUFFIX = sys.argv[1] if len(sys.argv) > 1 else ""
for tag in [f"real_v2{SUFFIX}", f"null_v2{SUFFIX}"]:
    c = pd.read_csv(R / f"candidates_{tag}.csv", parse_dates=["week"]).sort_values("week")
    q = c.week.dt.to_period("Q")
    preds = []
    for quarter in sorted(q.unique())[2:]:  # first two quarters only train
        tr, te = c[q < quarter], c[q == quarter]
        if tr.y.nunique() < 2 or te.empty:
            continue
        out = te[["y", "z"]].copy(); out["random"] = rng.random(len(te))
        for name, cols in [("LR all features", F), ("LR frequency only", FREQ)]:
            m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.3, class_weight="balanced")).fit(tr[cols], tr.y)
            out[name] = m.predict_proba(te[cols])[:, 1]
        preds.append(out)
    P = pd.concat(preds)
    print(f"== {tag}: pooled out-of-time candidates {len(P)}, positives {int(P.y.sum())} ({P.y.mean():.0%})")
    for col in ["random", "z", "LR frequency only", "LR all features"]:
        boots = [roc_auc_score(P.y.iloc[i], P[col].iloc[i]) for i in (rng.integers(0, len(P), len(P)) for _ in range(2000))
                 if P.y.iloc[i].nunique() == 2]
        print(f"  {col:20s} ROC-AUC {roc_auc_score(P.y, P[col]):.2f} [95% CI {np.percentile(boots, 2.5):.2f}-{np.percentile(boots, 97.5):.2f}]"
              f"  PR-AUC {average_precision_score(P.y, P[col]):.2f}")
