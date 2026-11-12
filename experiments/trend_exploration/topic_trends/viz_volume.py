"""Static figures for the report: 2D topic map, volume heatmap ('explosion' view), and take-off small multiples."""
import json, re, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

HERE = Path(__file__).parent; D = HERE / "data"; R = HERE / "report"
pt = pd.read_parquet(D / "papers_topics.parquet")
ab = pd.read_parquet(D / "papers.parquet", columns=["id", "abstract"])
pt = pt.merge(ab, on="id")
names = {int(k): v for k, v in json.load(open(D / "topic_names.json")).items()}
cnt = pd.read_csv(D / "topic_week_counts.csv", index_col=0, parse_dates=True); cnt.columns = cnt.columns.astype(int)
share = cnt.div(cnt.sum(1), axis=0)
panel = pd.read_parquet(D / "panel.parquet")
SPLIT = pd.Timestamp("2025-02-03")

# Which topic absorbed the GRPO / R1 papers?
rx = re.compile(r"\bGRPO\b|group relative policy optimi[sz]ation|DeepSeek[- ]?R1", re.I)
pt["grpo_r1"] = (pt.title + " " + pt.abstract).str.contains(rx)
g = pt[pt.grpo_r1].topic.value_counts()
grpo_topic = int(g.index[0])
stats = {"grpo_r1_papers": int(pt.grpo_r1.sum()), "grpo_r1_top_topics": {names[int(k)]: int(v) for k, v in g.head(5).items()},
         "grpo_topic": names[grpo_topic]}

# 1. 2D map (first two UMAP axes) with topic labels
fig, a = plt.subplots(figsize=(12, 9))
cmap = plt.get_cmap("tab20")
a.scatter(pt.x, pt.y, s=1.5, c=[cmap(k % 20) for k in pt.topic], alpha=0.35, linewidths=0)
cent = pt.groupby("topic")[["x", "y"]].median()
for k, r in cent.iterrows():
    a.text(r.x, r.y, names[k].split(" ", 1)[1], fontsize=6.5, ha="center",
           bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="#e63946" if k == grpo_topic else "none", alpha=0.75))
sub = pt[pt.grpo_r1]
a.scatter(sub.x, sub.y, s=7, c="#e63946", label=f"papers mentioning GRPO / DeepSeek-R1 (n={len(sub)})")
a.legend(loc="lower left"); a.set_xticks([]); a.set_yticks([])
a.set_title("Topic map: 14.5k arXiv cs.CL papers (Sep 2024 – Apr 2025), Qwen3 embeddings → UMAP, 50 KMeans topics")
fig.tight_layout(); fig.savefig(R / "topic_map.png", dpi=130); plt.close(fig)

# 2. heatmap: share relative to the topic's own fit-period average (log2), topics sorted by when they peak
base = share[share.index < SPLIT].mean()
rel = np.log2((share.rolling(2, min_periods=1).mean() + 1e-4) / (base + 1e-4))
order = rel.loc[SPLIT:].max().sort_values(ascending=False).index  # most-exploding (after split) at top
fig, a = plt.subplots(figsize=(13, 11))
im = a.imshow(rel[order].T, aspect="auto", cmap="RdBu_r", vmin=-1.5, vmax=1.5, interpolation="nearest")
a.set_yticks(range(len(order))); a.set_yticklabels([names[k] for k in order], fontsize=7)
for lbl in a.get_yticklabels():
    if lbl.get_text() == names[grpo_topic]: lbl.set_color("#e63946"); lbl.set_fontweight("bold")
xt = list(range(0, len(rel), 4)); a.set_xticks(xt); a.set_xticklabels([rel.index[i].strftime("%Y-%m-%d") for i in xt], rotation=45, fontsize=8)
a.axvline(list(rel.index).index(SPLIT) - 0.5, color="k", lw=1.2, ls="--")
a.text(list(rel.index).index(SPLIT), len(order) + 2.2, " test period →", fontsize=9)
fig.colorbar(im, ax=a, shrink=0.6, label="log2(share / topic's Sep–Jan average)   +1 = doubled")
a.set_title("Topic heat over time (2-week smoothed). Topics sorted by their biggest rise after Feb 2025")
fig.tight_layout(); fig.savefig(R / "heatmap.png", dpi=120); plt.close(fig)

# 3. small multiples: GRPO topic + 5 topics with the most take-off weeks in the test period
te_pos = panel[(panel.week >= SPLIT)].groupby("topic").y.sum().sort_values(ascending=False)
show = [grpo_topic] + [k for k in te_pos.index if k != grpo_topic][:5]
lab = panel.pivot(index="week", columns="topic", values="y")
fig, axs = plt.subplots(3, 2, figsize=(14, 9.5), sharex=True)
for a, k in zip(axs.ravel(), show):
    a.bar(cnt.index, cnt[k], width=5, color="#a8dadc", label="papers / week")
    b = a.twinx(); b.plot(share.index, share[k] * 100, color="#1d3557", lw=2, label="share %")
    for w in lab.index[lab[k] == 1]:
        a.axvspan(w, w + pd.Timedelta(days=13), color="#f4a261", alpha=0.3, lw=0)
    a.axvline(pd.Timestamp("2025-01-20"), color="gray", ls="--", lw=1)
    a.set_title(("★ " if k == grpo_topic else "") + names[k] + f"   (take-off weeks: {int(lab[k].sum())})", fontsize=9, loc="left")
    a.set_ylabel("papers"); b.set_ylabel("share %")
axs[0, 0].legend(loc="upper left", fontsize=7)
fig.suptitle("Heat 'explosions': weekly papers (bars), share of all cs.CL papers (line), orange = take-off label (next 2 weeks ≥ 2× max(previous 4, previous 12)), dashed = DeepSeek-R1", fontsize=10)
fig.tight_layout(); fig.savefig(R / "takeoff_topics.png", dpi=120); plt.close(fig)
json.dump(stats, open(R / "grpo_stats.json", "w"), indent=1)
print(json.dumps(stats, indent=1))
