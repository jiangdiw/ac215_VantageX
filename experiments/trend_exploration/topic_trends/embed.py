"""Embed title + abstract with the team's model (Qwen/Qwen3-Embedding-0.6B), locally on Apple GPU (MPS)."""
import time, numpy as np, pandas as pd, torch
from pathlib import Path
from sentence_transformers import SentenceTransformer

D = Path(__file__).parent / "data"
df = pd.read_parquet(D / "papers.parquet")
texts = (df.title + ". " + df.abstract).tolist()
device = "mps" if torch.backends.mps.is_available() else "cpu"
model = SentenceTransformer("Qwen/Qwen3-Embedding-0.6B", device=device)
model.max_seq_length = 256  # title + first part of the abstract; keeps it fast
print("device", device, "papers", len(texts), flush=True)
t0, out = time.time(), []
for i in range(0, len(texts), 512):
    out.append(model.encode(texts[i:i + 512], batch_size=32, normalize_embeddings=True, show_progress_bar=False))
    print(f"{i + len(out[-1])}/{len(texts)}  {time.time() - t0:.0f}s", flush=True)
np.save(D / "emb_qwen3_0p6b.npy", np.vstack(out).astype(np.float32))
print("done", time.time() - t0)
