"""Interactive HTML views (Plotly) with a draggable week slider.

1. papers_3d.html  - every paper as a point in 3D (UMAP of Qwen embeddings), colour = topic;
                     slider shows papers from the 4 weeks ending at that week, on top of a faint full map.
2. topics_4d.html  - one bubble per topic at its 3D centre; size = share of that week's papers (volume),
                     colour = growth (last 4 weeks vs the 8 before); slider = time. x, y, z + size + colour + time.
"""
import json, numpy as np, pandas as pd, plotly.graph_objects as go, plotly.express as px
from pathlib import Path

HERE = Path(__file__).parent; D = HERE / "data"; R = HERE / "report"
df = pd.read_parquet(D / "papers_topics.parquet")
names = {int(k): v for k, v in json.load(open(D / "topic_names.json")).items()}
weeks = sorted(df.week.unique())
palette = (px.colors.qualitative.Dark24 + px.colors.qualitative.Light24 + px.colors.qualitative.Alphabet)
df["color"] = df.topic.map(lambda k: palette[k % len(palette)])
df["hover"] = df.topic_name + "<br>" + df.title.str.slice(0, 90) + "<br>" + df.published.dt.date.astype(str)
for c in "xyz":
    df[c] = df[c].round(3)
scene = dict(xaxis=dict(visible=False), yaxis=dict(visible=False), zaxis=dict(visible=False))


def slider(labels, prefix):
    return [dict(active=len(labels) - 1, currentvalue=dict(prefix=prefix), pad=dict(t=30),
                 steps=[dict(label=l, method="animate", args=[[l], dict(mode="immediate", frame=dict(duration=0, redraw=True),
                                                                     transition=dict(duration=0))]) for l in labels])]


play = [dict(type="buttons", x=0.05, y=0.02, buttons=[
    dict(label="▶ play", method="animate", args=[None, dict(frame=dict(duration=400, redraw=True), fromcurrent=True)]),
    dict(label="❚❚", method="animate", args=[[None], dict(mode="immediate", frame=dict(duration=0))])])]

# 1. paper-level 3D map
labels = [pd.Timestamp(w).strftime("%Y-%m-%d") for w in weeks]
def window(i):
    return df[(df.week > weeks[max(0, i - 4)]) & (df.week <= weeks[i])] if i >= 4 else df[df.week <= weeks[i]]
bg = go.Scatter3d(x=df.x, y=df.y, z=df.z, mode="markers", hoverinfo="skip",
                  marker=dict(size=1.5, color="lightgray", opacity=0.15), name="all papers")
def fg(sub):
    return go.Scatter3d(x=sub.x, y=sub.y, z=sub.z, mode="markers", text=sub.hover, hoverinfo="text",
                        marker=dict(size=2.6, color=sub.color, opacity=0.85), name="last 4 weeks")
last = len(weeks) - 1
fig = go.Figure(data=[bg, fg(window(last))],
                frames=[go.Frame(name=labels[i], data=[fg(window(i))], traces=[1]) for i in range(len(weeks))])
fig.update_layout(title="arXiv cs.CL papers in embedding space (Qwen3-Embedding-0.6B → UMAP 3D). Colour = topic. "
                        "Slider: papers from the 4 weeks ending that week", scene=scene, height=800,
                  sliders=slider(labels, "week ending: "), updatemenus=play, showlegend=False, margin=dict(l=0, r=0, t=50, b=0))
fig.write_html(R / "papers_3d.html", include_plotlyjs="cdn")

# 2. topic-level pseudo-4D bubbles
cent = df.groupby("topic")[["x", "y", "z"]].mean()
cnt = pd.read_csv(D / "topic_week_counts.csv", index_col=0, parse_dates=True)
cnt.columns = cnt.columns.astype(int)
share = cnt.div(cnt.sum(1), axis=0)
s4 = cnt.rolling(4).sum().div(cnt.sum(1).rolling(4).sum(), axis=0)
s8 = cnt.shift(4).rolling(8).sum().div(cnt.sum(1).shift(4).rolling(8).sum(), axis=0)
growth = ((s4 + 1e-3) / (s8 + 1e-3)).clip(0.25, 4)  # 1 = flat, 2 = doubled
def bubbles(w):
    sh, g = share.loc[w], growth.loc[w].fillna(1)
    return go.Scatter3d(x=cent.x, y=cent.y, z=cent.z, mode="markers+text",
                        text=[names[k].split(" ", 1)[1].split(" · ")[0] for k in cent.index], textfont=dict(size=9),
                        hovertext=[f"{names[k]}<br>share this week: {sh[k]:.1%}<br>growth 4w vs prior 8w: ×{g[k]:.2f}"
                                   for k in cent.index], hoverinfo="text",
                        marker=dict(size=6 + 900 * sh.values ** 0.9, color=np.log2(g.values), cmin=-1.5, cmax=1.5,
                                    colorscale=[[0, "#2166ac"], [0.5, "#b0b0b0"], [1, "#b2182b"]],
                                    colorbar=dict(title="growth<br>log2<br>(+1 = ×2)"), opacity=0.85,
                                    line=dict(width=0.5, color="#333")))
fig2 = go.Figure(data=[bubbles(weeks[last])],
                 frames=[go.Frame(name=labels[i], data=[bubbles(weeks[i])]) for i in range(len(weeks))])
fig2.update_layout(title="Topics as bubbles: position = topic centre in 3D, size = share of that week's papers, "
                         "colour = growth, last 4 vs prior 8 weeks (red = rising; grey until week 12). Drag the slider", scene=scene, height=800,
                   sliders=slider(labels, "week: "), updatemenus=play, margin=dict(l=0, r=0, t=50, b=0))
fig2.write_html(R / "topics_4d.html", include_plotlyjs="cdn")
print("wrote", [p.name for p in R.glob("*.html")], "sizes MB:", [round(p.stat().st_size / 1e6, 1) for p in R.glob("*.html")])
