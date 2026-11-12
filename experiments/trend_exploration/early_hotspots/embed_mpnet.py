"""Embed the 24-month arXiv cs.CL papers with all-mpnet-base-v2 (BERTrend's model) for a faithful replication. Local, free."""
import time, numpy as np, pandas as pd, torch
from pathlib import Path
from sentence_transformers import SentenceTransformer
D = Path(__file__).parent / "data"
p = pd.read_parquet(D / "arxiv24_papers.parquet")
m = SentenceTransformer("sentence-transformers/all-mpnet-base-v2", device="mps" if torch.backends.mps.is_available() else "cpu")
t0 = time.time()
E = m.encode((p.title + ". " + p.abstract).tolist(), batch_size=64, normalize_embeddings=True, show_progress_bar=False)
np.save(D / "arxiv24_emb_mpnet.npy", E.astype(np.float32)); print("done", E.shape, f"{time.time() - t0:.0f}s")
