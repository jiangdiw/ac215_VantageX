"""BERTrend-style online topics (arXiv:2411.05930) on 24-month arXiv cs.CL, evaluated like the word-burst detector.

Faithful parts: weekly slices; per slice UMAP(n_components=5, n_neighbors=15) + HDBSCAN(min_cluster_size=2, min_samples=1);
merge a slice topic into the existing topic with the highest cosine between centroids if >= ALPHA (0.7; the existing
topic keeps its first centroid), else create a new topic; popularity p += |D| when updated, else p *= exp(-0.01 * days^2);
signals per week from percentiles of popularity over the topics alive in the last W weeks: < P10 noise,
P10..P50 weak if the popularity slope over the window is > 0, > P50 strong.
Additions for evaluation (the paper reports no metrics): weekly top-20 'emerging' list = weak/strong topics ranked by
popularity slope over the window; candidates/labels/features as in concepts.py (v2 label); NULL=1 shuffles dates.
"""
import json, os, re, numpy as np, pandas as pd, umap
from pathlib import Path
from sklearn.cluster import HDBSCAN

HERE = Path(__file__).parent; D = HERE / "data"; R = HERE / "results_bertrend"; R.mkdir(exist_ok=True)
NULL = os.environ.get("NULL") == "1"; ALPHA = float(os.environ.get("ALPHA", "0.7")); EMB = os.environ.get("EMB", "mpnet")
LAMBDA, W, TOPK = 0.01, 4, 20
TAG = ("null" if NULL else "real") + f"_{EMB}_a{ALPHA}"
p = pd.read_parquet(D / "arxiv24_papers.parquet")
E = np.load(D / ("arxiv24_emb_mpnet.npy" if EMB == "mpnet" else "arxiv24_emb.npy"))
if NULL:
    p["date"] = np.random.default_rng(0).permutation(p.date.to_numpy())
p["week"] = pd.to_datetime(p.date).dt.to_period("W-SUN").dt.start_time
WEEKS = sorted(p.week.unique())

topics = []                      # each: centroid (first), docs list
pop_hist, doc_hist = {}, {}      # topic -> per-week popularity / new docs
last_upd = {}
p["topic"] = -1
for wi, w in enumerate(WEEKS):
    idx = np.where(p.week == w)[0]
    X = E[idx]
    red = umap.UMAP(n_components=5, n_neighbors=15, metric="cosine", random_state=0).fit_transform(X)
    lab = HDBSCAN(min_cluster_size=2, min_samples=1).fit_predict(red)
    updated = {}
    C = np.array([t["c"] for t in topics]) if topics else np.zeros((0, E.shape[1]))
    for k in sorted(set(lab) - {-1}):
        members = idx[lab == k]
        c = E[members].mean(0); c /= np.linalg.norm(c)
        j = -1
        if len(C):
            s = C @ c; j = int(s.argmax()) if s.max() >= ALPHA else -1
        if j == -1:
            topics.append({"c": c}); j = len(topics) - 1; C = np.vstack([C, c[None]])
        updated[j] = updated.get(j, 0) + len(members); p.loc[p.index[members], "topic"] = j
    for j in range(len(topics)):
        prev = pop_hist.get(j, [])
        cur = prev[-1] if prev else 0.0
        if j in updated:
            cur += updated[j]; last_upd[j] = wi
        elif j in last_upd:
            days = 7 * (wi - last_upd[j]); cur *= np.exp(-LAMBDA * days ** 2)
        pop_hist.setdefault(j, [0.0] * wi).append(cur)
        doc_hist.setdefault(j, [0] * wi).append(updated.get(j, 0))
    for j in pop_hist:
        if len(pop_hist[j]) < wi + 1:
            pop_hist[j] += [0.0] * (wi + 1 - len(pop_hist[j])); doc_hist[j] += [0] * (wi + 1 - len(doc_hist[j]))
    if wi % 20 == 0:
        print(w.date(), "topics so far", len(topics), "| this week clusters", len(updated), "noise docs", int((lab == -1).sum()), "/", len(idx), flush=True)

POP = pd.DataFrame(pop_hist, index=WEEKS); DOCS = pd.DataFrame(doc_hist, index=WEEKS)
# signals + weekly emerging list (computed with data up to and including week t-1 -> list for week t)
sig_rows, tops = [], {}
x = np.arange(W)
for i in range(W + 1, len(WEEKS)):
    win = POP.iloc[i - W:i]                     # weeks t-W .. t-1
    alive = win.columns[(win > 0).any()]
    cur = win.iloc[-1][alive]
    p10, p50 = np.percentile(cur, 10), np.percentile(cur, 50)
    slope = pd.Series(np.polyfit(x, win[alive].to_numpy(), 1)[0], index=alive)
    weak = alive[(cur >= p10) & (cur <= p50) & (slope > 0)]
    strong = alive[cur > p50]
    cand = slope[list(weak) + list(strong)].sort_values(ascending=False)
    tops[WEEKS[i]] = cand.head(TOPK)
    sig_rows.append({"week": WEEKS[i], "alive": len(alive), "weak": len(weak), "strong": len(strong)})
sig = pd.DataFrame(sig_rows)
print(f"[{TAG}] topics {len(topics)}; median alive/week {sig.alive.median():.0f}, weak {sig.weak.median():.0f}, strong {sig.strong.median():.0f}; "
      f"docs assigned to a topic {(p.topic >= 0).mean():.0%}")

def label_and_feats(s, i):
    burst = s.iloc[i - 2:i].mean(); later = s.iloc[i + 4:i + 12].mean(); pre = s.iloc[i - 10:i - 2].mean()
    return int(later >= 0.5 * burst and later >= 1.0 and later >= 2 * pre), {
        "log_obs_2wk": np.log1p(s.iloc[i - 2:i].sum()), "log_base_8wk": np.log1p(s.iloc[i - 10:i - 2].sum()),
        "accel": s.iloc[i - 1] - s.iloc[i - 2], "brand_new": int(s.iloc[:i - 2].sum() == 0)}

rows, seen = [], set()
for w, t in tops.items():
    i = WEEKS.index(w)
    for j, sl in t.items():
        if j in seen:
            continue
        seen.add(j)
        if i < 10 or i + 12 > len(WEEKS):
            continue
        y, f = label_and_feats(DOCS[j], i)
        rows.append({"unit": "BERTrend", "id": int(j), "week": w, "z": sl, **f, "log_pop": np.log1p(POP[j].iloc[i - 1]), "y": y})
cand = pd.DataFrame(rows); cand.to_csv(R / f"cand_{TAG}.csv", index=False)
print(f"[{TAG}] candidates {len(cand)}, positive rate {cand.y.mean():.1%}")

if not NULL:
    txt = p.title + " " + p.abstract; out = []
    for ev in json.load(open(HERE / "events.json"))["events"]:
        d = pd.Timestamp(ev["date"])
        if d < WEEKS[W + 9]:
            out.append({"event": ev["name"], "BERTrend first in weekly top-20": "n/a (before scored weeks)"}); continue
        rx = re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in ev["terms"]) + r")(?![a-z0-9])", re.I)
        hit = p[txt.str.contains(rx) & (p.week >= d) & (p.week < d + pd.Timedelta(weeks=26)) & (p.topic >= 0)]
        if hit.empty:
            out.append({"event": ev["name"], "BERTrend first in weekly top-20": "no topic holds event papers"}); continue
        vc = hit.topic.value_counts(); ks = list(vc.index[:3])   # the 3 topics holding most event papers
        first = next(((w, k) for w in tops if d - pd.Timedelta(weeks=26) <= w <= d + pd.Timedelta(weeks=26) for k in ks if k in tops[w].index), None)
        flagged = pd.Series({w: any(k in tops[w].index for k in ks) for w in tops})
        b8 = flagged[(flagged.index >= d - pd.Timedelta(weeks=8)) & (flagged.index < d)].mean()
        a8 = flagged[(flagged.index >= d) & (flagged.index < d + pd.Timedelta(weeks=8))].mean()
        out.append({"event": ev["name"], "event papers in top-3 topics": f"{vc.iloc[:3].sum()}/{len(hit)}",
                    "weeks flagged: overall": f"{flagged.mean():.0%}", "8 wk before": f"{b8:.0%}", "8 wk after": f"{a8:.0%}",
                    "BERTrend first in weekly top-20": f"{first[0].date()} ({(first[0] - d).days // 7:+d} wk)" if first else "not in top-20"})
    o = pd.DataFrame(out); print(o.to_string(index=False)); o.to_csv(R / f"event_timing_{TAG}.csv", index=False)
