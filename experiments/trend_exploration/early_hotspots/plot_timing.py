"""One figure: for each event, when did each source's burst list first contain the event's term (weeks after the event)."""
import re, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
import os; R = Path(__file__).parent / ("results" if os.environ.get("MODE", "all") == "all" else "results_names")
t = pd.read_csv(R / "event_timing.csv", index_col=0)
plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})
fig, a = plt.subplots(figsize=(9, 0.7 * len(t) + 1.6))
style = {"arXiv": ("#1d3557", "s"), "HN": ("#f4a261", "o")}
for i, (ev, row) in enumerate(t.iterrows()):
    y = len(t) - 1 - i
    a.axhline(y, color="#eee", lw=1, zorder=0)
    for src, (c, m) in style.items():
        cell = str(row[src]); mm = re.search(r"\(([+-]\d+) wk\)", cell)
        if mm:
            a.scatter(int(mm.group(1)), y, s=140, color=c, marker=m, zorder=3, label=src if i == 0 or src not in a.get_legend_handles_labels()[1] else None)
            a.text(int(mm.group(1)) + 0.35, y + 0.18, re.search(r"'(.+?)'", cell).group(1), fontsize=8, color=c)
        else:
            a.text(19.2 if src == "HN" else 18.2, y - 0.08, "–" if "not in" in cell else "n/a", color=c, fontsize=10)
a.axvline(0, color="gray", ls="--", lw=1); a.text(0.2, -0.45, "event date", color="gray", fontsize=9)
a.set_yticks(range(len(t))); a.set_yticklabels(list(t.index[::-1]))
a.set_xlim(-10, 20); a.set_xlabel("weeks after the event (negative = before)")
a.set_title("When does each source's keyword-free burst list first show the event?", loc="left")
h, l = a.get_legend_handles_labels(); a.legend(h, l, frameon=False, loc="lower left")
fig.tight_layout(); fig.savefig(R / "event_timing.png", dpi=130)
print("ok")
