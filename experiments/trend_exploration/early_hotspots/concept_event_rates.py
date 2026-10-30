"""For each event's paper concept (A): share of weeks it is in the top-20 bursts - overall, in the 8 weeks before, and the 8 after."""
import json, re, numpy as np, pandas as pd
from pathlib import Path
from sklearn.cluster import KMeans
from burst import burst_z
HERE = Path(__file__).parent; D = HERE / "data"; R = HERE / "results_concepts"
papers = pd.read_parquet(D / "arxiv24_papers.parquet"); E = np.load(D / "arxiv24_emb.npy")
papers["week"] = pd.to_datetime(papers.date).dt.to_period("W-SUN").dt.start_time
WEEKS = sorted(papers.week.unique()); docs = papers.groupby("week").size().reindex(WEEKS)
fit = (papers.date < "2024-07-01").to_numpy()
km = KMeans(n_clusters=300, n_init=3, random_state=0).fit(E[fit])  # same settings/seed as concepts.py
C = km.cluster_centers_ / np.linalg.norm(km.cluster_centers_, axis=1, keepdims=True); papers["concept"] = (E @ C.T).argmax(1)
names = json.load(open(R / "concept_names_A.json"))
mat = papers.pivot_table(index="week", columns="concept", values="id", aggfunc="count", fill_value=0).reindex(index=WEEKS, columns=range(300), fill_value=0)
z, obs = burst_z(mat, docs, 2, 8); top = (z.where(obs >= 5).rank(axis=1, ascending=False) <= 20)
scored = top.index[z.notna().any(axis=1)]
out = []
for ev in json.load(open(HERE / "events.json"))["events"]:
    d = pd.Timestamp(ev["date"])
    if d < scored[0] + pd.Timedelta(weeks=8):
        continue
    rx = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(t) for t in ev["terms"]) + r")(?![a-z0-9])", re.I)
    hit = papers[(papers.title + " " + papers.abstract).str.contains(rx) & (papers.week >= d)]
    k = int(hit.concept.value_counts().index[0]); share_in_k = hit.concept.value_counts(normalize=True).iloc[0]
    t = top.loc[scored, k]
    out.append({"event": ev["name"], "concept": names[str(k)], "event papers in this concept": f"{share_in_k:.0%}",
                "weeks in top-20: overall": f"{t.mean():.0%}",
                "8 wk before": f"{t[(t.index >= d - pd.Timedelta(weeks=8)) & (t.index < d)].mean():.0%}",
                "8 wk after": f"{t[(t.index >= d) & (t.index < d + pd.Timedelta(weeks=8))].mean():.0%}"})
o = pd.DataFrame(out); print(o.to_string(index=False)); o.to_csv(R / "event_rates_A.csv", index=False)
