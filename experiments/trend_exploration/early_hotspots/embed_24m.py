"""Embed all 24-month arXiv cs.CL papers with Qwen3-Embedding-0.6B (same settings as topic_trends/embed.py).
Reuses the 14,481 vectors already computed; only embeds the missing papers. Local MPS, no cost."""
import time, xml.etree.ElementTree as ET, numpy as np, pandas as pd, torch
from pathlib import Path
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).parent; TT = HERE.parent / "topic_trends" / "data"; D = HERE / "data"
NS = {"a": "http://www.w3.org/2005/Atom"}
rows = []
for f in sorted((TT / "raw_arxiv").glob("*.xml")):
    for e in ET.parse(f).getroot().findall("a:entry", NS):
        title = " ".join(e.findtext("a:title", namespaces=NS).split())
        rows.append({"id": e.findtext("a:id", namespaces=NS).rsplit("/", 1)[-1].split("v")[0],
                     "date": e.findtext("a:published", namespaces=NS)[:10], "title": title,
                     "abstract": " ".join(e.findtext("a:summary", namespaces=NS).split())})
df = pd.DataFrame(rows).drop_duplicates("id")
df = df[(df.date >= "2023-07-03") & (df.date <= "2025-06-30")].reset_index(drop=True)
old = pd.read_parquet(TT / "papers.parquet", columns=["id"]); old_emb = np.load(TT / "emb_qwen3_0p6b.npy")
have = dict(zip(old.id, range(len(old))))
need = df[~df.id.isin(have)].index.to_numpy()
print(f"papers {len(df)}, reuse {len(df) - len(need)}, embed {len(need)}", flush=True)
E = np.zeros((len(df), old_emb.shape[1]), dtype=np.float32)
for i, pid in enumerate(df.id):
    if pid in have:
        E[i] = old_emb[have[pid]]
model = SentenceTransformer("Qwen/Qwen3-Embedding-0.6B", device="mps" if torch.backends.mps.is_available() else "cpu")
model.max_seq_length = 256
texts = (df.title + ". " + df.abstract).to_numpy()
t0 = time.time()
for s in range(0, len(need), 512):
    idx = need[s:s + 512]
    E[idx] = model.encode(list(texts[idx]), batch_size=32, normalize_embeddings=True, show_progress_bar=False)
    print(f"{s + len(idx)}/{len(need)}  {time.time() - t0:.0f}s", flush=True)
np.save(D / "arxiv24_emb.npy", E); df.to_parquet(D / "arxiv24_papers.parquet", index=False)
print("done", time.time() - t0)
