"""Candidate table: one row per (source, name) at the first week the name enters that source's weekly top-20 bursts.

Label 'sustained': in weeks t+4 .. t+11 (skipping the first month) the name's average weekly docs are still
>= 50% of its average weekly docs in the burst window (t-2, t-1), and >= 1 doc/week.
Features use only data before week t. Train: first appearance < SPLIT; test: SPLIT .. last week with 12 future weeks.
NULL=1 shuffles document dates within each source first (no temporal signal left) - a model should drop to ~0.5.
"""
import json, os, re, xml.etree.ElementTree as ET, numpy as np, pandas as pd
from pathlib import Path
from burst import weekly_doc_freq, burst_z, top_terms, name_terms
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score, average_precision_score

HERE = Path(__file__).parent; R = HERE / "results_candidates"; R.mkdir(exist_ok=True)
NULL = os.environ.get("NULL") == "1"
LABEL = os.environ.get("LABEL", "v2")  # v1: later >= 50% of burst; v2: also later >= 2x the pre-burst 8-week level
START, END, SPLIT = "2023-07-03", "2025-06-30", pd.Timestamp("2024-11-04")
K = int(os.environ.get("K", "20"))                       # weekly top-K bursts that create candidates
CATS = os.environ.get("CATS", "cl").split(",")           # arXiv dirs: cl -> raw_arxiv (cs.CL), lg -> raw_arxiv_cslg (cs.LG)
NS = {"a": "http://www.w3.org/2005/Atom"}
AI_HN = re.compile(r"\b(ai|llms?|gpt|chatgpt|openai|anthropic|claude|gemini|llama|deepseek|mistral|qwen|models?|neural|"
                   r"transformers?|agents?|agentic|ml|machine learning|deep learning|copilot|hugging ?face|diffusion|rag|"
                   r"inference|tokens?|prompts?|reasoning|embeddings?|fine-?tun\w*|benchmark\w*)\b", re.I)


def load_arxiv():
    rows = []
    dirs = {"cl": "raw_arxiv", "lg": "raw_arxiv_cslg"}
    files = [f for c in CATS for f in sorted((HERE.parent / "topic_trends" / "data" / dirs[c]).glob("*.xml"))]
    for f in files:
        for e in ET.parse(f).getroot().findall("a:entry", NS):
            title = " ".join(e.findtext("a:title", namespaces=NS).split())
            rows.append({"id": e.findtext("a:id", namespaces=NS).rsplit("/", 1)[-1].split("v")[0],
                         "date": e.findtext("a:published", namespaces=NS)[:10], "title": title,
                         "text": title + ". " + " ".join(e.findtext("a:summary", namespaces=NS).split())})
    df = pd.DataFrame(rows).drop_duplicates("id")
    return df[(df.date >= START) & (df.date <= END)].reset_index(drop=True)


def load_hn():
    rows = []
    for f in sorted((HERE / "data" / "raw_hn").glob("*.json")):
        for h in json.loads(f.read_text())["hits"]:
            rows.append({"id": h["objectID"], "date": h["created_at"][:10], "title": h.get("title") or "",
                         "text": h.get("title") or "", "points": h.get("points") or 0, "comments": h.get("num_comments") or 0})
    df = pd.DataFrame(rows).drop_duplicates("id")
    return df[df.text.str.contains(AI_HN)].reset_index(drop=True)


def weekly_sum(df, values, vocab):
    """term x week sum of a per-document value (e.g. HN points, or 'term is in the title')."""
    week = pd.to_datetime(df.date).dt.to_period("W-SUN").dt.start_time
    acc = {}
    for w, idx in df.groupby(week).groups.items():
        d = {}
        for i in idx:
            for t in values(df.loc[i]):
                if t[0] in vocab:
                    d[t[0]] = d.get(t[0], 0) + t[1]
        acc[w] = d
    return pd.DataFrame(acc).T.reindex(columns=vocab).fillna(0).sort_index()


src = {"arXiv": load_arxiv(), "HN": load_hn()}
rng = np.random.default_rng(0)
if NULL:
    for df in src.values():
        df["date"] = rng.permutation(df["date"].to_numpy())
mats = {}
for name, df in src.items():
    mat, docs = weekly_doc_freq(df, extractor=name_terms)
    mats[name] = (mat, docs)

rows = []
for name, df in src.items():
    mat, docs = mats[name]
    other_mat, _ = mats["HN" if name == "arXiv" else "arXiv"]
    other_mat = other_mat.reindex(index=mat.index, fill_value=0)
    z, obs = burst_z(mat, docs, 2, 8)
    tops = top_terms(z, obs, K)
    vocab = list(mat.columns)
    in_title = weekly_sum(df, lambda r: [(t, 1) for t in name_terms(r.title)], set(vocab)).reindex(index=mat.index, fill_value=0)
    if name == "HN":
        pts = weekly_sum(df, lambda r: [(t, r.points) for t in name_terms(r.text)], set(vocab)).reindex(index=mat.index, fill_value=0)
        com = weekly_sum(df, lambda r: [(t, r.comments) for t in name_terms(r.text)], set(vocab)).reindex(index=mat.index, fill_value=0)
    cum = mat.cumsum()
    first_seen = (cum > 0).idxmax()
    seen = set(); weeks = list(mat.index)
    for w in weeks:
        if w not in tops:
            continue
        i = weeks.index(w)
        for t, zval in tops[w].items():
            if t in seen:
                continue
            seen.add(t)
            if i + 12 > len(weeks) or i < 10:
                continue
            burst = mat[t].iloc[i - 2:i].mean()
            later = mat[t].iloc[i + 4:i + 12].mean()
            pre = mat[t].iloc[i - 10:i - 2].mean()
            other_cols = t in other_mat.columns
            row = {"source": name, "term": t, "week": w, "z": zval, "log_obs_2wk": np.log1p(mat[t].iloc[i - 2:i].sum()),
                   "log_base_8wk": np.log1p(mat[t].iloc[i - 10:i - 2].sum()), "brand_new": int(mat[t].iloc[:i - 2].sum() == 0),
                   "age_weeks": (w - first_seen[t]).days / 7, "accel": mat[t].iloc[i - 1] - mat[t].iloc[i - 2],
                   "other_source_4wk": np.log1p(other_mat[t].iloc[i - 4:i].sum()) if other_cols else 0.0,
                   "other_source_any": int(other_cols and other_mat[t].iloc[:i].sum() > 0),
                   "title_share": in_title[t].iloc[i - 2:i].sum() / max(mat[t].iloc[i - 2:i].sum(), 1),
                   "has_digit": int(any(c.isdigit() for c in t)), "length": len(t),
                   "log_points_2wk": np.log1p(pts[t].iloc[i - 2:i].sum()) if name == "HN" else 0.0,
                   "log_comments_2wk": np.log1p(com[t].iloc[i - 2:i].sum()) if name == "HN" else 0.0,
                   "is_hn": int(name == "HN"),
                   "y": int(later >= 0.5 * burst and later >= 1.0 and (LABEL == "v1" or later >= 2 * pre))}
            rows.append(row)
cand = pd.DataFrame(rows)
tag = ("null" if NULL else "real") + "_" + LABEL + ("" if (K == 20 and CATS == ["cl"]) else f"_k{K}_{'+'.join(CATS)}")
cand.to_csv(R / f"candidates_{tag}.csv", index=False)
F = ["z", "log_obs_2wk", "log_base_8wk", "brand_new", "age_weeks", "accel", "other_source_4wk", "other_source_any",
     "title_share", "has_digit", "length", "log_points_2wk", "log_comments_2wk", "is_hn"]
tr, te = cand[cand.week < SPLIT], cand[cand.week >= SPLIT].copy()
print(f"[{tag}] candidates {len(cand)} (arXiv {sum(cand.source == 'arXiv')}, HN {sum(cand.source == 'HN')}); "
      f"positive rate {cand.y.mean():.1%}; train {len(tr)} / test {len(te)} (test weeks {te.week.min().date()}..{te.week.max().date()})")
models = {"logistic regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.3, class_weight="balanced")),
          "gradient boosting": HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, random_state=0)}
scores = {"random": rng.random(len(te)), "baseline: burst z": te.z.to_numpy(), "baseline: docs last 2 wk": te.log_obs_2wk.to_numpy()}
for m, est in models.items():
    est.fit(tr[F], tr.y); scores[m] = est.predict_proba(te[F])[:, 1]
FREQ = ["log_obs_2wk", "log_base_8wk", "brand_new", "age_weeks"]
for m, cols in [("LR: frequency features only", FREQ), ("LR: frequency + cross-source", FREQ + ["other_source_4wk", "other_source_any"])]:
    est = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.3, class_weight="balanced")).fit(tr[cols], tr.y)
    scores[m] = est.predict_proba(te[cols])[:, 1]

def p_at_k(s, k=5):
    d = te.assign(s=s); return d.groupby("week").apply(lambda g: g.nlargest(k, "s").y.mean(), include_groups=False).mean()
res = pd.DataFrame({m: {"ROC-AUC": roc_auc_score(te.y, s), "PR-AUC": average_precision_score(te.y, s),
                        "precision@5 per week": p_at_k(s)} for m, s in scores.items()}).T
print(res.round(3).to_string())
lr = models["logistic regression"]; coef = pd.Series(lr[-1].coef_[0], index=F).sort_values()
print("LR weights:", coef.round(2).to_dict())
te["p_lr"] = scores["logistic regression"]; te["p_gb"] = scores["gradient boosting"]; te["p_freq"] = scores["LR: frequency features only"]
te.to_csv(R / f"test_scored_{tag}.csv", index=False)
json.dump({"n": len(cand), "pos_rate": cand.y.mean(), "train": len(tr), "test": len(te), "results": res.to_dict(), "lr_coef": coef.to_dict()},
          open(R / f"metrics_{tag}.json", "w"), indent=1, default=float)
