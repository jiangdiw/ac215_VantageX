"""Concept-level trend detection on 24 months of arXiv cs.CL, compared with word level (arXiv only).

A  fine-grained paper concepts: KMeans (K_A clusters) on Qwen embeddings, fit on FIT_END-earlier papers only.
   Candidate = a cluster enters the weekly top-20 bursts after >= 8 weeks outside the top 20.
B  name concepts: when a name first enters the weekly top-50 name bursts, its context vector (mean embedding of the
   papers mentioning it in the 2 weeks before) is compared with existing concepts; cos >= TAU joins that concept,
   otherwise it starts a new concept (= new candidate). Labels count docs of all members that joined by the end of
   the label window. TAU > 1 gives plain word level (no merging) for comparison.
Label (all variants, 'v2'): mean weekly docs in weeks t+4..t+11 >= 50% of the burst level, >= 1/week,
   and >= 2x the level in the 8 weeks before the burst.
NULL=1 shuffles paper dates first.
"""
import json, os, re, numpy as np, pandas as pd
from pathlib import Path
from collections import defaultdict
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import CountVectorizer, ENGLISH_STOP_WORDS
from burst import burst_z, top_terms, name_terms

HERE = Path(__file__).parent; D = HERE / "data"; R = HERE / "results_concepts"; R.mkdir(exist_ok=True)
NULL = os.environ.get("NULL") == "1"; TAU = float(os.environ.get("TAU", "0.9")); K_A = int(os.environ.get("K_A", "300"))
FIT_END = "2024-07-01"; TAG = ("null" if NULL else "real") + ("_robust" if os.environ.get("ROBUST") == "1" else "")
rng = np.random.default_rng(0)

papers = pd.read_parquet(D / "arxiv24_papers.parquet"); E = np.load(D / "arxiv24_emb.npy")
if NULL:
    papers["date"] = rng.permutation(papers.date.to_numpy())
papers["week"] = pd.to_datetime(papers.date).dt.to_period("W-SUN").dt.start_time
WEEKS = sorted(papers.week.unique()); WI = {w: i for i, w in enumerate(WEEKS)}
docs = papers.groupby("week").size().reindex(WEEKS)
events = json.load(open(HERE / "events.json"))["events"]


ROBUST = os.environ.get("ROBUST") == "1"  # pre-burst level = max(previous 8 wk, previous 26 wk) to resist dips


def label_and_feats(series, i):
    burst = series.iloc[i - 2:i].mean(); later = series.iloc[i + 4:i + 12].mean(); pre = series.iloc[i - 10:i - 2].mean()
    if ROBUST:
        pre = max(pre, series.iloc[max(0, i - 28):i - 2].mean())
    y = int(later >= 0.5 * burst and later >= 1.0 and later >= 2 * pre)
    return y, {"log_obs_2wk": np.log1p(series.iloc[i - 2:i].sum()), "log_base_8wk": np.log1p(series.iloc[i - 10:i - 2].sum()),
               "accel": series.iloc[i - 1] - series.iloc[i - 2], "brand_new": int(series.iloc[:i - 2].sum() == 0)}


# ---------------- A: fine-grained paper concepts
fit = (papers.date < FIT_END).to_numpy()
km = KMeans(n_clusters=K_A, n_init=3, random_state=0).fit(E[fit])
C = km.cluster_centers_ / np.linalg.norm(km.cluster_centers_, axis=1, keepdims=True)
sims = E @ C.T; papers["concept"] = sims.argmax(1); papers["sim"] = sims.max(1)
cv = CountVectorizer(ngram_range=(1, 2), min_df=3, stop_words=list(ENGLISH_STOP_WORDS | {"language", "model", "models", "large", "llm", "llms", "using", "based", "via"}))
M = cv.fit_transform(papers.title[fit]); vocab = np.array(cv.get_feature_names_out())
cls = np.vstack([np.asarray(M[(papers.concept[fit] == k).to_numpy()].sum(0)).ravel() for k in range(K_A)])
tfidf = cls / np.maximum(cls.sum(1, keepdims=True), 1) * np.log(1 + cls.sum(1).mean() / np.maximum(cls.sum(0), 1))
cname = {k: " · ".join(vocab[np.argsort(-tfidf[k])[:3]]) for k in range(K_A)}
matA = papers.pivot_table(index="week", columns="concept", values="id", aggfunc="count", fill_value=0).reindex(index=WEEKS, columns=range(K_A), fill_value=0)
zA, obsA = burst_z(matA, docs, 2, 8); topsA = top_terms(zA, obsA, 20, 5)
drift = papers.pivot_table(index="week", columns="concept", values="sim", aggfunc="mean").reindex(index=WEEKS, columns=range(K_A))
rowsA, last_in_top = [], {}
for i, w in enumerate(WEEKS):
    if w not in topsA:
        continue
    for k, zval in topsA[w].items():
        prev = last_in_top.get(k); last_in_top[k] = i
        if prev is not None and i - prev <= 8:
            continue
        if i < 10 or i + 12 > len(WEEKS):
            continue
        y, f = label_and_feats(matA[k], i)
        rowsA.append({"unit": "A", "id": int(k), "name": cname[k], "week": w, "z": zval, **f,
                      "log_size_fit": np.log1p(int((papers.concept[fit] == k).sum())),
                      "drift_2wk": -float(np.nanmean(drift[k].iloc[i - 2:i])), "y": y})
candA = pd.DataFrame(rowsA)

# ---------------- B: names merged by context (online); TAU > 1 = word level
doc_names = [name_terms(t) for t in (papers.title + ". " + papers.abstract)]
inv = defaultdict(list)
for di, ns in enumerate(doc_names):
    for n in ns:
        inv[n].append(di)
inv = {n: np.array(ix) for n, ix in inv.items() if len(ix) >= 10}
pw = papers.week.map(WI).to_numpy()
matN = pd.DataFrame({n: np.bincount(pw[ix], minlength=len(WEEKS)) for n, ix in inv.items()}, index=WEEKS)
zN, obsN = burst_z(matN, docs, 2, 8); topsN = top_terms(zN, obsN, 50, 5)


def run_B(tau):
    concepts = []  # dicts: vec, members[(name, week_index)], first_week, first_name
    seen = set()
    for i, w in enumerate(WEEKS):
        if w not in topsN:
            continue
        for n, zval in topsN[w].items():
            if n in seen:
                continue
            seen.add(n)
            ix = inv[n]; ctx = ix[(pw[ix] >= i - 2) & (pw[ix] < i)]
            if len(ctx) < 3:
                ctx = ix[pw[ix] < i]
            if len(ctx) == 0:
                continue
            v = E[ctx].mean(0); v /= np.linalg.norm(v)
            best, bs = None, -1
            for c in concepts:
                s = float(c["vec"] @ v)
                if s > bs:
                    best, bs = c, s
            if best is not None and bs >= tau:
                best["members"].append((n, i)); m = best["vec"] * (len(best["members"]) - 1) + v; best["vec"] = m / np.linalg.norm(m)
            else:
                concepts.append({"vec": v, "members": [(n, i)], "first_week": i, "first_name": n, "z": zval})
    rows = []
    for c in concepts:
        i = c["first_week"]
        if i < 10 or i + 12 > len(WEEKS):
            continue
        members_label = [n for n, j in c["members"] if j <= i + 11]
        docs_union = np.unique(np.concatenate([inv[n] for n in members_label]))
        series_label = pd.Series(np.bincount(pw[docs_union], minlength=len(WEEKS)), index=WEEKS)
        y, _ = label_and_feats(series_label, i)
        _, f = label_and_feats(matN[c["first_name"]], i)  # features: only the name known at t
        rows.append({"unit": "B", "id": c["first_name"], "name": ", ".join(members_label[:6]), "week": WEEKS[i],
                     "z": c["z"], **f, "n_members_by_label_end": len(members_label), "y": y})
    return pd.DataFrame(rows), concepts


candB, conceptsB = run_B(TAU)
candW, _ = run_B(9.0)  # word level, no merging
for nm, c in [("A_paper_concepts", candA), ("B_name_concepts", candB), ("W_words", candW)]:
    c.to_csv(R / f"cand_{nm}_{TAG}.csv", index=False)
    print(f"[{TAG}] {nm}: candidates {len(c)}, positive rate {c.y.mean():.1%}")
if not NULL:
    multi = [c for c in conceptsB if len(c["members"]) > 1]
    print(f"B merged concepts with >1 name: {len(multi)}; examples:")
    for c in sorted(multi, key=lambda c: -len(c["members"]))[:12]:
        print("   ", ", ".join(n for n, _ in c["members"][:10]))
    # event timing for A (event concept = cluster holding most papers that mention the event terms; evaluation only)
    out = []
    for ev in events:
        d = pd.Timestamp(ev["date"])
        rx = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(t) for t in ev["terms"]) + r")(?![a-z0-9])", re.I)
        hit = papers[(papers.title + " " + papers.abstract).str.contains(rx) & (papers.week >= d)]
        if hit.empty or d < WEEKS[10]:
            out.append({"event": ev["name"], "A concept": "n/a", "A first top-20": "n/a", "A best rank 8 wk before": "n/a"}); continue
        k = int(hit.concept.value_counts().index[0])
        rank = zA.where(obsA >= 5).rank(axis=1, ascending=False)[k]
        win = [w for w in WEEKS if d - pd.Timedelta(weeks=26) <= w <= d + pd.Timedelta(weeks=26) and w in topsA and k in topsA[w].index]
        before = rank[(rank.index >= d - pd.Timedelta(weeks=8)) & (rank.index < d)]
        out.append({"event": ev["name"], "A concept": cname[k],
                    "A first top-20": f"{win[0].date()} ({(win[0] - d).days // 7:+d} wk)" if win else "not in top-20",
                    "A best rank 8 wk before": "—" if before.dropna().empty else int(before.min())})
    ev_t = pd.DataFrame(out); ev_t.to_csv(R / "event_timing_A.csv", index=False); print(ev_t.to_string(index=False))
    json.dump({str(k): v for k, v in cname.items()}, open(R / "concept_names_A.json", "w"), indent=1)
