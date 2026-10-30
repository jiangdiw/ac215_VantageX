"""Apply the MS3 take-off label to weekly GRPO counts and plot the curve."""
import pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

df = pd.read_csv("weekly_counts.csv", parse_dates=["week_start"]).sort_values("week_start").reset_index(drop=True)
df["share_per10k"] = df.concept / df.total * 1e4

# Label at week t (MS3 doc): next 14 days vs average 14 days over the previous 28 days.
# Computed on share (removes conference-deadline swings) plus a minimum-volume guard.
MIN_FUTURE = 10
past_c = df.concept.shift(1).rolling(4).sum(); past_t = df.total.shift(1).rolling(4).sum()
fut_c = df.concept[::-1].rolling(2).sum()[::-1]; fut_t = df.total[::-1].rolling(2).sum()[::-1]
df["past_share"] = past_c / past_t * 1e4
df["future_share"] = fut_c / fut_t * 1e4
df["future_count"] = fut_c
df["takeoff"] = (df.future_share >= 2 * df.past_share) & (df.future_count >= MIN_FUTURE)
# A simple early feature: share over the last 4 weeks vs the 8 weeks before (only data before t).
prev8 = df.concept.shift(5).rolling(8).sum() / df.total.shift(5).rolling(8).sum() * 1e4
df["growth_4v8"] = df.past_share / prev8.replace(0, float("nan"))

pd.set_option("display.width", 200)
cols = ["week_start", "concept", "total", "share_per10k", "past_share", "future_share", "future_count", "takeoff", "growth_4v8"]
print(df.loc[df.week_start >= "2024-11-01", cols].round(2).to_string(index=False))
print("\ntake-off weeks:", df.loc[df.takeoff, "week_start"].dt.date.tolist())
print("first nonzero week:", df.loc[df.concept > 0, "week_start"].min().date())

fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 6.5), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
a1.bar(df.week_start, df.concept, width=5, color="#9db4d0", label="GRPO papers / week")
ax = a1.twinx(); ax.plot(df.week_start, df.share_per10k, color="#1f4e79", lw=2, label="share (per 10k AI papers)")
for t in df.loc[df.takeoff, "week_start"]:
    a1.axvspan(t, t + pd.Timedelta(days=13), color="#f4a261", alpha=0.25, lw=0)
for d, txt in [("2024-02-05", "DeepSeekMath\n(GRPO proposed)"), ("2025-01-20", "DeepSeek-R1")]:
    a1.axvline(pd.Timestamp(d), color="gray", ls="--", lw=1); a1.text(pd.Timestamp(d), a1.get_ylim()[1] * 0.85, " " + txt, fontsize=8, color="gray")
a1.set_ylabel("papers / week"); ax.set_ylabel("per 10k AI papers")
a1.set_title("GRPO on arXiv (cs.CL/LG/AI/CV), weekly. Orange = weeks labelled 'take-off' by the MS3 rule")
h1, l1 = a1.get_legend_handles_labels(); h2, l2 = ax.get_legend_handles_labels(); a1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8)
a2.bar(df.week_start, df.total, width=5, color="#cccccc"); a2.set_ylabel("all AI papers / week")
a2.set_title("Denominator: weekly AI submissions (conference deadlines cause spikes)", fontsize=9)
fig.tight_layout(); fig.savefig("grpo_backtest.png", dpi=130)
df.to_csv("weekly_labeled.csv", index=False)
