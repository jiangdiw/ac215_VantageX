"""Four simple figures for the team showcase, one message each. Reads results saved by topic_trends/ and grpo_backtest/."""
import json, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

HERE = Path(__file__).parent; EXP = HERE.parent; OUT = HERE / "figures"
R1 = pd.Timestamp("2025-01-20")
plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})

def mark_r1(a, y):
    a.axvline(R1, color="gray", ls="--", lw=1); a.text(R1, y, " DeepSeek-R1 released", color="gray", fontsize=9, va="top")

# 1. The trend exists: share of cs.CL papers in the reasoning topic
cnt = pd.read_csv(EXP / "topic_trends/data/topic_week_counts.csv", index_col=0, parse_dates=True); cnt.columns = cnt.columns.astype(int)
share = (cnt[13] / cnt.sum(axis=1) * 100)
fig, a = plt.subplots(figsize=(9, 3.6))
a.plot(share.index, share, color="#bbb", lw=1, label="weekly")
a.plot(share.index, share.rolling(4, min_periods=1).mean(), color="#e63946", lw=3, label="4-week average")
mark_r1(a, share.max() * 1.05)
a.set_ylabel("% of cs.CL papers"); a.legend(frameon=False, loc="upper left")
a.set_title("Topic 'reasoning / chain-of-thought' (found by clustering): share of new papers", loc="left")
fig.tight_layout(); fig.savefig(OUT / "1_trend.png", dpi=130); plt.close(fig)

# 2. Task A: rank of that topic among 50 topics each week (z-score of excess papers)
rank = pd.read_csv(EXP / "topic_trends/report/nowcast_t13_rank.csv", index_col=0, parse_dates=True)["z-score"]
fig, a = plt.subplots(figsize=(9, 3.6))
a.axhspan(0.5, 5.5, color="#2a9d8f", alpha=0.12, lw=0); a.text(rank.index[0], 3, " top 5", color="#2a9d8f", va="center")
a.plot(rank.index, rank, "-o", color="#e63946", lw=2.5)
mark_r1(a, 30)
a.set_ylim(40, 0.5); a.set_ylabel("rank (1 = rising most)")
a.set_title("'What is rising now?' Weekly rank of the reasoning topic among 50 topics", loc="left")
fig.tight_layout(); fig.savefig(OUT / "2_rising_now.png", dpi=130); plt.close(fig)

# 3. Task B: GRPO on GitHub vs arXiv vs HF Daily Papers (share, scaled to each source's peak)
s = pd.read_csv(EXP / "grpo_backtest/all_sources_weekly.csv", index_col=0, parse_dates=True)
fig, a = plt.subplots(figsize=(9, 3.6))
for src, lab, c in [("gh", "GitHub new repos", "#2a9d8f"), ("ax", "arXiv papers", "#1d3557"), ("hf", "HF Daily Papers", "#f4a261")]:
    v = s[f"{src}_grpo"] / s[f"{src}_total"]; v = v.rolling(2, min_periods=1).mean()
    a.plot(v.index, v / v.max(), lw=3 if src == "gh" else 2, color=c, label=lab)
mark_r1(a, 1.08)
a.set_ylim(-0.03, 1.12); a.set_yticks([0, 0.5, 1]); a.set_ylabel("relative level (peak = 1)")
a.legend(frameon=False, loc="upper left")
a.set_title("Mentions of GRPO: GitHub reacts in the release week, papers ~5 weeks later", loc="left")
fig.tight_layout(); fig.savefig(OUT / "3_github_first.png", dpi=130); plt.close(fig)

# 4. Task C: the MS3 doc's take-off label is just as 'predictable' on random topics
real = json.load(open(EXP / "topic_trends/report/metrics_doc.json"))["results"]["logistic regression"]["ROC-AUC"]
null = json.load(open(EXP / "topic_trends/report/null_test_metrics_doc.json"))["results"]["logistic regression"]["ROC-AUC"]
fig, a = plt.subplots(figsize=(7, 3.4))
bars = a.bar(["real topics", "random topics\n(should be 0.5)"], [real, null], color=["#1d3557", "#e63946"], width=0.5)
for b, v in zip(bars, [real, null]):
    a.text(b.get_x() + b.get_width() / 2, v + 0.02, f"{v:.2f}", ha="center", fontsize=12)
a.axhline(0.5, color="gray", ls="--", lw=1); a.text(1.3, 0.51, "chance", color="gray", fontsize=9)
a.set_ylim(0, 1.05); a.set_ylabel("ROC-AUC")
a.set_title("Doc's take-off label: the model scores higher on random topics", loc="left", fontsize=11)
fig.tight_layout(); fig.savefig(OUT / "4_label_problem.png", dpi=130); plt.close(fig)
print("ok")
