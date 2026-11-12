"""Compare clustering methods for task A ("what is rising now?") on 24-month arXiv cs.CL (Qwen3 embeddings).

Every method is fit on papers before FIT_END only; later papers go to the nearest cluster centroid (cosine),
as a live system would do. HDBSCAN noise papers in the fit period are also assigned to the nearest centroid
(reported as 'noise %'), so every method counts every paper.
Task A scoring (same as nowcast_eval.py): weekly z-score of the last 4 weeks vs the 8 before, top-5 flags,
hindsight 'real rise' = share over weeks t-4..t+3 >= 1.5x the 12 weeks before t-4 and >= MIN_DOCS docs.
Lift = top-5 precision / random-pick precision. NULL=1 shuffles paper dates (lift should drop to ~1).
"""
import json, os, re, sys, numpy as np, pandas as pd, umap
from pathlib import Path
from sklearn.cluster import KMeans, HDBSCAN
from sklearn.feature_extraction.text import CountVectorizer, ENGLISH_STOP_WORDS

HERE = Path(__file__).parent; D = HERE.parent / "early_hotspots" / "data"; R = HERE / "report" / "cluster_compare"; R.mkdir(parents=True, exist_ok=True)
FIT_END, MIN_DOCS, SEED = "2024-07-01", 30, int(os.environ.get("SEED", "0"))
LABEL = os.environ.get("LABEL", "future")  # overlap: weeks t-4..t+3 vs 12 wk before (shares weeks with the ranking - biased)
                                           # future: weeks t..t+7 vs weeks t-12..t-1 (no overlap with what the ranking sees)
NULL = os.environ.get("NULL") == "1"
p = pd.read_parquet(D / "arxiv24_papers.parquet"); E = np.load(D / "arxiv24_emb.npy")
if NULL:
    p["date"] = np.random.default_rng(0).permutation(p.date.to_numpy())
p["week"] = pd.to_datetime(p.date).dt.to_period("W-SUN").dt.start_time
fit = (p.date < FIT_END).to_numpy()
red = None


def assign(labels_fit):
    ks = sorted(set(labels_fit) - {-1})
    C = np.vstack([E[fit][labels_fit == k].mean(0) for k in ks]); C /= np.linalg.norm(C, axis=1, keepdims=True)
    return (E @ C.T).argmax(1), len(ks)


def run(method, param):
    global red
    if method == "kmeans":
        lab = KMeans(n_clusters=param, n_init=3, random_state=SEED).fit_predict(E[fit])
    else:
        if red is None:
            red = umap.UMAP(n_components=5, n_neighbors=15, min_dist=0.0, metric="cosine", random_state=SEED).fit_transform(E[fit])
        lab = HDBSCAN(min_cluster_size=param, min_samples=5).fit_predict(red)
    noise = float((lab == -1).mean())
    topic, k = assign(lab)
    return topic, k, noise, lab


def score(topic, k):
    cnt = pd.crosstab(p.week, topic).reindex(columns=range(k), fill_value=0); tot = cnt.sum(1)
    obs = cnt.shift(1).rolling(4).sum(); t4 = tot.shift(1).rolling(4).sum()
    base = cnt.shift(5).rolling(8).sum().div(tot.shift(5).rolling(8).sum(), axis=0)
    z = (obs - base.mul(t4, axis=0)) / np.sqrt(base.mul(t4, axis=0).clip(lower=1))
    if LABEL == "overlap":
        wc = cnt.shift(-4).rolling(8).sum(); wt = tot.shift(-4).rolling(8).sum()
        prev = cnt.shift(5).rolling(12).sum().div(tot.shift(5).rolling(12).sum(), axis=0)
    else:
        wc = cnt.shift(-7).rolling(8).sum(); wt = tot.shift(-7).rolling(8).sum()
        prev = cnt.shift(1).rolling(12).sum().div(tot.shift(1).rolling(12).sum(), axis=0)
    real = ((wc.div(wt, axis=0) >= 1.5 * prev) & (wc >= MIN_DOCS)).where(prev.notna() & wc.notna())
    weeks = [w for w in real.index if w >= pd.Timestamp(FIT_END) and real.loc[w].notna().all() and z.loc[w].notna().all()]
    top5 = z.rank(axis=1, ascending=False) <= 5
    prec = np.mean([real.loc[w][top5.loc[w]].mean() for w in weeks]); base_rate = np.mean([real.loc[w].mean() for w in weeks])
    return prec, base_rate, len(weeks), z, top5


def size_stats(topic, k):
    s = pd.Series(topic[fit]).value_counts().reindex(range(k), fill_value=0)
    per_week = s / pd.Series(p.week[fit]).nunique()
    return float(per_week.median()), float(s.max() / s.sum())


def names(topic, k, n=3):
    cv = CountVectorizer(ngram_range=(1, 2), min_df=3, stop_words=list(ENGLISH_STOP_WORDS | {"language", "model", "models", "large", "llm", "llms", "using", "based", "via"}))
    M = cv.fit_transform(p.title[fit]); v = np.array(cv.get_feature_names_out())
    cls = np.vstack([np.asarray(M[(topic[fit] == j)].sum(0)).ravel() for j in range(k)])
    tf = cls / np.maximum(cls.sum(1, keepdims=True), 1) * np.log(1 + cls.sum(1).mean() / np.maximum(cls.sum(0), 1))
    return {j: " · ".join(v[np.argsort(-tf[j])[:n]]) for j in range(k)}


events = json.load(open(HERE.parent / "early_hotspots" / "events.json"))["events"]
txt = (p.title + " " + p.abstract)
configs = [("kmeans", k) for k in (25, 50, 100, 200)] + [("hdbscan", m) for m in (15, 30, 60, 120)]
rows, results = [], {}
for method, param in configs:
    topic, k, noise, lab = run(method, param)
    prec, br, nw, z, top5 = score(topic, k)
    med_week, biggest = size_stats(topic, k)
    row = {"method": f"{method} {'K' if method == 'kmeans' else 'min_size'}={param}", "topics": k, "noise %": f"{noise:.0%}",
           "median papers/topic/week": round(med_week, 1), "largest topic share": f"{biggest:.0%}",
           "top-5 precision": f"{prec:.0%}", "random": f"{br:.1%}", "lift": round(prec / br, 1) if br else None, "eval weeks": nw}
    if not NULL:
        nm = names(topic, k)
        for ev in events:
            d = pd.Timestamp(ev["date"])
            if d < pd.Timestamp(FIT_END):
                continue
            rx = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in ev["terms"]) + r")(?![a-z0-9])", re.I)
            hit = topic[(txt.str.contains(rx) & (p.week >= d) & (p.week < d + pd.Timedelta(weeks=12))).to_numpy()]
            if len(hit) < 5:
                continue
            j = int(pd.Series(hit).value_counts().index[0]); share = (hit == j).mean()
            t5 = top5[j]; a8 = t5[(t5.index >= d) & (t5.index < d + pd.Timedelta(weeks=8))].mean(); b8 = t5[(t5.index >= d - pd.Timedelta(weeks=8)) & (t5.index < d)].mean()
            row[f"{ev['name'][:12]}: concentration"] = f"{share:.0%}"
            row[f"{ev['name'][:12]}: top-5 before/after"] = f"{b8:.0%}/{a8:.0%}"
            row[f"{ev['name'][:12]}: topic"] = nm[j]
    rows.append(row); results[(method, param)] = topic
    print(row, flush=True)
tag = ("null" if NULL else f"real_seed{SEED}") + ("" if LABEL == "overlap" else "_future")
pd.DataFrame(rows).to_csv(R / f"compare_{tag}.csv", index=False)
np.savez_compressed(R / f"assignments_{tag}.npz", **{f"{m}_{q}": t for (m, q), t in results.items()})
