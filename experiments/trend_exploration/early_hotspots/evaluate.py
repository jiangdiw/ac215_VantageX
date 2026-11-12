"""Run the keyword-free burst detector on arXiv cs.CL (title + abstract) and Hacker News (titles), then check:
1. Event timing: first week any of an event's terms enters the weekly top-K bursts (within +-26 weeks of the event).
2. Accuracy: of each week's top-K burst terms, how many keep rising over the next 8 weeks (vs random terms)."""
import json, xml.etree.ElementTree as ET, numpy as np, pandas as pd
from pathlib import Path
import os, re
from burst import weekly_doc_freq, burst_z, top_terms, name_terms

MODE = os.environ.get("MODE", "all")  # all = every word / bigram; names = name-like terms + AI-only HN stories
AI_HN = re.compile(r"\b(ai|llms?|gpt|chatgpt|openai|anthropic|claude|gemini|llama|deepseek|mistral|qwen|models?|neural|"
                   r"transformers?|agents?|agentic|ml|machine learning|deep learning|copilot|hugging ?face|diffusion|rag|"
                   r"inference|tokens?|prompts?|reasoning|embeddings?|fine-?tun\w*|benchmark\w*)\b", re.I)

HERE = Path(__file__).parent; D = HERE / "data"
R = HERE / (("results" if os.environ.get("MODE", "all") == "all" else "results_names") + ("_null" if os.environ.get("NULL") == "1" else "")); R.mkdir(exist_ok=True)
START, END, K, RECENT, BASE = "2023-07-03", "2025-06-30", 20, 2, 8
NS = {"a": "http://www.w3.org/2005/Atom"}

def load_arxiv():
    rows = []
    for f in sorted((HERE.parent / "topic_trends" / "data" / "raw_arxiv").glob("*.xml")):
        for e in ET.parse(f).getroot().findall("a:entry", NS):
            rows.append({"id": e.findtext("a:id", namespaces=NS).rsplit("/", 1)[-1].split("v")[0],
                         "date": e.findtext("a:published", namespaces=NS)[:10],
                         "text": " ".join((e.findtext("a:title", namespaces=NS) + ". " + e.findtext("a:summary", namespaces=NS)).split())})
    df = pd.DataFrame(rows).drop_duplicates("id")
    return df[(df.date >= START) & (df.date <= END)]

def load_hn():
    rows = []
    for f in sorted((D / "raw_hn").glob("*.json")):
        for h in json.loads(f.read_text())["hits"]:
            rows.append({"id": h["objectID"], "date": h["created_at"][:10], "text": h.get("title") or ""})
    return pd.DataFrame(rows).drop_duplicates("id")

if __name__ == "__main__":
    events = json.load(open(HERE / "events.json"))["events"]
    sources = {"arXiv": load_arxiv(), "HN": load_hn()}
    if os.environ.get("NULL") == "1":  # shuffle dates within each source: no real trends left
        for _df in sources.values():
            _df["date"] = np.random.default_rng(0).permutation(_df["date"].to_numpy())
    summary, first_hits, acc = [], {}, {}
    for name, df in sources.items():
        mat, docs = weekly_doc_freq(df, extractor=name_terms if MODE == "names" else None)
        z, obs = burst_z(mat, docs, RECENT, BASE)
        tops = top_terms(z, obs, K)
        weeks = [w for w in z.index if z.loc[w].notna().any()]
        print(f"{name}: {len(df)} docs, {mat.shape[1]} terms, {len(docs)} weeks, scored weeks {weeks[0].date()}..{weeks[-1].date()}")
        pd.DataFrame({str(w.date()): [f"{t} ({v:.0f})" for t, v in tops[w].items()] + [""] * (K - len(tops[w])) for w in weeks}).T.to_csv(R / f"weekly_top{K}_{name}.csv")
        # 1. event timing
        for ev in events:
            d = pd.Timestamp(ev["date"])
            lo, hi = d - pd.Timedelta(weeks=26), d + pd.Timedelta(weeks=26)
            if d < weeks[0] + pd.Timedelta(weeks=2) or d > weeks[-1]:
                first_hits[(ev["name"], name)] = "not evaluable (outside scored weeks)"; continue
            lo = max(lo, weeks[0])  # search only where scores exist
            hit = next(((w, t) for w in weeks if lo <= w <= hi for t in tops[w].index if t in ev["terms"]), None)
            first_hits[(ev["name"], name)] = (f"{hit[0].date()} '{hit[1]}' ({(hit[0] - d).days // 7:+d} wk)" if hit else "not in top-20")
        # 2. accuracy: keeps rising = next-8-week share >= 1.5x the base share, with >= 10 docs in the next 8 weeks
        fut = mat[::-1].rolling(8).sum()[::-1].shift(-1); fut_docs = docs[::-1].rolling(8).sum()[::-1].shift(-1)
        base_share = mat.shift(1 + RECENT).rolling(BASE).sum().div(docs.shift(1 + RECENT).rolling(BASE).sum(), axis=0)
        good = (fut.div(fut_docs, axis=0) >= 1.5 * base_share.clip(lower=1e-6)) & (fut >= 10)
        hits, rnd = [], []
        rng = np.random.default_rng(0)
        for w in weeks:
            if pd.isna(fut_docs.get(w)):
                continue
            t = tops[w].index
            if len(t):
                hits.append(good.loc[w, t].mean())
            elig = obs.columns[(obs.loc[w] >= 5).to_numpy()]
            if len(elig):
                rnd.append(good.loc[w, rng.choice(elig, size=min(K, len(elig)), replace=False)].mean())
        acc[name] = {"top-20 burst terms that keep rising": f"{np.mean(hits):.0%}", "random terms (>=5 docs) that keep rising": f"{np.mean(rnd):.0%}", "weeks": len(hits)}

    tab = pd.DataFrame({src: {ev["name"]: first_hits[(ev["name"], src)] for ev in events} for src in sources})
    tab.insert(0, "event date", [ev["date"] for ev in events])
    print("\nFirst week an event term enters the weekly top-20 bursts (lag vs event date):"); print(tab.to_string())
    print("\nAccuracy:"); print(pd.DataFrame(acc).to_string())
    tab.to_csv(R / "event_timing.csv"); json.dump(acc, open(R / "accuracy.json", "w"), indent=1)
