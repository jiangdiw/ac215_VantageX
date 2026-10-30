"""Rolling-origin evaluation (train on earlier quarters, score the next) for word level vs concept levels, real vs null."""
import numpy as np, pandas as pd
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score, average_precision_score

R = Path(__file__).parent / "results_concepts"
BASE_F = ["z", "log_obs_2wk", "log_base_8wk", "accel", "brand_new"]
UNITS = {"W_words": BASE_F, "B_name_concepts": BASE_F, "A_paper_concepts": BASE_F + ["log_size_fit", "drift_2wk"]}
rng = np.random.default_rng(0)
rows = []
for unit, F in UNITS.items():
    for tag in ("real", "null", "real_robust", "null_robust"):
        if not (R / f"cand_{unit}_{tag}.csv").exists():
            continue
        c = pd.read_csv(R / f"cand_{unit}_{tag}.csv", parse_dates=["week"]).sort_values("week")
        q = c.week.dt.to_period("Q"); preds = []
        for quarter in sorted(q.unique())[2:]:
            tr, te = c[q < quarter], c[q == quarter]
            if tr.y.nunique() < 2 or te.empty:
                continue
            m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.3, class_weight="balanced")).fit(tr[F], tr.y)
            preds.append(te.assign(p=m.predict_proba(te[F])[:, 1], rnd=rng.random(len(te))))
        P = pd.concat(preds)
        boots = [roc_auc_score(P.y.iloc[i], P.p.iloc[i]) for i in (rng.integers(0, len(P), len(P)) for _ in range(2000)) if P.y.iloc[i].nunique() == 2]
        top = P.sort_values("p", ascending=False).head(max(1, len(P) // 10))
        rows.append({"unit": unit, "data": tag, "candidates": len(c), "out-of-time": len(P), "positive rate": f"{P.y.mean():.0%}",
                     "ROC-AUC": round(roc_auc_score(P.y, P.p), 2), "95% CI": f"{np.percentile(boots, 2.5):.2f}-{np.percentile(boots, 97.5):.2f}",
                     "PR-AUC": round(average_precision_score(P.y, P.p), 2), "z alone ROC": round(roc_auc_score(P.y, P.z), 2),
                     "top-10% hit rate": f"{top.y.mean():.0%}"})
res = pd.DataFrame(rows); print(res.to_string(index=False)); res.to_csv(R / "rolling_comparison.csv", index=False)
