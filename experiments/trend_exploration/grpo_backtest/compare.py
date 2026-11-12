"""Compare when GRPO / R1 / reasoning-RL start rising on HF Daily Papers vs arXiv (weekly)."""
import json, re, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

HERE = Path(__file__).parent
PATTERNS = {
    "grpo": re.compile(r"\bGRPO\b|group relative policy optimi[sz]ation", re.I),
    "r1": re.compile(r"DeepSeek[- ]?R1\b|\bR1-(Zero|style|like)\b|\bR1\b(?=[^.]{0,40}reason)"),
    "reasoning_rl": re.compile(r"(?=.*(reinforcement learning|\bRL\b))(?=.*reason)", re.I | re.S),
}

rows = []
for f in sorted((HERE / "hf_raw").glob("*.json")):
    for item in json.loads(f.read_text()):
        p = item.get("paper", {})
        text = " ".join([p.get("title") or "", p.get("summary") or "", " ".join(p.get("ai_keywords") or [])])
        rows.append({"day": f.stem, "id": p.get("id"), **{k: bool(rx.search(text)) for k, rx in PATTERNS.items()}})
hf = pd.DataFrame(rows).drop_duplicates("id")
hf["week_start"] = pd.to_datetime(hf.day).dt.to_period("W-SUN").dt.start_time
hfw = hf.groupby("week_start").agg(hf_total=("id", "size"), **{f"hf_{k}": (k, "sum") for k in PATTERNS})

ax_ = pd.read_csv(HERE / "weekly_counts.csv", parse_dates=["week_start"]).rename(columns={"concept": "grpo"})
ax_ = ax_.merge(pd.read_csv(HERE / "weekly_concepts.csv", parse_dates=["week_start"]), on="week_start")
ax_ = ax_.set_index("week_start").add_prefix("ax_")
df = hfw.join(ax_, how="inner")
df = df[(df.index >= "2024-12-02") & (df.index <= "2025-04-28")]
for k in PATTERNS:
    df[f"hf_{k}_pct"] = df[f"hf_{k}"] / df.hf_total * 100
    df[f"ax_{k}_per10k"] = df[f"ax_{k}"] / df.ax_total * 1e4

pd.set_option("display.width", 220)
show = ["hf_total", *[f"hf_{k}" for k in PATTERNS], "ax_total", *[f"ax_{k}" for k in PATTERNS]]
print(df[show].to_string())

# Onset: first week whose 2-week share is >= 3x the December baseline, with >= 3 papers in those 2 weeks.
def onset(count, total, scale):
    share = count / total * scale
    base = share[share.index < "2025-01-01"].mean()
    c2, s2 = count.rolling(2).sum(), count.rolling(2).sum() / total.rolling(2).sum() * scale
    hit = s2[(s2 >= 3 * max(base, 1e-9)) & (c2 >= 3)]
    return (hit.index[0] - pd.Timedelta(days=7)).date() if len(hit) else None, round(base, 2)
print("\nonset (start of first qualifying 2-week window), December baseline share:")
for k in PATTERNS:
    print(f"  {k:13s} HF: {onset(df[f'hf_{k}'], df.hf_total, 100)}   arXiv: {onset(df[f'ax_{k}'], df.ax_total, 1e4)}")

titles = {"grpo": "GRPO", "r1": "DeepSeek-R1", "reasoning_rl": "Reasoning + RL"}
fig, axes = plt.subplots(3, 1, figsize=(11, 8.5), sharex=True)
for a, k in zip(axes, PATTERNS):
    a.plot(df.index, df[f"hf_{k}_pct"], "-o", ms=3, color="#e76f51", lw=2, label="HF Daily Papers: % of featured papers")
    a.set_ylabel("% HF Daily", color="#e76f51")
    b = a.twinx()
    b.plot(df.index, df[f"ax_{k}_per10k"], "-s", ms=3, color="#1f4e79", lw=2, label="arXiv: per 10k AI papers")
    b.set_ylabel("per 10k arXiv", color="#1f4e79")
    a.axvline(pd.Timestamp("2025-01-20"), color="gray", ls="--", lw=1)
    a.text(pd.Timestamp("2025-01-20"), a.get_ylim()[1] * 0.85, " DeepSeek-R1 release", fontsize=8, color="gray")
    a.set_title(titles[k], fontsize=10, loc="left")
    h1, l1 = a.get_legend_handles_labels(); h2, l2 = b.get_legend_handles_labels()
    a.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8)
fig.suptitle("Who rises first? HF Daily Papers vs arXiv, weekly, Dec 2024 - Apr 2025")
fig.tight_layout(); fig.savefig(HERE / "hf_vs_arxiv.png", dpi=130)
df.to_csv(HERE / "hf_vs_arxiv_weekly.csv")
