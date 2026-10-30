"""Weekly rank (by burst z, among terms with >= 5 docs in the window) of each event term, to see signals below the top 20."""
import json, numpy as np, pandas as pd
from pathlib import Path
from burst import weekly_doc_freq, burst_z
from evaluate import load_arxiv, load_hn  # reuses loaders (runs nothing heavy at import? see guard below)

HERE = Path(__file__).parent; R = HERE / "results"
events = json.load(open(HERE / "events.json"))["events"]
out = []
for name, df in {"arXiv": load_arxiv(), "HN": load_hn()}.items():
    mat, docs = weekly_doc_freq(df)
    z, obs = burst_z(mat, docs, 2, 8)
    zz = z.where(obs >= 5)
    rank = zz.rank(axis=1, ascending=False)
    for ev in events[1:]:
        d = pd.Timestamp(ev["date"])
        for t in ev["terms"]:
            if t not in rank.columns:
                continue
            for w in rank.index[(rank.index >= d - pd.Timedelta(weeks=8)) & (rank.index <= d + pd.Timedelta(weeks=18))]:
                out.append({"source": name, "event": ev["name"], "term": t, "week_rel": (w - d).days // 7,
                            "rank": rank.at[w, t], "docs_2wk": obs.at[w, t]})
r = pd.DataFrame(out); r.to_csv(R / "rank_paths.csv", index=False)
for (src, ev, t), g in r.groupby(["source", "event", "term"]):
    g = g.set_index("week_rel")
    best_before = g.loc[g.index < 0, "rank"].min()
    first100 = g.index[(g["rank"] <= 100)].min() if (g["rank"] <= 100).any() else None
    line = " ".join(f"{int(w):+d}:{'—' if pd.isna(x) else int(x)}" for w, x in g["rank"].items() if -4 <= w <= 16 and w % 2 == 0)
    print(f"{src:5s} {t:18s} best rank before event: {('—' if pd.isna(best_before) else int(best_before)):>4}  first week in top 100: {first100}  | {line}")
