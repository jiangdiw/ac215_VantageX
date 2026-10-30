"""Topics: KMeans on Qwen embeddings, fit ONLY on the training period (no look-ahead), then name each topic.

Papers after FIT_END are assigned to the nearest existing centroid, as a live system would do.
Also computes a 3D UMAP layout (display only) and the topic x week volume table.
"""
import json, numpy as np, pandas as pd
from pathlib import Path
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import CountVectorizer, ENGLISH_STOP_WORDS
import umap

D = Path(__file__).parent / "data"
K, FIT_END, SEED = 50, "2025-02-01", 42
df = pd.read_parquet(D / "papers.parquet")
X = np.load(D / "emb_qwen3_0p6b.npy")
fit = (df.published < FIT_END).to_numpy()

km = KMeans(n_clusters=K, n_init=10, random_state=SEED).fit(X[fit])
C = km.cluster_centers_ / np.linalg.norm(km.cluster_centers_, axis=1, keepdims=True)
sims = X @ C.T
df["topic"] = sims.argmax(1)
df["sim_to_centroid"] = sims.max(1)

# Topic names: class-based TF-IDF on titles (terms frequent in this topic, rare elsewhere), fit period only.
extra = {"language", "model", "models", "large", "llm", "llms", "based", "using", "learning", "approach", "study",
         "towards", "new", "via", "analysis", "framework", "evaluating", "evaluation", "benchmark", "task", "tasks"}
cv = CountVectorizer(ngram_range=(1, 2), min_df=5, stop_words=list(ENGLISH_STOP_WORDS | extra))
M = cv.fit_transform(df.title[fit])
terms = np.array(cv.get_feature_names_out())
cls = np.vstack([np.asarray(M[(df.topic[fit] == k).to_numpy()].sum(0)).ravel() for k in range(K)])
tf = cls / np.maximum(cls.sum(1, keepdims=True), 1)
idf = np.log(1 + cls.sum(1).mean() / np.maximum(cls.sum(0), 1))
names = {}
for k in range(K):
    top = [terms[i] for i in np.argsort(-(tf[k] * idf))[:12]]
    picked = []
    for t in top:  # drop unigrams already covered by a picked bigram
        if not any(t in p or p in t for p in picked):
            picked.append(t)
        if len(picked) == 3:
            break
    names[k] = f"T{k:02d} " + " · ".join(picked)

# 3D layout for display (fit on all papers; only used for pictures, never for features).
xyz = umap.UMAP(n_components=3, n_neighbors=30, min_dist=0.1, metric="cosine", random_state=SEED).fit_transform(X)
df[["x", "y", "z"]] = xyz
df["topic_name"] = df.topic.map(names)
df.drop(columns=["abstract"]).to_parquet(D / "papers_topics.parquet", index=False)
json.dump(names, open(D / "topic_names.json", "w"), indent=1)

vol = df.pivot_table(index="week", columns="topic", values="id", aggfunc="count", fill_value=0)
vol.to_csv(D / "topic_week_counts.csv")
print("papers per topic (fit period): min", np.bincount(df.topic[fit]).min(), "median", int(np.median(np.bincount(df.topic[fit]))))
for k in range(K):
    print(names[k], "|", int((df.topic == k).sum()))
