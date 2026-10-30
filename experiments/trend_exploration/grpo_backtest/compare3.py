"""GitHub vs arXiv vs HF Daily Papers: when does each concept start rising? (weekly shares, scaled to own max)"""
import pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

HERE = Path(__file__).parent
CONCEPTS = {"grpo": "GRPO", "r1": "DeepSeek-R1", "reasoning_rl": "Reasoning + RL"}
base = pd.read_csv(HERE / "hf_vs_arxiv_weekly.csv", parse_dates=["week_start"]).set_index("week_start")
gh = pd.read_csv(HERE / "github_weekly.csv", parse_dates=["week_start"]).set_index("week_start").add_prefix("gh_")
df = base.join(gh, how="inner")
SOURCES = {"gh": ("GitHub new repos", "gh_total", "#2a9d8f"), "ax": ("arXiv", "ax_total", "#1f4e79"),
           "hf": ("HF Daily Papers", "hf_total", "#e76f51")}

def onset(count, total):
    share = count / total
    b = share[share.index < "2025-01-01"].mean()
    c2, s2 = count.rolling(2).sum(), count.rolling(2).sum() / total.rolling(2).sum()
    hit = s2[(s2 >= 3 * max(b, 1e-12)) & (c2 >= 3)]
    return (hit.index[0] - pd.Timedelta(days=7)).date() if len(hit) else None

print(df[["gh_total", *[f"gh_{k}" for k in CONCEPTS]]].to_string())
print("\nonset week (2-week share >= 3x December baseline, >= 3 items):")
print(f"{'':15s}" + "".join(f"{v[0]:>20s}" for v in SOURCES.values()))
for k, name in CONCEPTS.items():
    print(f"{name:15s}" + "".join(f"{str(onset(df[f'{s}_{k}'], df[tot])):>20s}" for s, (_, tot, _) in SOURCES.items()))

fig, axes = plt.subplots(3, 1, figsize=(11, 8.5), sharex=True)
for a, (k, name) in zip(axes, CONCEPTS.items()):
    for s, (label, tot, color) in SOURCES.items():
        share = df[f"{s}_{k}"] / df[tot]
        a.plot(df.index, share / share.max(), "-o", ms=3, lw=2, color=color, label=label)
        o = onset(df[f"{s}_{k}"], df[tot])
        if o: a.axvline(pd.Timestamp(o), color=color, ls=":", lw=1.5)
    a.axvline(pd.Timestamp("2025-01-20"), color="gray", ls="--", lw=1)
    a.text(pd.Timestamp("2025-01-20"), 1.0, " DeepSeek-R1 release", fontsize=8, color="gray", va="top")
    a.set_title(name, fontsize=10, loc="left"); a.set_ylabel("share / max share"); a.set_ylim(-0.05, 1.1)
    a.legend(loc="upper left", fontsize=8)
fig.suptitle("Who rises first? Weekly share of each source, scaled to its own peak (dotted = detected onset)")
fig.tight_layout(); fig.savefig(HERE / "github_arxiv_hf.png", dpi=130)
df.to_csv(HERE / "all_sources_weekly.csv")
